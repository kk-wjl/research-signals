"""Domain-independent retrieval and ranking over live OpenAlex publications."""

from calendar import monthrange
from concurrent.futures import ThreadPoolExecutor
from datetime import date
import re

from compare import bm25, encode
from discovery import plan_search
from fetch import document_text, unique_works, with_abstract
from fusion import TOP_PAPERS_PER_RETRIEVER, reciprocal_rank_fusion
from search_timing import stage


WORK_FIELDS = ("id,ids,doi,title,type,publication_year,publication_date,authorships,"
               "abstract_inverted_index,primary_location,primary_topic")
PERIOD_MONTHS = {"all": 0, "6m": 6, "1y": 12, "3y": 36, "5y": 60}


def publication_start(goal, period, today):
    months = PERIOD_MONTHS[period]
    if not months:
        if match := re.search(r"\b(?:published|publications|papers)\s+since\s+(19\d\d|20\d\d)\b|(?:自|从)\s*(19\d\d|20\d\d)\s*年[^，。]{0,8}(?:发表|出版)", goal, re.I):
            return date(int(match.group(1) or match.group(2)), 1, 1)
        if re.search(r"近半[个個]?年|(?:last|past)\s+(?:six|6)\s+months|近[六6]\s*[个個]?月", goal, re.I):
            months = 6
        elif match := re.search(r"\b(?:last|past)\s+(\d{1,2})\s+(years?|months?)\b|近\s*(\d{1,2})\s*([年个個月])", goal, re.I):
            count = int(match.group(1) or match.group(3))
            unit = match.group(2) or match.group(4)
            months = count * (12 if unit.lower().startswith("year") or unit == "年" else 1)
    if not months:
        return None
    year, month = divmod(today.year * 12 + today.month - 1 - months, 12)
    return date(year, month + 1, min(today.day, monthrange(year, month + 1)[1]))


def get_candidates(openalex_works, queries, start, today, scope, work_type, countries=(),
                   *, school_id="", author_ids=(), per_query=30):
    filters = ["is_retracted:false"]
    if start:
        filters.extend((f"from_publication_date:{start}", f"to_publication_date:{today}"))
    if scope:
        level, identifier = scope.split(":")
        field = "topics.id" if level == "topic" else f"topics.{level}.id"
        filters.append(f"{field}:{identifier}")
    if work_type:
        filters.append(f"type:{work_type}")
    if countries:
        filters.append("authorships.countries:" + "|".join(countries))
    if school_id:
        filters.append("authorships.institutions.id:" + school_id)
    if author_ids:
        filters.append("authorships.author.id:" + "|".join(author_ids))

    def search(query):
        return openalex_works({"search": query, "filter": ",".join(filters), "per_page": per_query,
                               "select": WORK_FIELDS})["results"]

    if len(queries) == 1:
        batches = [search(queries[0])]
    else:
        with ThreadPoolExecutor(max_workers=len(queries)) as pool:
            batches = list(pool.map(search, queries))
    # Untimed works remain eligible for searches without a publication-date filter.
    works = (work for batch in batches for work in batch)
    candidates = [with_abstract(work) for work in unique_works(works, start, today)]
    for work in candidates:
        # The decoded text is sufficient for ranking and citation excerpts.
        work.pop("abstract_inverted_index", None)
    return candidates


def rank_works(works, queries, *, pool_limit=TOP_PAPERS_PER_RETRIEVER, min_similarity=None):
    if not works:
        return []
    documents = [document_text(work) for work in works]
    with stage("bm25"):
        keyword = bm25(documents, queries)
    with stage("retrieval_vectors"):
        vectors = encode([*documents, *queries])
    semantic = vectors[len(works):] @ vectors[:len(works)].T
    similarity = semantic.max(axis=0)
    eligible = [i for i, score in enumerate(similarity) if min_similarity is None or score >= min_similarity]

    def ordered(scores, minimum=None):
        return sorted((i for i in eligible if minimum is None or scores[i] > minimum),
                      key=lambda i: (-scores[i], works[i]["id"]))

    # Give each rewrite one score per retriever so keyword and semantic votes stay balanced.
    scores = reciprocal_rank_fusion((
        ordered([max(values) for values in zip(*keyword)], minimum=0),
        ordered(similarity),
    ), limit=pool_limit)
    return [works[index] for index in sorted(scores, key=lambda index: (-scores[index], works[index]["id"]))]


def search_publications(openalex_works, goal, scope, scope_name, work_type, period, today, countries=()):
    topic, focus, alternative = plan_search(goal, scope_name)
    focused = f"{topic} {focus}".strip()
    queries = list(dict.fromkeys(query for query in (focused, alternative or topic) if query))
    start = publication_start(goal, period, today)
    if start and start > today:
        return topic, focus, queries, start, 0, []
    with stage("papers"):
        works = get_candidates(openalex_works, queries, start, today, scope, work_type, countries)
    return topic, focus, queries, start, len(works), rank_works(works, queries)
