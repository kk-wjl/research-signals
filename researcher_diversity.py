"""Re-rank topic-matched researchers for variety within each results page."""

from collections import Counter

from compare import encode
from fetch import document_text, with_abstract
from match_evidence import evidence_priority


PROTECTED_RESULTS = 2
LOOKAHEAD = 4
MAX_QUERY_SIMILARITY_GAP = 0.10
RANK_COST = 0.03
INSTITUTION_REPEAT_COST = 0.12
PAPER_OVERLAP_COST = 0.20
PAPER_OVERLAP_FLOOR = 0.50


def balance_school_batches(people, schools, batch_size, limit):
    """Alternate 3/2 and 2/3 for five-person batches when both groups have matches."""
    if not schools:
        return people[:limit]
    positions = {person["id"]: index for index, person in enumerate(people)}
    familiar, other = [], []
    for person in people:
        familiar_school = person["_ranking_institution"] in schools or person.get("past_schools")
        group = familiar if familiar_school else other
        group.append(person)

    ranked = []
    while (familiar or other) and len(ranked) < limit:
        size = min(batch_size, limit - len(ranked), len(familiar) + len(other))
        familiar_target = (size + (len(ranked) // batch_size % 2 == 0)) // 2
        familiar_count = min(len(familiar), max(familiar_target, size - len(other)))
        institutions, works, batch = set(), set(), []
        for group, count in ((familiar, familiar_count), (other, size - familiar_count)):
            for _ in range(count):
                # Prefer a new institution and a different lead paper among relevant candidates.
                index = max(range(len(group)), key=lambda i: (
                    evidence_priority(group[i]),
                    group[i]["papers"][0]["work_id"] not in works,
                    group[i]["_ranking_institution"] not in institutions,
                    -i,
                ))
                person = group.pop(index)
                institutions.add(person["_ranking_institution"])
                works.add(person["papers"][0]["work_id"])
                batch.append(person)
        ranked.extend(sorted(batch, key=lambda person: positions[person["id"]]))
    return ranked


def diversify_researchers(people, works_by_id, queries, page_size, limit):
    if min(len(people), limit) <= PROTECTED_RESULTS:
        return people[:limit]

    # A result can advance at most LOOKAHEAD - 1 slots in this pass.
    people = people[:limit + LOOKAHEAD - 1]
    match_priorities = [evidence_priority(person) for person in people]
    institutions = [person["_ranking_institution"] for person in people]
    papers = [works_by_id[person["papers"][0]["work_id"]] for person in people]
    vectors = encode([*(document_text(with_abstract(paper)) for paper in papers), *queries])
    paper_vectors, query_vectors = vectors[:len(papers)], vectors[len(papers):]
    query_similarity = (paper_vectors @ query_vectors.T).max(axis=1)
    paper_similarity = paper_vectors @ paper_vectors.T

    remaining = list(range(len(people)))
    ranked = []
    while remaining and len(ranked) < limit:
        anchor_count = PROTECTED_RESULTS if not ranked else 1
        page, remaining = remaining[:anchor_count], remaining[anchor_count:]
        counts = Counter(institutions[index] for index in page if institutions[index])
        page_limit = min(page_size, limit - len(ranked))

        def score(offset):
            index = remaining[offset]
            overlap = max(0.0, max(paper_similarity[index, prior] for prior in page) - PAPER_OVERLAP_FLOOR)
            return (query_similarity[index] - RANK_COST * offset
                    - INSTITUTION_REPEAT_COST * counts[institutions[index]] - PAPER_OVERLAP_COST * overlap)

        while remaining and len(page) < page_limit:
            min_similarity = query_similarity[remaining[0]] - MAX_QUERY_SIMILARITY_GAP
            eligible = (offset for offset, index in enumerate(remaining[:LOOKAHEAD])
                        if match_priorities[index] >= match_priorities[remaining[0]]
                        and query_similarity[index] >= min_similarity)
            candidate = remaining.pop(max(eligible, key=score))
            page.append(candidate)
            if institution := institutions[candidate]:
                counts[institution] += 1
        ranked.extend(people[index] for index in page)
    return ranked
