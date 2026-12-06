"""Small, evidence-backed institution signals for researcher search."""

from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from functools import lru_cache
import re
from urllib.error import URLError
from urllib.parse import urlencode

from academic_directories import normalized
from researcher_roles import ORCID_URL, orcid_affiliations, organization_ror, partial_date


SCHOOL_ID = re.compile(r"I\d{1,16}")
SCHOOL_FIELDS = "id,display_name,display_name_alternatives,display_name_acronyms,type,ror,country_code,geo"
RESEARCH_BOOST = 0.08
SHARED_SCHOOL_BOOST = 0.18
HISTORY_ORCID_LIMIT = 12


def school_name(value):
    return normalized(value or "").removeprefix("the ")


def school_choice(institution):
    identifier = (institution.get("id") or "").removeprefix("https://openalex.org/")
    if (institution.get("type") != "education" or not SCHOOL_ID.fullmatch(identifier)
            or not institution.get("display_name")):
        return None
    geo = institution.get("geo") or {}
    return {
        "id": identifier,
        "name": institution["display_name"],
        "country": institution.get("country_code"),
        "ror": institution.get("ror"),
        "city": geo.get("city"),
        "region": geo.get("region"),
        "country_name": geo.get("country"),
    }


@lru_cache(maxsize=128)
def resolve_school(openalex_json, query, _bucket):
    name, separator, location = query.partition(",")
    name, location = name.strip(), normalized(location)

    def search(text):
        return openalex_json("institutions", {
            "search": text, "filter": "type:education", "select": SCHOOL_FIELDS, "per_page": 20,
        })["results"]

    def matches(rows, submitted, place):
        exact, short = {}, {}
        key = school_name(submitted)
        for row in rows:
            if not (school := school_choice(row)):
                continue
            geographic = normalized(" ".join(str(school[field]) for field in ("city", "region", "country", "country_name")
                                              if school[field]))
            if place and not set(place.split()) <= set(geographic.split()):
                continue
            names = {school_name(label) for label in [school["name"], *(row.get("display_name_alternatives") or [])]}
            aliases = {school_name(label) for label in row.get("display_name_acronyms") or []}
            if key in names | aliases:
                exact[school["id"]] = school
            elif key in {label.removesuffix(" university") for label in names}:
                short[school["id"]] = school
        return exact or short

    try:
        choices = matches(search(query), query, "")
        if not choices and separator and name:
            rows = search(name)
            choices = matches(rows, query, "") or matches(rows, name, location)
        # Support a city suffix with or without a comma, without guessing a campus.
        if not choices and not separator and len(name.split()) >= 3:
            parent, city = name.rsplit(maxsplit=1)
            choices = matches(search(parent), parent, normalized(city))
    except (URLError, OSError, ValueError, KeyError):
        return None
    return next(iter(choices.values())) if len(choices) == 1 else None


def unambiguous_institutions(authorship):
    institutions = tuple(item for item in authorship.get("institutions") or [] if item.get("display_name"))
    if len(institutions) <= 1:
        return institutions
    # Each raw affiliation can map to multiple institutions, especially for acronyms.
    ids = {row["institution_ids"][0] for row in authorship.get("affiliations") or []
           if len(row.get("institution_ids") or []) == 1}
    for raw in authorship.get("raw_affiliation_strings") or []:
        text = f" {normalized(raw)} "
        matched = [item for item in institutions if f" {school_name(item['display_name'])} " in text]
        if len(matched) == 1:
            ids.add(matched[0].get("id"))
    return tuple(item for item in institutions if item.get("id") and item["id"] in ids)


def school_for_role(role, schools):
    if not role:
        return None
    name = school_name(role.get("organization"))
    ror = role.get("organization_ror")
    country = role.get("organization_country")
    choices = [school for school in schools.values()
               if (ror and school.get("ror") == ror)
               or (name and school_name(school["name"]) == name and (not ror or not school.get("ror"))
                   and (not country or school.get("country") == country))]
    return choices[0] if len(choices) == 1 else None


def orcid_school_sources(person, schools, today, *, past_only=False):
    if not (match := ORCID_URL.fullmatch(person.get("orcid_url") or "")):
        return {}
    matches = {}
    for kind in ("education", "employment"):
        try:
            groups = orcid_affiliations(match[1], kind, today).get("affiliation-group", [])
        except (URLError, OSError, ValueError):
            continue
        for group in groups:
            for summary in group.get("summaries", []):
                item = summary.get(f"{kind}-summary") or {}
                if (start := partial_date(item.get("start-date"))) and start > today:
                    continue
                end = partial_date(item.get("end-date"))
                if past_only and (not end or end > today):
                    continue
                organization = item.get("organization") or {}
                ror = organization_ror(organization)
                country = (organization.get("address") or {}).get("country")
                for school in schools:
                    if ror and school.get("ror"):
                        same = ror == school["ror"]
                    else:
                        same = (country and country == school["country"]
                                and school_name(organization.get("name")) == school_name(school["name"]))
                    if same:
                        evidence = {"title": f"ORCID {kind}", "url": person["orcid_url"]}
                        if past_only:
                            evidence["detail"] = (item.get("role-title") or kind.title()).strip()
                            evidence["period"] = f"{start.year}–{end.year}" if start and start.year != end.year else str(end.year)
                        matches.setdefault(school["id"], [evidence])
        if len(matches) == len(schools):
            break
    return matches


@lru_cache(maxsize=128)
def school_publication_sources(openalex_json, author_ids, school_ids, _bucket, before=None):
    if not author_ids:
        return {}
    filters = f"author.id:{'|'.join(author_ids)},institutions.id:{'|'.join(school_ids)},is_retracted:false"
    if before:
        filters += f",to_publication_date:{before - timedelta(days=1)}"
    try:
        rows = openalex_json("works", {
            "filter": filters, "select": "id,doi,title,authorships,publication_date",
            "per_page": 100, "sort": "publication_date:desc",
        })["results"]
    except (URLError, OSError, ValueError, KeyError):
        return {}
    selected = set(author_ids)
    wanted = set(school_ids)
    sources = defaultdict(lambda: defaultdict(dict))
    for work in rows:
        published = work.get("publication_date") or ""
        if before and (not published or published >= before.isoformat()):
            continue
        for authorship in work.get("authorships") or []:
            identifier = ((authorship.get("author") or {}).get("id") or "").removeprefix("https://openalex.org/")
            if identifier not in selected or not work.get("title"):
                continue
            doi = work.get("doi") or ""
            paper = {"title": work["title"], "url": doi if doi.startswith("https://doi.org/") else work["id"]}
            if before:
                paper.update(detail="Publication affiliation", period=published[:4])
            school_keys = {row["id"].removeprefix("https://openalex.org/")
                           for row in unambiguous_institutions(authorship) if row.get("id")}
            for school_id in school_keys & wanted:
                sources[identifier][school_id].setdefault(normalized(paper["title"]), paper)
    return {author: dict(by_school) for author, by_school in sources.items()}


def shared_school_sources(openalex_json, people, schools, roles, today, bucket):
    school_ids = tuple(sorted(school["id"] for school in schools))
    school_keys = set(school_ids)
    sources = defaultdict(dict)
    for person in people:
        identifier = person["id"]
        for match in person.get("past_schools", ()):
            if match["school_id"] in school_keys:
                sources[identifier][match["school_id"]] = match["sources"]
        if roles[identifier] and roles[identifier]["id"] in school_ids:
            evidence = person["role_evidence"]
            sources[identifier][roles[identifier]["id"]] = [
                {"title": evidence.get("source") or "ORCID role evidence", "url": evidence["url"]},
            ]
    pending = [person for person in people if len(sources[person["id"]]) < len(school_ids)]
    if not pending:
        return sources
    # Check researchers with a possible publication link first when ORCID reads are bounded.
    orcid_candidates = sorted((person for person in pending if person.get("orcid_url")), key=lambda person: not (
        person["_school_papers"].keys() & school_keys
    ))[:HISTORY_ORCID_LIMIT]
    with ThreadPoolExecutor(max_workers=7) as pool:
        works = pool.submit(school_publication_sources, openalex_json,
                            tuple(sorted(person["id"] for person in pending)), school_ids, bucket)
        histories = pool.map(lambda person: orcid_school_sources(person, schools, today), orcid_candidates)
        for person, evidence_by_school in zip(orcid_candidates, histories):
            for school_id, evidence in evidence_by_school.items():
                sources[person["id"]].setdefault(school_id, evidence)
        by_author = works.result()
    for person in pending:
        identifier = person["id"]
        for school_id in school_ids:
            if school_id in sources[identifier]:
                continue
            papers = {**person["_school_papers"].get(school_id, {}).get("sources", {}),
                      **by_author.get(identifier, {}).get(school_id, {})}
            # A single source record can inherit a coauthor's institution.
            distinct = {paper["url"]: paper for paper in papers.values()}
            if len(distinct) >= 2:
                sources[identifier][school_id] = list(distinct.values())[:2]
    return sources


def leading_subfield(works):
    fields = {}
    scores = defaultdict(float)
    for rank, work in enumerate(works[:12], 1):
        subfield = (work.get("primary_topic") or {}).get("subfield") or {}
        identifier = (subfield.get("id") or "").rsplit("/", 1)[-1]
        if identifier.isdigit() and subfield.get("display_name"):
            fields[identifier] = subfield["display_name"]
            scores[identifier] += 1 / rank
    if not scores:
        return None
    identifier = max(scores, key=scores.get)
    return identifier, fields[identifier]


@lru_cache(maxsize=128)
def institution_research(openalex_json, school_ids, subfield, today, _bucket):
    start = date(today.year - 4, 1, 1)
    filters = (f"primary_topic.subfield.id:{subfield},from_publication_date:{start},"
               f"to_publication_date:{today},is_retracted:false")

    def counts(top_cited):
        query = f"institutions.id:{'|'.join(school_ids)},{filters}"
        if top_cited:
            query += ",citation_normalized_percentile.is_in_top_10_percent:true"
        groups = openalex_json("works", {"filter": query, "group_by": "institutions.id", "per_page": 200})["group_by"]
        return {row["key"].rsplit("/", 1)[-1]: row["count"] for row in groups if row.get("key")}

    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            totals, top = pool.map(counts, (False, True))
    except (URLError, OSError, ValueError, KeyError):
        return {}
    metrics = {}
    for identifier in school_ids:
        total = totals.get(identifier, 0)
        if total < 20 or identifier not in top:
            continue
        cited = min(total, top[identifier])
        # A 10% prior over 100 works keeps small samples close to the baseline.
        share = (cited + 10) / (total + 100)
        bonus = RESEARCH_BOOST * min(1.0, max(0.0, (share - 0.10) / 0.15))
        if bonus:
            query = f"institutions.id:{identifier},{filters}"
            metrics[identifier] = {"works": total, "top_cited": cited, "start": start.year, "bonus": bonus,
                                   "url": "https://openalex.org/works?" + urlencode({"filter": query})}
    return metrics


def rank_with_schools(openalex_json, people, works, education, today, bucket):
    if not people:
        return []
    schools = {}
    for work in works:
        for authorship in work.get("authorships") or []:
            for institution in authorship.get("institutions") or []:
                if choice := school_choice(institution):
                    schools.setdefault(choice["id"], choice)
    schools.update((school["id"], school) for school in education)
    roles = {person["id"]: school_for_role(person.get("role_evidence"), schools) for person in people}
    lead_schools = {person["id"]: roles[person["id"]] or next(
        (item["school"] for item in person["_school_papers"].values()), None,
    ) for person in people}
    subfield = leading_subfield(works)
    school_ids = tuple(sorted({row["id"] for row in lead_schools.values() if row}))
    with ThreadPoolExecutor(max_workers=2) as pool:
        impact = pool.submit(institution_research, openalex_json, school_ids, subfield[0], today, bucket) if (
            subfield and school_ids
        ) else None
        shared = shared_school_sources(openalex_json, people, education, roles, today, bucket) if education else {}
        signals = impact.result() if impact else {}
    ranked = []
    for person in people:
        choice = lead_schools[person["id"]]
        metric = signals.get(choice["id"]) if choice else None
        match = shared.get(person["id"])
        result = dict(person)
        base = result.pop("_relevance")
        result.pop("_school_papers")
        role = person.get("role_evidence") or {}
        role_school = (roles[person["id"]] or {}).get("name") or role.get("organization")
        result["_ranking_institution"] = school_name(
            role_school or (choice or {}).get("name") or person.get("affiliation_on_lead_work")
        )
        boost = 0.0
        if metric:
            boost += metric["bonus"]
            result["school_research"] = {**metric, "school": choice["name"], "subfield": subfield[1]}
        if match:
            boost += SHARED_SCHOOL_BOOST
            result["shared_schools"] = [
                {"school": school["name"], "sources": match[school["id"]]}
                for school in education if school["id"] in match
            ]
        ranked.append((base * (1 + boost), result))
    return [person for _, person in sorted(ranked, key=lambda entry: -entry[0])]
