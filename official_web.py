"""Find public evidence by following links on registered research sites."""

from concurrent.futures import ThreadPoolExecutor
from datetime import date
from functools import lru_cache
from html.parser import HTMLParser
import re
import unicodedata
from urllib.error import URLError
from urllib.parse import urljoin, urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from discovery import evidence_terms
from research_qa import terms

CEMENT_SEEDS = (
    "https://lc3.ch/",
    "https://www.epfl.ch/labs/lmc/",
    "https://www.epfl.ch/labs/lmc/research/",
    "https://www.epfl.ch/labs/lmc/category/actu/",
)
ROBOTICS_SEEDS = (
    "https://touchdexterity.github.io/",
    "https://maxyang27896.github.io/anyrotate/",
    "https://haozhi.io/rotateit/",
    "https://today.ucsd.edu/story/robotic-hand-rotates-objects-using-touch-not-vision",
    "https://bcommons.berkeley.edu/node/128",
    "https://www.bristol.ac.uk/research/groups/tactile-robotics/",
    "https://mcube.mit.edu/research/tactile_dexterity.html",
)
SCOPES = {
    "lc3.ch": ("/", "Project site"),
    "www.lc3.ch": ("/", "Project site"),
    "www.epfl.ch": ("/labs/lmc/", "Lab site"),
    "people.epfl.ch": ("/", "University page"),
    "web.iitd.ac.in": ("/~", "University page"),
    "touchdexterity.github.io": ("/", "Project site"),
    "maxyang27896.github.io": ("/anyrotate/", "Project site"),
    "haozhi.io": ("/rotateit/", "Project site"),
    "today.ucsd.edu": ("/story/robotic-hand-rotates-objects-using-touch-not-vision", "University page"),
    "bcommons.berkeley.edu": ("/node/128", "University page"),
    "www.bristol.ac.uk": ("/research/groups/tactile-robotics/", "Lab site"),
    "mcube.mit.edu": ("/research/tactile_dexterity.html", "Lab site"),
}
BLOCKS = {"title", "h1", "h2", "h3", "h4", "h5", "h6", "p", "li", "td", "pre"}
SKIP = {"script", "style", "noscript", "template"}
ROLE_WORDS = re.compile(r"\b(?:project director|head of|team leader)\b", re.I)
PRACTICE = {"trial", "test", "testing", "equipment", "installation", "training",
            "plant", "scale", "industrial", "construction", "production", "standard",
            "infrastructure", "deployment"}
OPERATIONS = {"testing", "equipment", "installation", "plant", "production", "infrastructure"}


def canonical_url(url, scopes=SCOPES):
    """Limit requests and redirects to the registered, HTTPS public site paths."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return None
    scope = scopes.get(parts.netloc)
    if parts.scheme != "https" or not scope or not parts.path.startswith(scope[0]):
        return None
    if "%" in parts.path or any(segment in (".", "..") for segment in parts.path.split("/")):
        return None
    if re.search(r"\.(?:pdf|zip|jpg|png|svg|mp4)$|/wp-(?:admin|json|content)/", parts.path, re.I):
        return None
    return urlunsplit(("https", parts.netloc, parts.path, "", ""))


class ScopedRedirect(HTTPRedirectHandler):
    def __init__(self, scopes=SCOPES):
        self.scopes = scopes

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target = canonical_url(newurl, self.scopes)
        return super().redirect_request(req, fp, code, msg, headers, target) if target else None


class PublicPage(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.blocks, self.links, self.links_by_block = [], [], []
        self.block, self.text = None, []
        self.block_links = []
        self.block_end = None
        self.skipped, self.navigation = None, 0
        self.href, self.anchor, self.published = None, [], None
        self.author_tag, self.author_depth, self.author_text = None, 0, []
        self.first_author = None

    def flush_block(self):
        if self.block:
            text = " | ".join(" ".join(part.split()) for part in "".join(self.text).split("\n"))
            if text.strip(" |"):
                self.blocks.append((self.block, text.strip(" |")))
                self.links_by_block.append(self.block_links)
        self.block, self.text = None, []
        self.block_links = []
        self.block_end = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in SKIP and not self.skipped:
            self.skipped = tag
        if self.skipped:
            return
        if self.author_tag == tag:
            self.author_depth += 1
        if not self.author_tag and not self.first_author and "author-block" in (attrs.get("class") or "").split():
            self.author_tag, self.author_depth = tag, 1
        if tag in ("nav", "footer", "aside"):
            self.navigation += 1
        if tag == "a":
            self.href, self.anchor = attrs.get("href"), []
        if tag == "meta" and attrs.get("property") == "article:published_time":
            self.published = attrs.get("content")
        if tag == "time" and "published" in (attrs.get("class") or "").split():
            self.published = attrs.get("datetime") or self.published
        if self.navigation:
            return
        if tag in BLOCKS:
            self.flush_block()
            self.block = self.block_end = tag
        if tag == "span" and not self.block:
            for label in ("portrait-name", "portrait-role", "portrait-research"):
                if label in (attrs.get("class") or "").split():
                    self.block, self.block_end = label, tag
                    break
        if tag == "br" and self.block:
            self.text.append("\n")

    def handle_endtag(self, tag):
        if self.skipped:
            if tag == self.skipped:
                self.skipped = None
            return
        if self.author_tag == tag:
            self.author_depth -= 1
            if self.author_depth == 0:
                name = " ".join("".join(self.author_text).split())
                self.first_author = re.sub(r"[\s\d,*†‡]+$", "", name)
                self.author_tag, self.author_text = None, []
        if tag in ("nav", "footer", "aside"):
            self.navigation = max(0, self.navigation - 1)
        if tag == "a" and self.href:
            link = (self.href, " ".join("".join(self.anchor).split()))
            self.links.append(link)
            if not self.navigation:
                if self.block:
                    self.block_links.append(link)
                elif self.links_by_block:
                    self.links_by_block[-1].append(link)
            self.href, self.anchor = None, []
        if tag == self.block_end:
            self.flush_block()

    def handle_data(self, data):
        if self.skipped:
            return
        if self.block and not self.navigation:
            self.text.append(data)
        if self.href:
            self.anchor.append(data)
        if self.author_tag:
            self.author_text.append(data)


def fetch_page(url, scopes=SCOPES):
    target = canonical_url(url, scopes)
    if not target:
        return None
    try:
        request = Request(target, headers={"User-Agent": "Research-Signals/1.0", "Accept": "text/html"})
        with build_opener(ScopedRedirect(scopes)).open(request, timeout=7) as response:
            if response.headers.get_content_type() != "text/html":
                return None
            parser = PublicPage()
            parser.feed(response.read(900_000).decode(response.headers.get_content_charset() or "utf-8", errors="replace"))
            parser.close()
            parser.flush_block()
            final = canonical_url(response.geturl(), scopes)
    except (URLError, TimeoutError, OSError, ValueError, LookupError):
        return None
    if not final:
        return None
    heading = next((s for tag, s in parser.blocks if tag == "h1"), None)
    title = heading or next((s for tag, s in parser.blocks if tag == "title"), final)
    try:
        published = date.fromisoformat((parser.published or "")[:10]).isoformat()
    except ValueError:
        published = None
    return {
        "url": final, "title": title, "type": scopes[urlsplit(final).netloc][1],
        "date": published,
        "blocks": parser.blocks, "links": parser.links, "first_author": parser.first_author,
    }


def linked_pages(pages, topic):
    scores = {}
    for page in pages:
        for href, anchor in page["links"]:
            url = canonical_url(urljoin(page["url"], href))
            if not url:
                continue
            host, path = urlsplit(url).netloc, urlsplit(url).path
            cues = re.sub(r"[^\w]+", " ", path + " " + anchor).casefold()
            score = 2 * len(evidence_terms(cues) & topic)
            if re.search(r"\b(?:project team|technical resource centre|technical center)\b", cues):
                score += 9
            elif re.search(r"\b(?:applications|deploy|industry relations|industrial|skyscraper|pilot)\b", cues):
                score += 6
            elif re.search(r"\b(?:research|projects|team)\b", cues):
                score += 2
            if SCOPES[host][1] == "University page":
                score += 8
            if score >= 5:
                scores[url] = max(scores.get(url, 0), score)
    return scores


def site_scope(topic):
    tokens = terms(topic)
    if "lc3" in tokens or ("cement" in tokens and tokens & {"carbon", "clay"}):
        return "cement"
    if tokens & {"tactile", "touch", "visuotactile", "dexterous", "dexterity"} and tokens & {"hand", "hands"}:
        return "robotics"
    return None


@lru_cache(maxsize=24)
def search_sites(topic, _cache_bucket):
    scope = site_scope(topic)
    if not scope:
        return [], False
    tokens = evidence_terms(topic)
    if scope == "cement":
        tokens.add("lc3")
    pages, attempted = {}, set()
    with ThreadPoolExecutor(max_workers=5) as pool:
        urls = list(ROBOTICS_SEEDS if scope == "robotics" else CEMENT_SEEDS)
        for limits in (
            {"Project site": 7, "Lab site": 6},
            {"Project site": 2, "Lab site": 2, "University page": 3},
            {"University page": 3},
            {"University page": 2},
            {},
        ):
            attempted.update(urls)
            pages.update((page["url"], page) for page in pool.map(fetch_page, urls) if page)
            attempted.update(pages)
            candidates = linked_pages(pages.values(), tokens)
            ranked = sorted((url for url in candidates if url not in attempted), key=lambda url: -candidates[url])
            urls = [
                url for kind, limit in limits.items()
                for url in [link for link in ranked if SCOPES[urlsplit(link).netloc][1] == kind][:limit]
            ]
    return list(pages.values()), True


def name_tokens(value):
    value = unicodedata.normalize("NFKD", value.casefold())
    return re.findall(r"[\w]+", "".join(ch for ch in value if not unicodedata.combining(ch)))


def same_name(first, second):
    a, b = name_tokens(first), name_tokens(second)
    return len(a) >= 2 and len(b) >= 2 and a[0] == b[0] and a[-1] == b[-1] and (
        set(a).issubset(b) or set(b).issubset(a)
    )


def name_in(text, name):
    words = " ".join(name_tokens(text))
    tokens = name_tokens(name)
    return len(tokens) >= 2 and bool(re.search(
        r"\b" + re.escape(tokens[0]) + r"(?: \w{1,22}){0,2} " + re.escape(tokens[-1]) + r"\b", words
    ))


def project_team(pages):
    members = []
    for page in pages:
        if page["type"] != "Project site" or "project team" not in page["title"].casefold():
            continue
        for tag, block in page["blocks"]:
            fields = [field.strip() for field in block.split("|") if field.strip()]
            if tag != "p" or len(fields) < 2 or not re.match(r"^(?:Prof|Dr)\.\s", fields[0]):
                continue
            name = re.sub(r"^(?:Prof|Dr)\.\s+", "", fields[0])
            role = fields[1]
            if 2 <= len(name_tokens(name)) <= 6 and 4 <= len(role) <= 140:
                members.append({
                    "name": name, "role": role, "lead": bool(ROLE_WORDS.search(role)),
                    "source": cited(page, f"{name} · {role}", "Listed project role"),
                })
    return members


def cited(page, excerpt, label):
    return {**{key: page[key] for key in ("title", "url", "type", "date")},
            "excerpt": excerpt, "label": label}


def find_web_evidence(member, pages, topic, focus):
    """Separate an individual attribution from their group's public project context."""
    if not member:
        return []
    topic_terms = evidence_terms(topic) | {"lc3"}
    focus_terms = evidence_terms(focus) | PRACTICE
    role = member["role"].casefold()
    anchors = []
    if "asia" in role:
        anchors += ["trc asia", "resource centre asia", "iit delhi"]
    if "latam" in role or "latin america" in role:
        anchors += ["resource centre latin america", "cidem"]
    if "epfl" in role:
        anchors += ["epfl", "construction materials laboratory"]

    ranked = []
    for page in pages:
        if page["url"] == member["source"]["url"]:
            continue
        university = page["type"] == "University page"
        profile = university and any(
            same_name(text, member["name"]) for tag, text in page["blocks"] if tag in ("h1", "h2", "h3")
        )
        title = page["title"].casefold()
        if title.startswith("category:"):
            continue
        role_context = any(anchor in title for anchor in anchors)
        if university and not profile:
            continue
        blocks = (part.strip() for tag, text in page["blocks"] if tag in ("p", "li") for part in text.split(" | "))
        for block in blocks:
            if "@" in block or not 30 <= len(block) <= 650:
                continue
            named = name_in(block, member["name"])
            contextual = role_context or any(anchor in block.casefold() for anchor in anchors)
            if not (profile or named or contextual):
                continue
            content = evidence_terms(block)
            if not (content & topic_terms) or not (content & focus_terms):
                continue
            quality = 2 * len(content & focus_terms) + len(content & topic_terms) + 3 * len(content & OPERATIONS)
            quality += 5 * profile + 4 * named + 4 * role_context + 2 * bool(page["date"])
            ranked.append((quality, cited(page, block, "University profile" if profile else
                                         "Named on page" if named else "Project context")))
    ranked.sort(key=lambda item: -item[0])
    sources = [member["source"]]
    used_types = set()
    for _, source in ranked:
        if source["type"] not in used_types:
            sources.append(source)
            used_types.add(source["type"])
    return sources
