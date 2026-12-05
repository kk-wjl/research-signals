"""Follow public author-homepage links from ORCID or a verified arXiv work."""

from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
import json
import re
from urllib.error import URLError
from urllib.parse import urljoin, urlsplit
from urllib.request import Request, urlopen

from academic_directories import HEADINGS, normalized
from academic_site_search import campus_home, campus_page, campus_url, discover_academic_pages, words
from researcher_roles import ORCID_URL


ARXIV = re.compile(r"https://arxiv\.org/abs/(\d{4}\.\d{4,5})(?:v\d+)?")
ARXIV_DOI = re.compile(r"https://doi\.org/10\.48550/arxiv\.(\d{4}\.\d{4,5})", re.I)
PROJECT_LINK = re.compile(r"this (?:https? )?url|(?:official )?project(?: page| website| site)?|website", re.I)
BIO_SECTION = {"about", "about me", "biography", "bio", "bio sketch", "about me 中文"}
ROLE_LINE = re.compile(r"\b(?:ph\.?\s*d\.?|doctoral|professor|postdoctoral|researcher)\b", re.I)
BIO_LINE = re.compile(r"\b(?:research|university|degree|m\.?s\.?|masc|b\.?s\.?|ph\.?\s*d\.?)\b", re.I)
CURRENT = re.compile(r"^(?:i[’']m|i am|currently|i work)\b", re.I)
ADVISOR = r"\b(?:(?:co[- ]?)?(?:advised|supervised) by|under the supervision of)\s+"
COLLABORATOR = r"\b(?:in (?:close )?collaboration|collaborat(?:e|ing)|work(?:ing) closely) with\s+"
PERSON_NAME = r"[A-Z][a-zÀ-ÖØ-öø-ÿ'’.-]+(?:\s+[A-Z][a-zÀ-ÖØ-öø-ÿ'’.-]+){1,4}"
BIO_SENTENCE = re.compile(r"(?<!Prof\.)(?<!Dr\.)(?<![A-Z]\.)(?<=[.!?])\s+(?=[A-Z])")


def public_page(url, bucket):
    site = campus_home(url)
    if not site:
        return None
    domain, target = site
    if domain.endswith(".edu"):
        domain = ".".join(domain.split(".")[-2:])
    return campus_page(domain, target, bucket)


def arxiv_url(work):
    if match := ARXIV_DOI.fullmatch(work.get("doi") or ""):
        return f"https://arxiv.org/abs/{match[1]}"
    for location in work.get("locations") or []:
        url = location.get("landing_page_url") or ""
        if match := ARXIV.fullmatch(url):
            return f"https://arxiv.org/abs/{match[1]}"
    return None


def orcid_sites(orcid):
    if not (match := ORCID_URL.fullmatch(orcid or "")):
        return []
    request = Request(f"https://pub.orcid.org/v3.0/{match[1]}/person",
                      headers={"Accept": "application/vnd.orcid+json", "User-Agent": "Research-Signals"})
    try:
        with urlopen(request, timeout=3) as response:
            person = json.load(response)
    except (URLError, OSError, ValueError):
        return []
    links = (person.get("researcher-urls") or {}).get("researcher-url") or []
    websites = [(entry.get("url") or {}).get("value") for entry in links]
    return [url for url in websites if campus_home(url)][:3]


@lru_cache(maxsize=384)
def publication_sites(url, name, bucket):
    page = campus_page("arxiv.org", url, bucket)
    if not page or not any(normalized(label) == name for _, label in page["links"]):
        return []
    links = [urljoin(page["url"], href) for href, label in page["links"] if PROJECT_LINK.fullmatch(label.strip())]
    return [link for link in links if campus_home(link) and urlsplit(link).hostname != "arxiv.org"][:2]


def profile_intro(page, name, institutional=False):
    blocks = page["blocks"]

    def matches(text):
        title = normalized(re.split(r"\s+[|–—-]\s+", text, maxsplit=1)[0])
        title = re.sub(r"^(?:prof|professor|dr) ", "", title)
        return re.sub(r" (?:ph d|phd)$", "", title) == name

    def paragraphs(start):
        intro = []
        for tag, text in blocks[start:start + 14]:
            if tag in HEADINGS and normalized(text) not in BIO_SECTION:
                break
            if tag == "p" and (BIO_LINE.search(text) or ROLE_LINE.search(text)) and "@" not in text:
                intro.append(" ".join(text.replace(" | ", " ").split()))
        return intro[:4]

    for index, (tag, text) in enumerate(blocks[:24]):
        if tag in HEADINGS | {"p"} and matches(text) and (intro := paragraphs(index + 1)):
            return intro
    if any(tag == "title" and matches(text) for tag, text in blocks[:3]):
        bio = next((index for index, (tag, text) in enumerate(blocks[:40])
                    if tag in HEADINGS and normalized(text) in BIO_SECTION), None)
        if bio is not None:
            return paragraphs(bio + 1)
    if institutional:
        for index, (tag, text) in enumerate(blocks[:90]):
            if tag not in HEADINGS or normalized(text) not in BIO_SECTION:
                continue
            intro = paragraphs(index + 1)
            if intro and normalized(intro[0]).removeprefix("dr ").removeprefix("prof ").startswith(name + " "):
                return intro
    return []


def project_urls(pool, author, works, bucket):
    urls = list(dict.fromkeys(filter(None, map(arxiv_url, works))))[:4]
    name = normalized(author["display_name"])
    return list(dict.fromkeys(link for batch in pool.map(lambda url: publication_sites(url, name, bucket), urls)
                              for link in batch))


def homepage(author, works, bucket):
    """A candidate page must name the author and contain biographical text."""
    name = normalized(author["display_name"])
    with ThreadPoolExecutor(max_workers=5) as pool:
        orcid = pool.submit(orcid_sites, author.get("orcid"))
        projects = project_urls(pool, author, works, bucket)
        direct = orcid.result()
        for page in pool.map(lambda url: public_page(url, bucket), list(dict.fromkeys(projects + direct))[:8]):
            if not page:
                continue
            if intro := profile_intro(page, name):
                return page, intro
            profiles = list(dict.fromkeys(urljoin(page["url"], href) for href, label in page["links"]
                                          if normalized(label) == name and campus_home(urljoin(page["url"], href))))
            for url in profiles[:2]:
                candidate = public_page(url, bucket)
                if candidate and (intro := profile_intro(candidate, name)):
                    return candidate, intro
    return None, []


def campus_topics(author, works, school_id):
    units = []
    for work in works[:10]:
        for row in work.get("authorships") or []:
            if ((row.get("author") or {}).get("id") == author["id"]
                    and any(school["id"] == school_id for school in row.get("institutions") or [])):
                units.extend(row.get("raw_affiliation_strings") or [])
    labels = [topic.get("display_name") or "" for topic in (author.get("topics") or [])[:3]]
    labels.extend(work["title"] for work in works[:2])
    if any("computer science" in unit.lower() for unit in units):
        units.append("CS")
    return " ".join([*labels, *dict.fromkeys(units)])


def official_profiles(openalex_json, author, works, bucket):
    """Follow trusted institutional roots and university links on verified project pages."""
    own_rows = [row for work in works[:5] for row in work.get("authorships") or []
                if (row.get("author") or {}).get("id") == author["id"]]
    pool_ids = [school for row in own_rows for school in row.get("institutions") or []]
    pool_ids.extend(author.get("last_known_institutions") or [])
    ids = list(dict.fromkeys(school["id"].rsplit("/", 1)[-1] for school in pool_ids if school.get("id")))[:6]
    if not ids:
        return []
    try:
        institutions = openalex_json("institutions", {
            "filter": "ids.openalex:" + "|".join(ids), "select": "id,homepage_url,type,display_name",
            "per_page": len(ids),
        })["results"]
    except (URLError, OSError, ValueError, KeyError):
        return []
    institutions = {school["id"].rsplit("/", 1)[-1]: school for school in institutions
                    if school.get("type") == "education" and campus_home(school.get("homepage_url"))}
    schools = [institutions[key] for key in ids if key in institutions][:2]
    if not schools:
        return []
    name = normalized(author["display_name"])
    coauthors = {normalized(row["author"]["display_name"])
                 for work in works[:6] for row in work.get("authorships") or []
                 if (row.get("author") or {}).get("display_name")}

    def check_school(school, projects, author_pages):
        domain, root = campus_home(school["homepage_url"])
        subject = campus_topics(author, works, school["id"])
        seeds, mentors = {}, {}
        for page in projects:
            for href, label in page["links"]:
                key = normalized(label)
                url = campus_url(urljoin(page["url"], href.strip()), domain)
                if url and key in coauthors:
                    seeds[url] = 90 if key == name else 75
                    if key != name:
                        mentors[url] = label.strip()
        for page in author_pages:
            for href, label in page["links"]:
                url = campus_url(urljoin(page["url"], href.strip()), domain)
                if url and (set(words(label)) & {"school", "center", "centre", "lab", "faculty", "department"}
                            or normalized(label) == name):
                    seeds.setdefault(url, 82)
        evidence = {}
        topical = set(words(subject)) - set(words(school["display_name"])) - {
            "school", "college", "department", "university", "center", "science", "research", "and",
            "with", "from", "for", "via", "system", "the", "using",
        }

        def verify(page):
            intro = profile_intro(page, name, institutional=True)
            source = {"title": "University profile", "url": page["url"]}
            if intro and topical.intersection(words(" ".join(intro))):
                evidence["bio"] = bio_details(page, intro, source)
                return ("bio", "advisors") if evidence["bio"]["advisors"] else ("bio",)
            if mentor := mentors.get(page["url"]):
                if details := mentor_roster(page, name, mentor, school["display_name"]):
                    evidence["mentors"] = details
                    return ("mentors",)
            if details := lab_roster(page, name, school["display_name"]):
                evidence["lab"] = details
                return ("lab",)
            return ()

        discover_academic_pages(root, subject, [name], bucket, verify, profile_seeds=seeds)
        return [evidence[key] for key in ("bio", "lab", "mentors") if key in evidence]

    with ThreadPoolExecutor(max_workers=5) as pool:
        pages = list(filter(None, pool.map(lambda url: public_page(url, bucket), project_urls(pool, author, works, bucket))))
        personal_links = list(dict.fromkeys(urljoin(page["url"], href.strip()) for page in pages
                                            for href, label in page["links"] if normalized(label) == name))[:3]
        author_pages = list(filter(None, pool.map(lambda url: public_page(url, bucket), personal_links)))
        return [details for batch in pool.map(lambda school: check_school(school, pages, author_pages), schools)
                for details in batch]


def lab_roster(page, name, school):
    blocks = page["blocks"]
    heading = next((text for tag, text in blocks if tag == "title"), "")
    if not re.search(r"\blab(?:oratory)?\b", heading, re.I):
        return None
    for index, (tag, text) in enumerate(blocks):
        if tag != "portrait-name" or normalized(text) != name or index + 1 == len(blocks):
            continue
        role_tag, role = blocks[index + 1]
        if role_tag != "portrait-role" or not ROLE_LINE.search(role):
            continue
        facts = [f"{role} · {school}"]
        if index + 2 < len(blocks) and blocks[index + 2][0] == "portrait-research":
            facts.append("Research interests: " + blocks[index + 2][1])
        source = {"title": heading, "url": page["url"]}
        return {"background": [{"text": fact, "source": source} for fact in facts],
                "advisors": [], "collaborators": []}
    return None


def mentor_roster(page, name, mentor, school):
    mentor_key = normalized(mentor)
    blocks = page["blocks"]
    own_page = any(normalized(text) == mentor_key for tag, text in blocks[:12] if tag in HEADINGS | {"title"})
    if not own_page:
        return None
    for tag, text in blocks:
        entries = [entry.strip() for entry in text.split("|") if entry.strip()]
        if tag not in {"p", "td"} or not entries or normalized(entries[0]) not in {"phd students", "ph d students"}:
            continue
        for entry in entries[1:]:
            student, _, note = entry.partition(" (")
            if normalized(student) != name:
                continue
            source = {"title": f"{mentor} · PhD students", "url": page["url"]}
            advisors = [{"name": mentor, "relationship": "PhD advisor", "source": source}]
            if extra := re.fullmatch(rf"(?:w/|with)\s+({PERSON_NAME})\)", note):
                advisors.append({"name": extra[1], "relationship": "PhD co-advisor", "source": source})
            return {"background": [{"text": f"Listed as a PhD student in {mentor}'s research group at {school}.",
                                    "source": source}], "advisors": advisors, "collaborators": []}
    return None


def named_relationships(text, links, cue):
    # Keep the relation explicit and take names only from author-linked labels.
    labels = {label.strip() for _, label in links
              if re.fullmatch(r"[\w .’'\-]{3,85}", label.strip()) and 2 <= len(label.split()) <= 6}
    names = "|".join(re.escape(label) for label in sorted(labels, key=lambda label: (-len(label), label)))
    if not names:
        return []
    named = rf"(?:Prof\.?\s+|Dr\.?\s+)?({names})(?=\W|$)"
    first = re.compile(cue + named, re.I)
    following = re.compile(r"(?:,\s*(?:and\s+)?|\s+and\s+)" + named, re.I)
    matches = []
    for match in first.finditer(text):
        matches.append(match[1])
        end = match.end()
        while extra := following.match(text, end):
            matches.append(extra[1])
            end = extra.end()
    return list(dict.fromkeys(matches))


def bio_details(page, intro, source=None):
    institutional = source is not None
    source = source or {"title": "Author homepage", "url": page["url"]}
    current = next((text for text in intro if CURRENT.search(text) and ROLE_LINE.search(text)), "")
    advisors = [{"name": name, "relationship": "Advisor", "source": source}
                for name in named_relationships(current, page["links"], ADVISOR)]
    collaborators = named_relationships(current, page["links"], COLLABORATOR)
    background = []
    for paragraph in intro:
        sentences = BIO_SENTENCE.split(paragraph)
        for text in sentences:
            if institutional and re.search(r"\b(?:ph\.?\s*d\.?|doctoral)\b", text, re.I):
                cue = re.search(ADVISOR, text, re.I)
                if cue:
                    tail = re.sub(r"^(?:Professor|Prof\.|Dr\.)\s+", "", text[cue.end():])
                    match = re.match(rf"({PERSON_NAME})(?=\s*[(,;]|[.!?]?\s*$)", tail)
                    if match:
                        role = ("Former PhD advisor" if re.search(r"\b(?:obtained|received|earned|completed|graduated)\b",
                                                                   text[:cue.start()], re.I) else "PhD advisor")
                        advisors.append({"name": match[1].rstrip("."), "relationship": role, "source": source})
            text = re.split(r",\s*(?:(?:co[- ]?)?(?:advised|supervised) by|where I collaborated)\b",
                            text, maxsplit=1, flags=re.I)[0].strip()
            if not text or len(text) > 340 or (background and CURRENT.search(text) and ROLE_LINE.search(text)
                                               and ROLE_LINE.search(background[0])):
                continue
            if not text.endswith(".") and " · " not in text:
                text += "."
            if text not in background:
                background.append(text)
    if institutional:
        facts = re.compile(r"\b(?:professor|faculty|doctoral|ph\.?\s*d\.?|research focuses|research interests|"
                           r"degree|beng|msc|master['’]s)\b", re.I)
        background.sort(key=lambda text: not bool(facts.search(text)))
    return {
        "background": [{"text": text, "source": source} for text in background[:5]],
        "advisors": advisors,
        "collaborators": [{"name": name, "relationship": "Research collaborator", "source": source} for name in collaborators],
    }
