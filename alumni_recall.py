"""Find earlier connections to a school independently of today's search region."""

from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
import json
import re
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from school_recall import school_search_queries
from school_ranking import orcid_school_sources, school_publication_sources
from scholarly_search import get_candidates


AUTHOR_ID = re.compile(r"https://openalex\.org/(A\d{1,16})")
ORCID_ID = re.compile(r"https://orcid\.org/(\d{4}-\d{4}-\d{4}-\d{3}[\dX])")
SCHOOL_COHORT_LIMIT = 200
TOPIC_AUTHOR_LIMIT = 300
HISTORY_CHECK_LIMIT = 36


def batches(values, size):
    return [values[offset:offset + size] for offset in range(0, len(values), size)]


def school_orcid_query(schools):
    conditions = []
    for school in schools:
        if match := re.fullmatch(r"https://ror\.org/(0[a-z0-9]{8})", school.get("ror") or ""):
            conditions.append("ror-org-id:" + match[1])
        name = school["name"].replace("\\", "\\\\").replace('"', '\\"')
        conditions.append(f'affiliation-org-name:"{name}"')
    return "(" + " OR ".join(conditions) + ")"


def orcid_search(query, rows):
    url = "https://pub.orcid.org/v3.0/expanded-search/?" + urlencode({"q": query, "rows": rows})
    request = Request(url, headers={"Accept": "application/json", "User-Agent": "Research-Signals"})
    with urlopen(request, timeout=4) as response:
        results = json.load(response).get("expanded-result") or []
    return {entry["orcid-id"] for entry in results if ORCID_ID.fullmatch("https://orcid.org/" + (entry.get("orcid-id") or ""))}


@lru_cache(maxsize=48)
def school_cohort(openalex_json, school_ids, countries, scope, _bucket):
    """Use publication affiliation histories to seed the school-first search."""
    filters = ["affiliations.institution.id:" + "|".join(school_ids)]
    if countries:
        filters.append("last_known_institutions.country_code:" + "|".join(countries))
    if scope:
        level, identifier = scope.split(":")
        field = "topics.id" if level == "topic" else f"topics.{level}.id"
        filters.append(f"{field}:{identifier}")
    results = openalex_json("authors", {
        "filter": ",".join(filters), "sort": "works_count:asc", "per_page": SCHOOL_COHORT_LIMIT,
        "select": "id",
    })["results"]
    return tuple(match[1] for result in results if (match := AUTHOR_ID.fullmatch(result.get("id") or "")))


def registry_school_cohort(openalex_json, schools, search):
    """Find ORCID links even when an earlier student has no publications at the school."""
    terms = re.findall(r"[^\W_]+", search)[:5]
    if not terms:
        return ()
    query = school_orcid_query(schools) + " AND work-titles:(" + " AND ".join(f'"{term}"' for term in terms) + ")"
    identifiers = sorted(orcid_search(query, 40))
    if not identifiers:
        return ()
    rows = openalex_json("authors", {
        "filter": "orcid:" + "|".join(identifiers), "select": "id,orcid", "per_page": 80,
    })["results"]
    matched = {"https://orcid.org/" + identifier for identifier in identifiers}
    return tuple(match[1] for row in rows if row.get("orcid") in matched
                 and (match := AUTHOR_ID.fullmatch(row.get("id") or "")))


def historical_research_works(openalex_json, openalex_works, schools, topic, queries, start, today,
                              scope, work_type, countries, bucket):
    """Search selected alumni's recent work with the original publication filters."""
    school_ids = tuple(sorted(school["id"] for school in schools))
    if start and start > today:
        return [], (), 0
    searches = school_search_queries(topic, queries)[:2]
    identifiers, unavailable = {}, 0
    with ThreadPoolExecutor(max_workers=2) as pool:
        sources = (pool.submit(school_cohort, openalex_json, school_ids, tuple(countries), scope, bucket),
                   pool.submit(registry_school_cohort, openalex_json, schools, searches[0]))
        for source in sources:
            try:
                identifiers.update(dict.fromkeys(source.result()))
            except (URLError, OSError, KeyError, ValueError):
                unavailable += 1
    cohort = tuple(identifiers)

    def retrieve(author_ids):
        try:
            return get_candidates(openalex_works, searches, start, today, scope, work_type, countries,
                                  author_ids=author_ids, per_query=36), 0
        except (URLError, OSError, KeyError, ValueError):
            return [], 1

    works = {}
    with ThreadPoolExecutor(max_workers=3) as pool:
        for rows, errors in pool.map(retrieve, batches(cohort, 75)):
            unavailable += errors
            works.update((work["id"], work) for work in rows)
    return list(works.values()), cohort, unavailable


def orcid_school_hits(identifiers, schools):
    """Intersect public ORCID affiliation records with already linked author IDs."""
    query = "orcid:(" + " OR ".join(identifiers) + ") AND " + school_orcid_query(schools)
    return orcid_search(query, len(identifiers)) & set(identifiers)


def historical_author_hints(openalex_json, people, schools, cohort):
    """Check a broader topical pool for school history, including ORCID-only education."""
    candidates = people[:TOPIC_AUTHOR_LIMIT]
    affiliations = "affiliations.institution.id:" + "|".join(school["id"] for school in schools)
    identifiers = {match[1]: person["profile_url"] for person in candidates
                   if (match := AUTHOR_ID.fullmatch(person["profile_url"]))}
    orcids = {match[1]: person["profile_url"] for person in candidates
              if (match := ORCID_ID.fullmatch(person.get("orcid_url") or ""))}
    found = {"https://openalex.org/" + author_id for author_id in cohort}

    def paper_history(group):
        rows = openalex_json("authors", {
            "filter": "openalex_id:" + "|".join(group) + "," + affiliations,
            "per_page": len(group), "select": "id",
        })["results"]
        return {row["id"] for row in rows} & {identifiers[identifier] for identifier in group}

    unavailable = 0
    with ThreadPoolExecutor(max_workers=4) as pool:
        searches = [pool.submit(paper_history, group) for group in batches(list(identifiers), 75)]
        orcid_searches = [pool.submit(orcid_school_hits, group, schools) for group in batches(list(orcids), 40)]
        for search in searches:
            try:
                found.update(search.result())
            except (URLError, OSError, KeyError, ValueError):
                unavailable += 1
        for search in orcid_searches:
            try:
                found.update(orcids[identifier] for identifier in search.result())
            except (URLError, OSError, KeyError, ValueError):
                unavailable += 1
    return found, len(candidates), unavailable


def confirm_earlier_schools(openalex_json, people, schools, today, before, bucket):
    """Require dated past records or corroborated author-level publication affiliations."""
    school_ids = tuple(sorted(school["id"] for school in schools))
    author_ids = tuple(sorted(person["profile_url"].rsplit("/", 1)[-1] for person in people))
    if not author_ids:
        return {}
    verified = {}
    with ThreadPoolExecutor(max_workers=6) as pool:
        publications = pool.submit(school_publication_sources, openalex_json, author_ids, school_ids, bucket, before)
        histories = pool.map(lambda person: orcid_school_sources(person, schools, today, past_only=True), people)
        for person, evidence in zip(people, histories):
            verified[person["profile_url"]] = evidence
        papers = publications.result()
    results = {}
    for person in people:
        url = person["profile_url"]
        records = verified[url]
        for school in schools:
            identifier = school["id"]
            if identifier in records:
                continue
            previous = papers.get(url.rsplit("/", 1)[-1], {}).get(identifier, {})
            distinct = {paper["url"]: paper for paper in previous.values()}
            if len(distinct) >= 2:
                records[identifier] = list(distinct.values())[:2]
        if records:
            results[url] = [{"school": school["name"], "school_id": school["id"], "sources": records[school["id"]]}
                            for school in schools if school["id"] in records]
    return results
