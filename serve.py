"""Serve the demo and query OpenAlex for new research intents."""
import argparse
from collections import Counter, OrderedDict, defaultdict, deque
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone
from functools import lru_cache
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
from threading import BoundedSemaphore, Lock
from time import monotonic, sleep
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import Request, urlopen
from uuid import uuid4

from academic_directories import check_academic_sites, check_directories, linked_doctorate_completion, normalized
from alumni_recall import HISTORY_CHECK_LIMIT, confirm_earlier_schools, historical_author_hints, historical_research_works
from author_profile import AUTHOR_FIELDS, build_profile, find_author
from discovery import SearchPlannerUnavailable, card_text
from fetch import abstract_text
from match_evidence import assess_publications, evidence_priority
from official_web import search_sites
from paper_authorship import LEAD_ROLES, author_role, confirmed_cofirst
from research_qa import InvalidModelAnswer, answer_question, select_evidence
from runtime_config import HOSTED_DEMO
from researcher_diversity import DeferredRanking, balance_school_batches, diversify_researchers
from researcher_roles import ORCID_CHECK_LIMIT, ORCID_URL, ROLE_NAMES, doctoral_orcid_shortlist, filter_roles
from robotics_discovery import robotics_website_shortlist
from robotics_search import fetch_candidates, rank_candidates, robotics_intent, six_months_before
from robotics_vectors import HNSW_SEARCH, load_library
from school_ranking import rank_with_schools, resolve_school, school_choice, school_for_role, school_name, unambiguous_institutions
from school_recall import SCHOOL_ORCID_LIMIT, WIDER_SIMILARITY_FLOOR, find_school_works, find_wider_works, school_search_queries
from scholarly_search import PERIOD_MONTHS, rank_works, search_publications
from search_queue import SearchBusy, SearchQueue
from search_timing import measure_search, stage
from taxonomy import catalog, country_codes, regions, scope_labels

WEB = Path(__file__).resolve().parent / "web"
DOMAINS = {
    "all": "All disciplines",
    "1": "Life Sciences",
    "2": "Social Sciences and Humanities",
    "3": "Physical Sciences and Engineering",
    "4": "Health Sciences",
}
WORK_LIMIT = 40
AUTHOR_LIMIT = 5
MAX_DISCOVERY_RESULTS = 25
SCHOOL_RANKING_POOL = 60
WIDER_ORCID_LIMIT = 108
OTHER_SCHOOLS_TARGET = 5
EDUCATION_LEVELS = ("bachelor", "master", "phd")
DISCOVERY_FIELDS = "id,doi,title,type,publication_year,authorships,abstract_inverted_index"
OPENALEX_SLOTS = BoundedSemaphore(4)


def openalex_id(url, prefix):
    match = re.fullmatch(r"https://openalex\.org/(" + prefix + r"\d+)", url or "")
    return match.group(1) if match else None


def publication(work):
    doi = work.get("doi") or ""
    location = work.get("primary_location") or {}
    landing = location.get("landing_page_url") or ""
    venue = (location.get("source") or {}).get("display_name")
    topic = (work.get("primary_topic") or {}).get("display_name")
    return {
        "title": work["title"],
        "year": work.get("publication_year"),
        "url": doi if doi.startswith("https://doi.org/") else landing if landing.startswith("https://") else work["id"],
        **({"date": work["publication_date"]} if work.get("publication_date") else {}),
        **({"venue": venue} if venue else {}),
        **({"type": work["type"]} if work.get("type") else {}),
        **({"work_topic": topic} if topic else {}),
    }


def rank_researchers(works, limit=AUTHOR_LIMIT, per_paper=2, countries=(), require_orcid=False,
                     include_institutions=False, include_school_signals=False, school_ids=()):
    """Aggregate ranked papers into distinct author cards with varied lead evidence."""
    evidence_by_author = defaultdict(list)
    institutions_by_author = defaultdict(set)
    affiliation_labels_by_author = defaultdict(set)
    school_papers_by_author = defaultdict(dict)
    seen_works = set()
    school_urls = {"https://openalex.org/" + identifier for identifier in school_ids}
    for work in works:
        work_id = openalex_id(work.get("id"), "W")
        title = work.get("title")
        if not work_id or not title or work_id in seen_works:
            continue
        seen_works.add(work_id)
        rank = len(seen_works)
        paper = {**publication(work), "work_id": work_id}
        captured = set()
        for item in work.get("authorships", []):
            author = item.get("author") or {}
            author_id = openalex_id(author.get("id"), "A")
            name = author.get("display_name")
            if not author_id or not name or author_id in captured:
                continue
            orcid = author.get("orcid") or ""
            orcid = orcid if ORCID_URL.fullmatch(orcid) else None
            if require_orcid and not orcid:
                continue
            institutions = unambiguous_institutions(item)
            if school_urls and not any(inst.get("id") in school_urls for inst in institutions):
                continue
            affiliation = next((inst for inst in institutions if inst.get("display_name")
                                and (not countries or inst.get("country_code") in countries)), {})
            known_countries = item.get("countries") or list({
                inst["country_code"] for inst in item.get("institutions") or [] if inst.get("country_code")
            })
            observed = affiliation.get("country_code") or next(
                (code for code in sorted(known_countries) if not countries or code in countries), None,
            )
            if countries and observed not in countries:
                continue
            captured.add(author_id)
            authored_paper = {**paper, **author_role(item)}
            evidence_by_author[author_id].append(
                (rank, work_id, authored_paper, name, affiliation.get("display_name"), orcid, observed)
            )
            if include_school_signals:
                for institution in institutions:
                    if school := school_choice(institution):
                        entry = school_papers_by_author[author_id].setdefault(school["id"], {"school": school, "sources": {}})
                        entry["sources"].setdefault(normalized(title), paper)
            if include_institutions:
                affiliation_labels_by_author[author_id].update(
                    label for label in item.get("raw_affiliation_strings") or [] if isinstance(label, str)
                )
                for inst in institutions:
                    identifier = openalex_id(inst.get("id"), "I")
                    if (identifier and (not countries or inst.get("country_code") in countries)
                            and (not school_urls or inst.get("id") in school_urls)):
                        institutions_by_author[author_id].add(identifier)

    def ordering(item):
        author_id, evidence = item
        best, *others = evidence[:3]
        score = 1 / best[0] + 0.15 * sum(1 / row[0] for row in others)
        return -score, best[0], best[2]["author_role"] != "first", author_id

    recommendations, displayed = [], Counter()
    for author_id, evidence in sorted(evidence_by_author.items(), key=ordering):
        _, lead_id, _, name, affiliation, orcid, country = evidence[0]
        if per_paper is not None and displayed[lead_id] >= per_paper:
            continue
        displayed[lead_id] += 1
        recommendations.append({
            "name": name,
            "profile_url": f"https://openalex.org/{author_id}",
            "affiliation_on_lead_work": affiliation,
            **({"affiliation_country": country} if country else {}),
            **({"orcid_url": orcid} if orcid else {}),
            **({"institution_ids": sorted(institutions_by_author[author_id])} if include_institutions else {}),
            **({"affiliation_labels": sorted(affiliation_labels_by_author[author_id])} if include_institutions else {}),
            **({"_relevance": -ordering((author_id, evidence))[0],
                "_paper_evidence": [(row[2], row[4], row[6]) for row in evidence],
                "_school_papers": school_papers_by_author[author_id]} if include_school_signals else {}),
            "papers": [row[2] for row in evidence[:2]],
        })
        if limit is not None and len(recommendations) == limit:
            break
    return len(seen_works), recommendations


def openalex_json(entity, params):
    req = Request(f"https://api.openalex.org/{entity}?" + urlencode(params),
                  headers={"Accept": "application/json", "User-Agent": "Research-Signals"})
    if key := os.environ.get("OPENALEX_API_KEY"):
        req.add_header("Authorization", f"Bearer {key}")

    def fetch():
        with OPENALEX_SLOTS, urlopen(req, timeout=16) as response:
            return json.load(response)

    try:
        return fetch()
    except HTTPError as error:
        delay = error.headers.get("Retry-After", "")
        if error.code != 429 or delay not in ("0", "1", "2"):
            raise
        error.close()
        sleep(max(1, int(delay)))
    return fetch()


def openalex_works(params):
    return openalex_json("works", params)


def education_preferences(education, bucket):
    schools, matched, unresolved = {}, [], []
    if education:
        with ThreadPoolExecutor(max_workers=len(education)) as pool:
            results = pool.map(lambda entry: resolve_school(openalex_json, entry[1], bucket), education)
            for (level, name), school in zip(education, results):
                if school:
                    schools[school["id"]] = school
                    matched.append({"level": level, "school": school["name"]})
                else:
                    unresolved.append({"level": level, "name": name})
    return tuple(schools.values()), {"matched": matched, "unresolved": unresolved}


@lru_cache(maxsize=64)
def fetch_results(query, domain, _cache_bucket):
    params = {
        "search": query,
        "per_page": WORK_LIMIT,
        "select": "id,doi,title,publication_year,authorships",
    }
    if domain != "all":
        params["filter"] = f"topics.domain.id:{domain}"
    data = openalex_works(params)
    sampled, recommendations = rank_researchers(data["results"])
    return {
        "query": query,
        "domain": DOMAINS[domain],
        "matching_works": data.get("meta", {}).get("count"),
        "papers_checked": sampled,
        "fetched_at_utc": datetime.now(timezone.utc).isoformat(),
        "recommendations": recommendations,
    }


@lru_cache(maxsize=64)
def author_works(author_id, topic, _cache_bucket):
    return openalex_works({
        "search": topic,
        "filter": f"authorships.author.id:{author_id}",
        "per_page": 25,
        "select": "id,doi,title,publication_year,authorships,abstract_inverted_index",
    })["results"]


def source_papers(person, works_by_id):
    distinct = {}
    for paper in person["papers"]:
        distinct.setdefault(paper["url"], paper)
    return [
        {"id": index, **paper,
         "abstract": work_abstract(works_by_id[paper["work_id"]])[:2200]}
        for index, paper in enumerate(distinct.values(), 1)
    ]


def work_abstract(work):
    return work.get("abstract") or abstract_text(work.get("abstract_inverted_index"))


def robotics_people(works):
    _, candidates = rank_researchers(works, limit=5, per_paper=1)
    works_by_id = {openalex_id(work["id"], "W"): work for work in works}
    for person in candidates:
        person["id"] = openalex_id(person["profile_url"], "A")
        person["sources"] = source_papers(person, works_by_id)[:1]
        person["recent"] = person["papers"][0]
    return candidates


def choose_author_papers(candidates, works_by_id, bucket, lead_only):
    relevant = {paper["work_id"] for person in candidates for paper, _, _ in person["_paper_evidence"]}
    verified = confirmed_cofirst((work for identifier, work in works_by_id.items() if identifier in relevant), bucket)
    people = []
    for candidate in candidates:
        author_url = candidate["profile_url"]
        evidence = []
        for paper, affiliation, country in candidate["_paper_evidence"]:
            proof = verified.get(works_by_id[paper["work_id"]]["id"], {}).get(author_url)
            evidence.append(({**paper, **author_role({}, proof)} if proof else paper, affiliation, country))
        primary, affiliation, country = next(
            (row for row in evidence if row[0]["author_role"] in LEAD_ROLES), evidence[0],
        )
        if lead_only and primary["author_role"] not in LEAD_ROLES:
            continue
        related = next((paper for paper, _, _ in evidence if paper["url"] != primary["url"]), None)
        person = {**candidate, "id": openalex_id(author_url, "A"), "affiliation_on_lead_work": affiliation,
                  "papers": [primary, related] if related else [primary]}
        person.pop("_paper_evidence")
        if country:
            person["affiliation_country"] = country
        else:
            person.pop("affiliation_country", None)
        people.append(person)
    return people[:SCHOOL_RANKING_POOL] if lead_only else people


def choose_researchers(ranked, candidates, schools, today, bucket, limit, queries, *, topic, focus="",
                       reuse_lead=False, lead_only=False, first_page=False):
    works_by_id = {openalex_id(work["id"], "W"): work for work in ranked}
    with stage("authorship"):
        people = choose_author_papers(candidates, works_by_id, bucket, lead_only)
    with stage("schools"):
        people = rank_with_schools(openalex_json, people, ranked, schools, today, bucket)
    lead_ids = dict.fromkeys(person["papers"][0]["work_id"] for person in people)
    with stage("evidence"):
        matches = assess_publications({identifier: works_by_id[identifier] for identifier in lead_ids}, topic, focus)
    for person in people:
        paper = person["papers"][0]
        if match := matches.get(paper["work_id"]):
            person["match_evidence"] = {**match, "paper": paper}
    people.sort(key=evidence_priority, reverse=True)
    unique, remaining, seen, seen_orcids = [], [], set(), set()
    for person in people:
        if orcid := person.get("orcid_url"):
            if orcid in seen_orcids:
                continue
            seen_orcids.add(orcid)
        lead = person["papers"][0]["work_id"]
        (remaining if lead in seen else unique).append(person)
        seen.add(lead)
    preferred = {school_name(school["name"]) for school in schools}
    with stage("diversity"):
        # School balancing can promote a candidate from anywhere in the pool.
        # Always rank the full set before showing a school-personalized page.
        if first_page and not preferred:
            plan = DeferredRanking.prepare(unique, remaining if reuse_lead else [], works_by_id,
                                           queries, AUTHOR_LIMIT, limit)
            if plan:
                for person in plan.people + plan.duplicates:
                    person["sources"] = source_papers(person, works_by_id)[:1]
                return plan
        people = diversify_researchers(unique, works_by_id, queries, AUTHOR_LIMIT, len(unique) if preferred else limit)
    if reuse_lead:
        people.extend(remaining)
    people = balance_school_batches(people, preferred, AUTHOR_LIMIT, limit)
    for person in people:
        person.pop("_ranking_institution")
        person["sources"] = source_papers(person, works_by_id)[:1]
    return people


def discover_robotics(goal, intent, cache_bucket, backend, education=(), limit=AUTHOR_LIMIT, lead_only=False):
    today = date.today()
    start = six_months_before(today)
    library = load_library()
    bounds = library.date_range(start, today) if library else (0, 0)
    if bounds[1] > bounds[0]:
        ranked = library.hybrid(intent, bounds, backend)
        papers_checked = bounds[1] - bounds[0]
        retrieval = {"backend": backend, "indexed_at": library.metadata["fetched_at_utc"],
                     **({"ef_search": HNSW_SEARCH} if backend == "hnsw" else {})}
    else:
        works = fetch_candidates(openalex_works, intent, start, today)
        ranked = rank_candidates(works, intent)["hybrid"]
        papers_checked = len(works)
        retrieval = {"backend": "exact"}
    _, shortlist = rank_researchers(ranked, limit=None if lead_only else SCHOOL_RANKING_POOL,
                                    per_paper=None if lead_only else 2, include_school_signals=True)
    schools, education_status = education_preferences(education, cache_bucket)
    candidates = choose_researchers(ranked, shortlist, schools, today, cache_bucket, limit, (intent.rank_text,),
                                    topic=intent.rank_text, reuse_lead=lead_only, lead_only=lead_only)
    for person in candidates:
        person["recent"] = person["papers"][0]
    pages, web_scope, web_people = [], False, []
    if intent.tasks == ("in-hand rotation",) and candidates:
        pages, web_scope = search_sites(f"{intent.topic} in-hand rotation", cache_bucket)
        by_id = {person["id"]: person for person in robotics_website_shortlist(pages, candidates, candidates, goal)
                 if person.get("web_sources")}
        if by_id:
            web_people = [by_id.get(person["id"], dict(person)) for person in candidates]
    focus = " or ".join(intent.tasks)
    return {
        "topic": " · ".join(filter(None, (intent.topic, focus))),
        "queries": list(intent.searches),
        "papers_checked": papers_checked,
        "baseline_kind": "robotics_hybrid",
        "retrieval": retrieval,
        "publication_window": {"start": start.isoformat(), "end": today.isoformat()},
        "tasks": list(intent.tasks),
        "education": education_status,
        "lead_only": lead_only,
        "people": card_text(goal, candidates, intent.topic, focus, generate_questions=limit == AUTHOR_LIMIT),
        "web": {
            "in_scope": web_scope,
            "pages_checked": len(pages),
            "site_types": sorted({page["type"] for page in pages}),
            "people": card_text(goal, web_people, intent.topic, focus, generate_questions=limit == AUTHOR_LIMIT),
        },
    }


def phd_candidates(ranked, countries, today, cache_bucket, orcid_shortlist, topic, school_ids=(), author_urls=()):
    _, people = rank_researchers(ranked, limit=None, per_paper=None,
                                 countries=countries, include_institutions=True, include_school_signals=True,
                                 school_ids=school_ids)
    if author_urls:
        people = [person for person in people if person["profile_url"] in author_urls]
    with ThreadPoolExecutor(max_workers=2) as pool:
        directory_lookup = pool.submit(check_directories, people, today, cache_bucket)
        orcid_lookup = pool.submit(filter_roles, orcid_shortlist, "phd", today, ORCID_CHECK_LIMIT,
                                   distinct_works=False, check_limit=len(orcid_shortlist))
        automatic_roles, automatic_coverage = check_academic_sites(openalex_json, people, topic, today, cache_bucket)
        directory_roles, directory_coverage = directory_lookup.result()
        orcid_people, coverage = orcid_lookup.result()

    roles = {person["profile_url"]: person["role_evidence"] for person in orcid_people}
    roles.update(automatic_roles)
    roles.update(directory_roles)
    verified = []
    for person in people:
        if not (evidence := roles.get(person["profile_url"])):
            continue
        person["role_evidence"] = evidence
        person.pop("institution_ids")
        person.pop("affiliation_labels")
        verified.append(person)
    coverage.update(directory_coverage, **automatic_coverage, authors=len(people),
                    linked_orcid=sum(bool(person.get("orcid_url")) for person in people),
                    orcid_matches=len(orcid_people), directory_matches=len(directory_roles), verified=len(roles))
    return verified[:SCHOOL_RANKING_POOL], coverage


def school_phd_candidates(schools, context, scope, work_type, today, bucket, countries):
    start = date.fromisoformat(context["publication_window"]["start"]) if context["publication_window"] else None
    works, coverage = find_school_works(
        openalex_works, schools, context["topic"], context["queries"], start, today, scope, work_type, countries,
    )
    if not works:
        return [], [], {**coverage, "verified": 0}
    school_ids = tuple(school["id"] for school in schools)
    shortlist = {}
    for school_id in school_ids:
        _, candidates = rank_researchers(works, limit=None, per_paper=3, countries=countries,
                                         require_orcid=True, school_ids=(school_id,))
        for person in doctoral_orcid_shortlist(candidates, SCHOOL_ORCID_LIMIT):
            shortlist.setdefault(person["profile_url"], person)
    fields = Counter(
        ((work.get("primary_topic") or {}).get("field") or {}).get("display_name") for work in works
    )
    subject = " ".join(filter(None, (context["scope"], *(name for name, _ in fields.most_common(3))))) or context["topic"]
    verified, checks = phd_candidates(works, countries, today, bucket, list(shortlist.values()), subject, school_ids)
    schools_by_id = {school["id"]: school for school in schools}
    enrolled = []
    for person in verified:
        school = school_for_role(person["role_evidence"], schools_by_id)
        if school and school["id"] in person["_school_papers"]:
            enrolled.append(person)
    with ThreadPoolExecutor(max_workers=6) as pool:
        completed = pool.map(lambda person: linked_doctorate_completion(person, bucket), enrolled)
        eligible = [person for person, graduated in zip(enrolled, completed) if not graduated]
    return works, eligible, {
        **coverage, "verified": len(eligible), "authors": checks["authors"], "orcid_checked": checks["checked"],
        "official_pages_checked": checks["auto_pages_checked"], "graduated": len(enrolled) - len(eligible),
        **({"official_sites_unavailable": True} if checks.get("auto_sites_unavailable") else {}),
    }


@lru_cache(maxsize=4 if HOSTED_DEMO else 32)
def wider_phd_works(topic, queries, start, today, scope, work_type, countries, _bucket):
    return find_wider_works(openalex_works, topic, queries, start, today, scope, work_type, countries)


def broader_phd_candidates(schools, context, people, scope, work_type, today, bucket, countries):
    selected = {school["id"]: school for school in schools}
    missing = {school["id"] for school in schools if not countries or school["country"] in countries}
    outside = 0
    for person in people:
        role = person["role_evidence"]
        if school := school_for_role(role, selected):
            missing.discard(school["id"])
        elif role.get("organization"):
            outside += 1
    if outside >= OTHER_SCHOOLS_TARGET and not missing:
        return [], [], None

    window = context["publication_window"]
    start = date.fromisoformat(window["start"]) if window else None
    works, coverage = wider_phd_works(context["topic"], tuple(context["queries"]), start, today, scope,
                                      work_type, countries, bucket)
    _, authors = rank_researchers(works, limit=None, per_paper=None, countries=countries,
                                   require_orcid=True, include_school_signals=True)
    known = {person["profile_url"] for person in people}
    known_orcids = {person.get("orcid_url") for person in people}
    authors = [person for person in authors if person["profile_url"] not in known
               and person.get("orcid_url") not in known_orcids]
    campus_shortlist = {}
    for school_id in sorted(missing):
        affiliated = [person for person in authors if school_id in person["_school_papers"]]
        for person in doctoral_orcid_shortlist(affiliated, SCHOOL_ORCID_LIMIT):
            campus_shortlist.setdefault(person["profile_url"], person)

    school_counts, paper_counts = Counter(), Counter()
    preferred, deferred = [], []
    if outside < OTHER_SCHOOLS_TARGET:
        for person in authors:
            institutions = person["_school_papers"].keys() - selected.keys()
            if not institutions or person["profile_url"] in campus_shortlist:
                continue
            school = person["affiliation_on_lead_work"] or min(institutions)
            paper = person["papers"][0]["work_id"]
            if school_counts[school] >= 6 or paper_counts[paper] >= 3:
                deferred.append(person)
                continue
            preferred.append(person)
            school_counts[school] += 1
            paper_counts[paper] += 1

    shortlist = [*campus_shortlist.values(), *(preferred + deferred)[:WIDER_ORCID_LIMIT]]
    verified, checks = filter_roles(shortlist, "phd", today, len(shortlist), distinct_works=False,
                                     check_limit=len(shortlist))
    candidates = []
    for person in verified:
        role = person["role_evidence"]
        country = role.get("organization_country")
        if not role.get("organization") or (countries and country and country not in countries):
            continue
        if school := school_for_role(role, selected):
            if school["id"] not in missing or school["id"] not in person["_school_papers"]:
                continue
            person["school_search"] = [school["name"]]
        candidates.append(person)
    return works, candidates, {**coverage, "orcid_checked": checks["checked"]}


def combine_phd_candidates(ranked, people, school_works, school_people, schools, queries, countries):
    by_author = {person["profile_url"]: person for person in people}
    new = {}
    for person in school_people:
        identifier = person["profile_url"]
        if identifier not in by_author:
            new[identifier] = person
        elif person.get("past_schools"):
            by_author[identifier] = {**by_author[identifier], **{
                field: person[field] for field in ("past_schools", "role_evidence") if field in person
            }}
    if not new:
        return ranked, list(by_author.values()), 0
    related = {paper["work_id"] for person in new.values() for paper, _, _ in person["_paper_evidence"]}
    works = {work["id"]: work for work in ranked}
    for work in school_works:
        if openalex_id(work["id"], "W") in related:
            works.setdefault(work["id"], work)
    combined = rank_works(list(works.values()), queries, pool_limit=None)
    _, combined_people = rank_researchers(combined, limit=None, per_paper=None, countries=countries,
                                         include_school_signals=True)
    eligible = []
    by_author.update(new)
    for person in combined_people:
        identifier = person["profile_url"]
        if identifier not in by_author:
            continue
        previous = by_author[identifier]
        for field in ("role_evidence", "past_schools"):
            if field in previous:
                person[field] = previous[field]
        if identifier in new and schools:
            institution_ids = new[identifier]["_school_papers"]
            person["school_search"] = [school["name"] for school in schools if school["id"] in institution_ids]
        elif previous.get("school_search"):
            person["school_search"] = previous["school_search"]
        eligible.append(person)
    return combined, eligible, sum(person["profile_url"] in new for person in eligible)


def current_role_in_region(person, countries):
    evidence = person["role_evidence"]
    if not evidence.get("organization") or re.search(r"\b(?:visiting|exchange|intern)\b", evidence["title"], re.I):
        return False
    if not countries:
        return True
    schools = {identifier: match["school"] for identifier, match in person["_school_papers"].items()}
    school = schools.get(evidence.get("institution_id")) or school_for_role(evidence, schools) or {}
    return (evidence.get("organization_country") or school.get("country")) in countries


def historical_school_candidates(ranked, schools, context, scope, work_type, today, bucket, countries, role):
    window = context["publication_window"]
    start = date.fromisoformat(window["start"]) if window else None
    topic, queries = context["topic"], tuple(context["queries"])
    cohort_works, cohort, cohort_errors = historical_research_works(
        openalex_json, openalex_works, schools, topic, queries, start, today, scope, work_type, countries, bucket,
    )
    wider, wider_coverage = wider_phd_works(topic, queries, start, today, scope, work_type, countries, bucket)
    related_queries = list(dict.fromkeys([*queries, *school_search_queries(topic, queries)]))
    works = {work["id"]: work for work in [*ranked, *wider, *cohort_works]}
    relevant = rank_works(list(works.values()), related_queries, pool_limit=None, min_similarity=WIDER_SIMILARITY_FLOOR)
    _, people = rank_researchers(relevant, limit=None, per_paper=None, countries=countries,
                                 include_institutions=True, include_school_signals=True)
    hinted, checked, history_errors = historical_author_hints(openalex_json, people, schools, cohort)
    shortlist = [person for person in people if person["profile_url"] in hinted][:HISTORY_CHECK_LIMIT]
    histories = confirm_earlier_schools(openalex_json, shortlist, schools, today, start or today, bucket)
    verified = [person for person in shortlist if person["profile_url"] in histories]
    if role == "phd" and verified:
        subject = " ".join(filter(None, (topic, context["scope"])))
        verified, _ = phd_candidates(relevant, countries, today, bucket, doctoral_orcid_shortlist(verified), subject,
                                     author_urls=histories)
    elif role and verified:
        verified, _ = filter_roles(verified, role, today, len(verified), distinct_works=False)
    if role:
        verified = [person for person in verified if current_role_in_region(person, countries)]
    if role == "phd" and verified:
        with ThreadPoolExecutor(max_workers=6) as pool:
            graduated = pool.map(lambda person: linked_doctorate_completion(person, bucket), verified)
            verified = [person for person, completed in zip(verified, graduated) if not completed]
    candidates = [{**person, "past_schools": histories[person["profile_url"]]} for person in verified]
    return relevant, candidates, {
        "schools": [school["name"] for school in schools], "cohort": len(cohort),
        "recent_papers": len(relevant), "authors_checked": checked,
        "historical_matches": len(histories), "verified": len(candidates),
        "unavailable_queries": cohort_errors + history_errors + wider_coverage["unavailable_queries"],
    }


@lru_cache(maxsize=8 if HOSTED_DEMO else 32)
def research_candidates(goal, scope, work_type, period, today, bucket, place, role, lead_only=False):
    scope_name = scope_labels().get(scope) if scope else None
    countries = country_codes(place) if place else ()
    topic, focus, queries, start, sampled, ranked = search_publications(
        openalex_works, goal, scope, scope_name, work_type, period, today, countries,
    )
    author_limit = ORCID_CHECK_LIMIT if role else SCHOOL_RANKING_POOL
    shortlist_limit = None if role == "phd" or (lead_only and not role) else author_limit
    _, people = rank_researchers(ranked, limit=shortlist_limit,
                                 per_paper=None if lead_only else (5 if role else 2),
                                 countries=countries, require_orcid=bool(role),
                                 include_school_signals=role != "phd")
    role_checks = None
    if role == "phd":
        subject = " ".join(filter(None, (topic, focus, scope_name)))
        with stage("roles"):
            people, role_checks = phd_candidates(ranked, countries, today, bucket, doctoral_orcid_shortlist(people), subject)
    elif role:
        people, role_checks = filter_roles(people, role, today, ORCID_CHECK_LIMIT, distinct_works=False)
    context = {
        "topic": topic,
        "queries": queries,
        "papers_checked": sampled,
        "scope": scope_name,
        "work_type": work_type,
        "place": regions()[place] if place else None,
        "role": ROLE_NAMES.get(role),
        "role_checks": role_checks,
        "publication_window": {"start": start.isoformat(), "end": today.isoformat()} if start else None,
        "retrieval": {"backend": "exact"},
    }
    return context, ranked, people, focus


@lru_cache(maxsize=64)
def discover_people(goal, scope, work_type, period, today, bucket, place="", role="", education=(), limit=AUTHOR_LIMIT,
                    lead_only=False, first_page=False):
    search_args = (goal, scope, work_type, period, today, bucket, place, role, lead_only)
    if education:
        with ThreadPoolExecutor(max_workers=1) as pool:
            school_lookup = pool.submit(education_preferences, education, bucket)
            candidates = research_candidates(*search_args)
            schools, education_status = school_lookup.result()
    else:
        candidates = research_candidates(*search_args)
        schools, education_status = education_preferences(education, bucket)
    context, ranked, shortlisted, focus = candidates
    school_coverage = wider_coverage = historical_coverage = None
    countries = country_codes(place) if place else ()
    if role == "phd" and schools:
        school_works, school_people, school_coverage = school_phd_candidates(
            schools, context, scope, work_type, today, bucket, countries,
        )
        ranked, shortlisted, added = combine_phd_candidates(
            ranked, shortlisted, school_works, school_people, schools, context["queries"], countries,
        )
        school_coverage["added"] = added
        if school_coverage["schools"]:
            broader_works, broader_people, wider_coverage = broader_phd_candidates(
                schools, context, shortlisted, scope, work_type, today, bucket, countries,
            )
            ranked, shortlisted, added = combine_phd_candidates(
                ranked, shortlisted, broader_works, broader_people, (), context["queries"], countries,
            )
            if wider_coverage is not None:
                wider_coverage["added"] = added
    if schools:
        historical_works, alumni, historical_coverage = historical_school_candidates(
            ranked, schools, context, scope, work_type, today, bucket, countries, role,
        )
        ranked, shortlisted, added = combine_phd_candidates(
            ranked, shortlisted, historical_works, alumni, (), context["queries"], countries,
        )
        historical_coverage["added"] = added
    people = choose_researchers(ranked, shortlisted, schools, today, bucket, limit, context["queries"],
                                topic=context["topic"], focus=focus, reuse_lead=role == "phd" or lead_only,
                                lead_only=lead_only, first_page=first_page and HOSTED_DEMO)
    extra = {}
    if isinstance(people, DeferredRanking):
        plan = people
        card_text(goal, plan.people + plan.duplicates, context["topic"], focus, generate_questions=False)
        cards = [{k: v for k, v in person.items() if k != "_ranking_institution"} for person in plan.first]
        extra = {"_pending": plan, "total_people": plan.total}
    else:
        cards = card_text(goal, people, context["topic"], focus, generate_questions=limit == AUTHOR_LIMIT)
    if historical_coverage is not None:
        historical_coverage["returned"] = sum(bool(person.get("past_schools")) for person in people)
    return {
        **context, "education": education_status,
        "lead_only": lead_only,
        **({"school_recall": school_coverage} if school_coverage is not None else {}),
        **({"wider_recall": wider_coverage} if wider_coverage is not None else {}),
        **({"historical_recall": historical_coverage} if historical_coverage is not None else {}),
        "people": cards, **extra,
    }


@lru_cache(maxsize=64)
def lookup_profile(name, author_id, project, today, bucket, work_id=""):
    if author_id:
        author = openalex_json(f"authors/{author_id}", {"select": AUTHOR_FIELDS})
        choices = []
    else:
        author, choices = find_author(openalex_json, name)
    if not author:
        return {"candidates": choices}
    return {"profile": build_profile(openalex_json, publication, author, project, today, bucket, work_id)}


def question_works(author, topic, work_ids, bucket):
    if not work_ids:
        return author_works(author, topic, bucket)
    return openalex_works({
        "filter": f"openalex_id:{'|'.join(work_ids)},authorships.author.id:{author},is_retracted:false",
        "select": DISCOVERY_FIELDS,
    })["results"]


class Handler(SimpleHTTPRequestHandler):
    robotics_backend = None
    searches = SearchQueue()
    pending = OrderedDict()
    pending_lock = Lock()
    feedback_lock = Lock()
    received_feedback = deque(maxlen=1024)

    def __init__(self, *args, **kwargs):
        self.timings = {}
        super().__init__(*args, directory=str(WEB), **kwargs)

    def send_json(self, status, payload, *, retry_after=None):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        if self.timings:
            self.send_header("Server-Timing", ", ".join(
                f"{stage};dur={seconds * 1000:.1f}" for stage, seconds in self.timings.items()
            ))
        if retry_after is not None:
            self.send_header("Retry-After", str(retry_after))
        self.end_headers()
        self.wfile.write(body)

    def openalex_error(self, error):
        if isinstance(error, HTTPError):
            content_type = error.headers.get_content_type()
            reason = "unspecified"
            with error:
                if content_type == "application/json":
                    try:
                        details = json.loads(error.read(4096))
                    except (OSError, ValueError):
                        details = {}
                    if isinstance(details, dict):
                        code = details.get("reason") or details.get("code")
                        if isinstance(code, str) and re.fullmatch(r"[a-z0-9_]{1,48}", code):
                            reason = code
            self.log_message("OpenAlex returned HTTP %s (%s; %s)", error.code, reason, content_type)
            if error.code in (401, 403, 429):
                return self.send_json(503, {"error": "Research data access is temporarily limited. Try again later."})
        return self.send_json(502, {"error": "Research data is temporarily unavailable. Try again shortly."})

    def compute(self, function, *args):
        if HOSTED_DEMO:
            with measure_search(self.timings):
                return self.searches.run(function, *args, timings=self.timings)
        return function(*args)

    def run_api(self, action, data):
        try:
            return action(data)
        except SearchBusy:
            return self.send_json(429, {"code": "search_busy", "error": "Search is busy. Please try again shortly."},
                                  retry_after=5)

    def do_GET(self):
        url = urlsplit(self.path)
        if url.path == "/health":
            health = {"status": "ok"}
            revision = os.environ.get("RENDER_GIT_COMMIT", "")
            if re.fullmatch(r"[a-f0-9]{40}", revision):
                health["revision"] = revision[:12]
            return self.send_json(200, health)
        if url.path == "/api/research":
            return self.run_api(self.send_publication_search, url.query)
        return super().do_GET()

    def send_publication_search(self, query_string):
        params = parse_qs(query_string)
        query = " ".join(params.get("q", [""])[0].split())
        domain = params.get("domain", ["all"])[0]
        if not 2 <= len(query) <= 200 or domain not in DOMAINS:
            return self.send_json(400, {"error": "Enter a topic of 2–200 characters and select a valid discipline."})
        try:
            result = self.compute(fetch_results, query, domain, int(monotonic() // 300))
        except (URLError, TimeoutError, ValueError, KeyError) as error:
            return self.openalex_error(error)
        return self.send_json(200, result)

    def do_POST(self):
        path = urlsplit(self.path).path
        handlers = {
            "/api/research/discover": self.send_discovery,
            "/api/research/more": self.send_more,
            "/api/research/ask": self.send_research_answer,
            "/api/research/profile": self.send_author_profile,
            "/api/research/feedback": self.send_search_feedback,
        }
        if path not in handlers:
            return self.send_json(404, {"error": "Endpoint not found."})
        if self.headers.get_content_type() != "application/json":
            return self.send_json(415, {"error": "Send the question as JSON."})
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 8192:
                raise ValueError("Invalid request size.")
            data = json.loads(self.rfile.read(length))
        except (ValueError, TypeError):
            return self.send_json(400, {"error": "Send a valid JSON request."})
        if path == "/api/research/feedback":
            return self.send_search_feedback(data)
        return self.run_api(handlers[path], data)

    def send_search_feedback(self, data):
        if not isinstance(data, dict):
            return self.send_json(400, {"error": "Choose a rating from 1 to 5 stars."})
        identifier, rating, comment = data.get("feedback_id"), data.get("rating"), data.get("comment", "")
        if (not isinstance(identifier, str) or not re.fullmatch(r"[0-9a-f]{32}", identifier)
                or type(rating) is not int or not 1 <= rating <= 5 or not isinstance(comment, str) or len(comment) > 600):
            return self.send_json(400, {"error": "Choose a rating from 1 to 5 stars and enter up to 600 characters."})

        with self.feedback_lock:
            if identifier not in self.received_feedback:
                entry = {
                    "event": "search_feedback",
                    "feedback_id": identifier,
                    "rating": rating,
                    "comment": comment.strip(),
                    "created_at": datetime.now(timezone.utc).isoformat(),
                }
                try:
                    print(json.dumps(entry), flush=True)
                except OSError:
                    return self.send_json(503, {"error": "Couldn’t save feedback. Try again shortly."})
                self.received_feedback.append(identifier)
        return self.send_json(200, {"status": "received"})

    def send_author_profile(self, data):
        if not isinstance(data, dict):
            return self.send_json(400, {"error": "Enter a researcher's name."})
        name, author_id, project, work_id = (data.get(key, "") for key in ("name", "author", "project", "work_id"))
        if (not all(isinstance(value, str) for value in (name, author_id, project, work_id))
                or not 2 <= len(name.strip()) <= 100 or not any(char.isalpha() for char in name)
                or (work_id and not re.fullmatch(r"W\d{1,16}", work_id))
                or (author_id and not re.fullmatch(r"A\d{1,16}", author_id)) or len(project.strip()) > 420):
            return self.send_json(400, {"error": "Enter a name of 2–100 characters and up to 420 characters of project context."})
        try:
            output = self.compute(lookup_profile, " ".join(name.split()), author_id, project.strip(),
                                  date.today(), int(monotonic() // 300), work_id)
        except (URLError, TimeoutError, ValueError, KeyError) as error:
            return self.openalex_error(error)
        return self.send_json(200, output)

    def send_discovery(self, data):
        goal = data.get("goal") if isinstance(data, dict) else None
        if not isinstance(goal, str) or not 8 <= len(goal.strip()) <= 420:
            return self.send_json(400, {"error": "Describe who you want to meet and why in 8–420 characters."})
        scope, work_type, period = data.get("scope", ""), data.get("work_type", ""), data.get("period", "all")
        place, role = data.get("place", ""), data.get("role", "")
        education = data.get("education", {})
        limit = data.get("limit", AUTHOR_LIMIT)
        lead_only = data.get("lead_only", True)
        first_page = data.get("first_page", False)
        if (not all(isinstance(value, str) for value in (scope, work_type, period, place, role))
                or not isinstance(lead_only, bool) or not isinstance(first_page, bool)
                or type(limit) is not int or not AUTHOR_LIMIT <= limit <= MAX_DISCOVERY_RESULTS):
            return self.send_json(400, {"error": "Choose valid research filters."})
        if (not isinstance(education, dict) or any(
            level not in EDUCATION_LEVELS or not isinstance(name, str) or len(name) > 120
            for level, name in education.items()
        )):
            return self.send_json(400, {"error": "Enter up to 120 characters per school in Your education experience."})
        education = tuple((level, " ".join(education[level].split()))
                          for level in EDUCATION_LEVELS if education.get(level, "").strip())
        if ((scope and scope not in scope_labels()) or (work_type and work_type not in catalog()["work_types"])
                or period not in PERIOD_MONTHS or (place and place not in regions()) or (role and role not in ROLE_NAMES)):
            return self.send_json(400, {"error": "Choose valid research filters."})
        try:
            goal = goal.strip()
            bucket = int(monotonic() // 300)
            if self.robotics_backend and not (scope or work_type or place or role) and period == "all" and (intent := robotics_intent(goal)):
                result = self.compute(discover_robotics, goal, intent, bucket, self.robotics_backend, education,
                                      limit, lead_only)
            else:
                result = self.compute(discover_people, goal, scope, work_type, period, date.today(), bucket,
                                      place, role, education, limit, lead_only, first_page)
        except SearchPlannerUnavailable:
            return self.send_json(503, {"error": "The local search model is unavailable. Try again shortly."})
        except InvalidModelAnswer:
            return self.send_json(502, {"error": "Could not plan a search. Try describing a specific kind of research."})
        except (URLError, TimeoutError, ValueError, KeyError) as error:
            return self.openalex_error(error)
        except (ImportError, FileNotFoundError):
            return self.send_json(503, {"error": "Local embedding is unavailable. Install requirements.txt and the MiniLM model files."})
        output = {**result, "feedback_id": uuid4().hex}
        if plan := output.pop("_pending", None):
            token = uuid4().hex
            with self.pending_lock:
                self.pending[token] = (monotonic() + 900, plan)
                while len(self.pending) > 64:
                    self.pending.popitem(last=False)
            output["continuation"] = token
        return self.send_json(200, output)

    def send_more(self, data):
        token = data.get("continuation") if isinstance(data, dict) else None
        if not isinstance(token, str) or not re.fullmatch(r"[a-f0-9]{32}", token):
            return self.send_json(400, {"error": "Invalid search continuation."})
        with self.pending_lock:
            expires, plan = self.pending.get(token, (0, None))
            if expires <= monotonic():
                self.pending.pop(token, None)
                plan = None
        if plan is None:
            return self.send_json(410, {"error": "These results expired. Run your search again."})
        return self.send_json(200, {"people": self.compute(plan.finish)})

    def send_research_answer(self, data):
        try:
            author = data["author"]
            topic = " ".join(data["topic"].split())
            question = data["question"].strip()
            work_ids = data.get("work_ids", [])
            if not (
                isinstance(author, str) and re.fullmatch(r"A\d{1,16}", author)
                and 2 <= len(topic) <= 200 and 8 <= len(question) <= 400
                and isinstance(work_ids, list) and len(work_ids) <= 2
                and all(isinstance(work_id, str) and re.fullmatch(r"W\d{1,16}", work_id) for work_id in work_ids)
            ):
                raise ValueError("Invalid question fields.")
        except (ValueError, KeyError, TypeError, AttributeError):
            return self.send_json(400, {"error": "Choose a researcher and enter a question of 8–400 characters."})

        try:
            works = self.compute(question_works, author, topic, tuple(work_ids), int(monotonic() // 300))
        except (URLError, TimeoutError, ValueError, KeyError) as error:
            return self.openalex_error(error)
        name, sources = select_evidence(works, author, question)
        try:
            answer = answer_question(question, name, sources)
        except InvalidModelAnswer:
            return self.send_json(502, {"error": "The answer could not be verified against the papers. Try a more specific question."})
        except (URLError, TimeoutError):
            return self.send_json(503, {"error": "The local answer model is unavailable. Try again shortly."})
        return self.send_json(200, {**answer, "papers_checked": len(sources)})


class ResearchServer(ThreadingHTTPServer):
    request_queue_size = 32


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=os.environ.get("PORT", "8770"))
    parser.add_argument("--robotics-backend", choices=("hnsw", "exact"),
                        help="Enable the opt-in tactile robotics index for unfiltered robotics searches.")
    args = parser.parse_args()
    Handler.robotics_backend = args.robotics_backend
    if HOSTED_DEMO:
        from compare import encode

        encode(["research collaborators"])
    with ResearchServer((args.host, args.port), Handler) as server:
        print(f"Research Signals: http://{args.host}:{server.server_port}/", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
