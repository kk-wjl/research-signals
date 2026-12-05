"""Retrieve topic-matched papers from a user's schools before PhD verification."""

import re
from urllib.error import URLError

from academic_directories import normalized
from school_ranking import unambiguous_institutions
from scholarly_search import get_candidates, rank_works


SCHOOL_PAPER_LIMIT = 16
SCHOOL_ORCID_LIMIT = 16
SCHOOL_SIMILARITY_FLOOR = 0.43
WIDER_PAPER_LIMIT = 60
WIDER_SIMILARITY_FLOOR = 0.40
TECHNICAL_NAME = re.compile(r"\b(?:[A-Z][a-z0-9]+[A-Z][A-Za-z0-9]*|[A-Z]{2,}\d+[A-Z\d]*)\b")


def school_search_queries(topic, queries):
    words = topic.split()
    compact = " ".join(words[-2:]) if len(words) > 4 else topic
    identifiers = list(dict.fromkeys(TECHNICAL_NAME.findall(" ".join(queries))))[:3]
    named = " OR ".join(f'"{name}"' for name in identifiers)
    return list(dict.fromkeys(query for query in (compact, named, topic) if query))


def school_authors(work, school_url):
    return [row for row in work.get("authorships") or [] if (row.get("author") or {}).get("id") and
            any(institution.get("id") == school_url for institution in unambiguous_institutions(row))]


def select_school_versions(works, school_id):
    """Keep versions with the strongest author-level institution evidence."""
    school_url = "https://openalex.org/" + school_id
    versions = {}
    for work in works:
        authors = school_authors(work, school_url)
        if not authors:
            continue
        title = normalized(work["title"])
        quality = (len(authors), sum(bool(row["author"].get("orcid")) for row in authors),
                   work.get("type") in {"article", "conference-paper"})
        if title not in versions or quality > versions[title][0]:
            versions[title] = quality, work
    return [work for _, work in versions.values()]


def find_school_works(openalex_works, schools, topic, queries, start, today, scope, work_type, countries):
    extra_queries = school_search_queries(topic, queries)
    eligible = [school for school in schools if not countries or school["country"] in countries]
    if start and start > today:
        eligible = []
    relevant_queries = list(dict.fromkeys([*queries, extra_queries[0]]))
    checked, found, unavailable = set(), {}, 0
    for school in eligible:
        retrieved = {}
        for query in extra_queries:
            try:
                works = get_candidates(openalex_works, [query], start, today, scope, work_type, countries,
                                       school_id=school["id"], per_query=18)
            except (URLError, OSError, ValueError, KeyError):
                unavailable += 1
                continue
            retrieved.update((work["id"], work) for work in works)
        checked.update(retrieved)
        affiliated = select_school_versions(retrieved.values(), school["id"])
        ranked = rank_works(affiliated, relevant_queries, min_similarity=SCHOOL_SIMILARITY_FLOOR)
        for work in ranked[:SCHOOL_PAPER_LIMIT]:
            found.setdefault(work["id"], work)
    return list(found.values()), {
        "schools": [school["name"] for school in eligible],
        "queries": extra_queries if eligible else [],
        "papers_checked": len(checked),
        "papers_matched": len(found),
        "unavailable_queries": unavailable,
    }


def find_wider_works(openalex_works, topic, queries, start, today, scope, work_type, countries):
    """Look deeper for relevant papers across institutions in the same search scope."""
    retrieved, unavailable = {}, 0
    if not start or start <= today:
        for query in dict.fromkeys([*school_search_queries(topic, queries), *queries]):
            try:
                works = get_candidates(openalex_works, [query], start, today, scope, work_type, countries,
                                       per_query=48)
            except (URLError, OSError, ValueError, KeyError):
                unavailable += 1
                continue
            retrieved.update((work["id"], work) for work in works)
    ranked = rank_works(list(retrieved.values()), queries, pool_limit=WIDER_PAPER_LIMIT,
                       min_similarity=WIDER_SIMILARITY_FLOOR)
    return ranked, {"papers_checked": len(retrieved), "unavailable_queries": unavailable}
