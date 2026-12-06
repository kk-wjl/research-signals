"""Verify doctoral enrollment against registered public school and lab rosters."""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
import re
from typing import NamedTuple
import unicodedata
from urllib.error import URLError
from urllib.parse import urljoin, urlsplit

from academic_site_search import DOCTORAL_LIST, campus_home, campus_page, discover_academic_pages
from official_web import fetch_page


class Directory(NamedTuple):
    institution_id: str
    institution: str
    url: str
    source: str
    section: str
    section_confirms_role: bool = True


DIRECTORIES = (
    Directory("I157725225", "University of Illinois Urbana-Champaign",
              "https://www.saurabhg.web.illinois.edu/members.html", "Lab roster", "Current", False),
    Directory("I157725225", "University of Illinois Urbana-Champaign",
              "https://yxw.cs.illinois.edu/students/", "University directory", "PhD Students"),
    Directory("I27837315", "University of Michigan",
              "https://www.mmintlab.com/people/", "Lab roster", "Members", False),
    Directory("I86519309", "The University of Texas at Austin",
              "https://amrl.cs.utexas.edu/people.html", "Lab roster", "Ph.D. Students"),
    Directory("I205783295", "Cornell University",
              "https://kuanfang.github.io/", "Lab roster", "PhD Students"),
    Directory("I205783295", "Cornell University",
              "https://rgb.cs.cornell.edu/people/", "University directory", "PhD Students"),
    Directory("I74973139", "Carnegie Mellon University",
              "https://lecar-lab.github.io/people.html", "Lab roster", "PhD Students"),
)

HEADINGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
INACTIVE = re.compile(r"\b(?:alumni?|past|previous|former|emerit\w*|graduated|visiting)\b", re.I)
PHD_STATUS = re.compile(r"^(?:ph\.?\s*d\.?|doctoral)\s+(?:student|candidate)\b", re.I)
COMPLETED_PHD = re.compile(
    r"\b(?:i|he|she|they) (?:have |has )?(?:recently )?(?:received|earned|completed|obtained) "
    r"(?:my |his |her |their |an? |the )?(?:ph\.?\s*d\.?|doctorate|doctoral degree|doctor of philosophy)\b", re.I,
)
PERSONAL_LINK_LABELS = {"website", "homepage", "personal website", "personal homepage"}
ONGOING_PHD = re.compile(r"^ph\.?\s*d\.?,.*?\b((?:19|20)\d{2})\s*[-–—]\s*(?:present)?$", re.I)
PAGE_LIMIT = 12
SCHOOL_LIMIT = 6
INSTITUTION_LOOKUP_LIMIT = 24
GENERAL_MEMBER_HEADING = {"people", "members", "current members", "team", "graduate students"}
ACADEMIC_UNIT = re.compile(r"\b(?:department|school|division|faculty|college|cent(?:er|re)) of (.+)$")


def normalized(text):
    folded = unicodedata.normalize("NFKD", text.casefold())
    return " ".join(re.findall(r"[^\W_]+", "".join(c for c in folded if not unicodedata.combining(c))))


def roster_names(blocks, directory, today):
    """Read named entries inside this source's current doctoral or member section."""
    names = set()
    active_level, inactive_level = None, None
    for index, (tag, value) in enumerate(blocks):
        level = int(tag[1]) if tag in HEADINGS else None
        if level is not None:
            if active_level is not None and level <= active_level:
                active_level = None
            if inactive_level is not None and level <= inactive_level:
                inactive_level = None
            if INACTIVE.search(value):
                inactive_level = level
            if inactive_level is None and normalized(value) == normalized(directory.section):
                active_level = level
                continue
        if active_level is None or inactive_level is not None or INACTIVE.search(value):
            continue

        # Some directories put the role on the same row, others use the next block.
        name, separator, detail = value.partition(" (")
        if "|" in name:
            name, detail = (part.strip() for part in name.split("|", 1))
            separator = "|"
        key = normalized(name)
        if not 2 <= len(key.split()) <= 8:
            continue
        if directory.section_confirms_role:
            names.add(key)
            continue

        if separator:
            detail = detail.rstrip(")").strip()
        elif index + 1 < len(blocks) and blocks[index + 1][0] not in HEADINGS:
            detail = blocks[index + 1][1]
        if INACTIVE.search(detail):
            continue
        ongoing = ONGOING_PHD.fullmatch(detail)
        if PHD_STATUS.match(detail) or (ongoing and int(ongoing[1]) <= today.year):
            names.add(key)
    return names


@lru_cache(maxsize=96)
def read_roster(directory, today, _cache_bucket):
    parts = urlsplit(directory.url)
    page = fetch_page(directory.url, {parts.netloc: (parts.path, directory.source)})
    if page is None:
        return None
    return page["url"], roster_names(page["blocks"], directory, today)


def check_directories(people, today, cache_bucket):
    people_by_institution = {}
    for person in people:
        for institution_id in person.get("institution_ids", ()):
            people_by_institution.setdefault(institution_id, []).append(person)
    sources = [directory for institution_id in people_by_institution
               for directory in DIRECTORIES if directory.institution_id == institution_id][:PAGE_LIMIT]
    matches, checked = {}, 0
    with ThreadPoolExecutor(max_workers=6) as pool:
        results = pool.map(lambda source: read_roster(source, today, cache_bucket), sources)
        for directory, result in zip(sources, results):
            if result is None:
                continue
            checked += 1
            url, names = result
            candidates = people_by_institution[directory.institution_id]
            keys = Counter(normalized(person["name"]) for person in candidates)
            for person in candidates:
                key = normalized(person["name"])
                if key in names and keys[key] == 1:
                    matches.setdefault(person["profile_url"], {
                        "title": "PhD student", "organization": directory.institution,
                        "institution_id": directory.institution_id, "url": url, "source": directory.source,
                    })
    return matches, {"directory_pages_checked": checked, "directory_pages_unavailable": len(sources) - checked}


def doctoral_names(page, names, today):
    """Accept current doctoral roster headings or an explicit role on a named profile."""
    blocks = page["blocks"]
    verified = set()
    for tag, heading in blocks:
        if tag not in HEADINGS:
            continue
        key = normalized(heading)
        doctoral = bool(DOCTORAL_LIST.fullmatch(key))
        if doctoral or key in GENERAL_MEMBER_HEADING:
            directory = Directory("", "", page["url"], "University website", heading, doctoral)
            verified.update(roster_names(blocks, directory, today) & names)

    for index, (tag, heading) in enumerate(blocks):
        name = normalized(heading)
        if tag != "h1" or name not in names:
            continue
        for next_tag, detail in blocks[index + 1:index + 4]:
            if next_tag in HEADINGS:
                break
            if INACTIVE.search(detail):
                continue
            first_person = re.sub(r"^I(?: am|['’]m) (?:currently )?an? ", "", detail, flags=re.I)
            if PHD_STATUS.match(first_person):
                verified.add(name)
                break
    return verified


def linked_doctorate_completion(person, cache_bucket):
    """Check for a completed doctorate on a profile linked beside a roster entry."""
    evidence = person["role_evidence"]
    if evidence.get("source") != "University website" or not (site := campus_home(evidence["url"])):
        return False
    roster = campus_page(*site, cache_bucket)
    if not roster:
        return False
    name = normalized(person["name"])
    links = {
        urljoin(roster["url"], href)
        for (_, line), block_links in zip(roster["blocks"], roster["links_by_block"])
        if normalized(line) == name
        for href, label in block_links
        if normalized(label) in PERSONAL_LINK_LABELS
    }
    if len(links) != 1 or not (site := campus_home(next(iter(links)))):
        return False
    page = campus_page(*site, cache_bucket)
    if not page:
        return False
    intro = page["blocks"][:14]
    named = any(tag in HEADINGS | {"title"} and normalized(line) == name for tag, line in intro)
    paragraphs = [line for tag, line in intro if tag == "p"][:3]
    return named and any(COMPLETED_PHD.search(line) for line in paragraphs)


def department_hints(authors, school):
    campus_name = normalized(school)
    units = Counter()
    for author in authors[:8]:
        author_units = set()
        for raw in author.get("affiliation_labels", ()):
            for part in re.split(r"[,;|]", raw):
                label = " ".join(normalized(part).replace(campus_name, " ").split())
                unit = ACADEMIC_UNIT.search(label)
                if unit and 1 <= len(unit[1].split()) <= 8:
                    author_units.add(unit[1])
        units.update(sorted(author_units))
    return " ".join(unit for unit, _ in units.most_common(2))


def check_academic_sites(openalex_json, people, topic, today, cache_bucket):
    candidates = {}
    for person in people:
        for institution_id in person["institution_ids"]:
            candidates.setdefault(institution_id, []).append(person)
    coverage = {"auto_schools_checked": 0, "auto_pages_checked": 0, "auto_matches": 0}
    if not candidates:
        return {}, coverage
    institution_ids = list(candidates)[:INSTITUTION_LOOKUP_LIMIT]
    try:
        data = openalex_json("institutions", {
            "filter": "ids.openalex:" + "|".join(institution_ids),
            "select": "id,display_name,homepage_url,type,country_code", "per_page": len(institution_ids),
        })
        schools = {row["id"].rsplit("/", 1)[-1]: row for row in data["results"]
                   if row.get("type") == "education" and row.get("homepage_url")}
    except (URLError, TimeoutError, ValueError, KeyError):
        return {}, {**coverage, "auto_sites_unavailable": True}

    schools = [(identifier, schools[identifier]) for identifier in institution_ids if identifier in schools][:SCHOOL_LIMIT]

    def check_school(item):
        identifier, school = item
        authors = candidates[identifier]
        keys = Counter(normalized(person["name"]) for person in authors)
        by_name = {normalized(author["name"]): author["profile_url"] for author in authors
                   if keys[normalized(author["name"])] == 1}
        subject = " ".join((topic, department_hints(authors, school["display_name"])))
        matches, visited = discover_academic_pages(
            school["homepage_url"], subject, by_name, cache_bucket,
            lambda page: doctoral_names(page, by_name.keys(), today),
        )
        return {by_name[name]: {"title": "PhD student", "organization": school["display_name"],
                                "institution_id": identifier, "organization_country": school.get("country_code"),
                                "url": url, "source": "University website"}
                for name, url in matches.items()}, visited

    matches = {}
    with ThreadPoolExecutor(max_workers=SCHOOL_LIMIT) as pool:
        for found, visited in pool.map(check_school, schools):
            coverage["auto_schools_checked"] += bool(visited)
            coverage["auto_pages_checked"] += visited
            for author_id, evidence in found.items():
                matches.setdefault(author_id, evidence)
    coverage["auto_matches"] = len(matches)
    return matches, coverage
