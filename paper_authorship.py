"""Identify first authors and verify shared first authorship from the article."""

from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from functools import lru_cache
from html.parser import HTMLParser
from http.client import HTTPException
import re
from threading import Lock
from time import sleep
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import Request, build_opener
from xml.etree import ElementTree

from official_web import ScopedRedirect, name_tokens


LEAD_ROLES = {"first", "co_first"}
ARTICLE_SOURCES = {
    "arxiv.org": ("/html/", "arXiv"),
    "pmc.ncbi.nlm.nih.gov": ("/api/oai/v1/mh/", "PubMed Central"),
}
ARXIV_ID = r"\d{4}\.\d{4,5}(?:v[1-9]\d*)?"
EQUAL = re.compile(r"\b(?:contributed equally|equally contributed|made equal contributions?|equal contribution|"
                   r"co[- ]first authors?)\b", re.I)
SOURCE_LIMIT = 10
PMC_SOURCE_LIMIT = 3
PMC_REQUEST_LOCK = Lock()


def key(name):
    return " ".join(name_tokens(name or ""))


def author_role(authorship, proof=None):
    if proof:
        return {"author_role": "co_first", "author_role_source": proof}
    position = authorship.get("author_position")
    return {"author_role": {"first": "first", "middle": "coauthor", "last": "coauthor"}.get(position, "author")}


def article_source(work):
    pmcid = ((work.get("ids") or {}).get("pmcid") or "").rstrip("/").rsplit("/", 1)[-1].upper()
    if re.fullmatch(r"PMC\d{1,12}", pmcid):
        query = urlencode({"verb": "GetRecord", "identifier": f"oai:pubmedcentral.nih.gov:{pmcid[3:]}",
                           "metadataPrefix": "pmc_fm"})
        url = f"https://pmc.ncbi.nlm.nih.gov/api/oai/v1/mh/?{query}"
        return url, f"https://pmc.ncbi.nlm.nih.gov/articles/{pmcid}/"
    landing = (work.get("primary_location") or {}).get("landing_page_url") or ""
    match = re.fullmatch(r"https://arxiv\.org/(?:abs|html)/(" + ARXIV_ID + ")", landing, re.I)
    if not match:
        match = re.fullmatch(r"https://doi\.org/10\.48550/arxiv\.(" + ARXIV_ID + ")", work.get("doi") or "", re.I)
    if match:
        url = "https://arxiv.org/html/" + match[1]
        return url, url
    return None


def shared_first_group(byline, groups):
    if not byline or not byline[0]:
        return set()
    counts = Counter(byline)
    first = byline[0]
    verified = set()
    for group in groups:
        members = {name for name in group if name and counts[name] == 1}
        if first in members and len(members) > 1:
            verified.update(members)
    return verified


def jats_cofirst(document):
    root = ElementTree.fromstring(document)
    article = root if root.tag.rsplit("}", 1)[-1] == "article" else root.find(".//{*}article")
    metadata = article.find("./{*}front/{*}article-meta") if article is not None else None
    if metadata is None:
        return set()
    notes = {note.get("id") for note in metadata.findall("./{*}author-notes/{*}fn")
             if note.get("id") and (note.get("fn-type") == "equal" or EQUAL.search(" ".join(note.itertext())))}
    byline = []
    groups = defaultdict(set)
    for item in metadata.findall("./{*}contrib-group/{*}contrib"):
        if item.get("contrib-type") not in (None, "author"):
            continue
        name = key(" ".join((item.findtext("./{*}name/{*}given-names", ""), item.findtext("./{*}name/{*}surname", ""))))
        byline.append(name)
        if item.get("equal-contrib") == "yes":
            groups["equal-contrib"].add(name)
        for reference in item.findall("./{*}xref"):
            for note_id in set(reference.get("rid", "").split()) & notes:
                groups[note_id].add(name)
    return shared_first_group(byline, groups.values())


class ArxivAuthors(HTMLParser):
    """Read only the names and notes attached to arXiv HTML author entries."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.authors = []
        self.stack = []
        self.finished = False

    def handle_starttag(self, tag, attrs):
        classes = set((dict(attrs).get("class") or "").split())
        if "ltx_abstract" in classes:
            self.finished = True
        if self.finished:
            return
        if {"ltx_creator", "ltx_role_author"} <= classes:
            self.fields = {"name": [], "note": []}
            self.stack = [(tag, None)]
        elif self.stack and tag not in {"br", "hr", "img", "input", "link", "meta", "wbr"}:
            field = self.stack[-1][1]
            if "ltx_personname" in classes:
                field = "name"
            elif classes & {"ltx_role_note", "ltx_note_content"}:
                field = "note"
            elif "ltx_note_mark" in classes:
                field = None
            self.stack.append((tag, field))

    def handle_endtag(self, tag):
        for index in range(len(self.stack) - 1, -1, -1):
            if self.stack[index][0] == tag:
                del self.stack[index:]
                if not self.stack:
                    self.authors.append((key(" ".join(self.fields["name"])), " ".join(self.fields["note"])))
                break

    def handle_data(self, text):
        if self.stack and self.stack[-1][1]:
            self.fields[self.stack[-1][1]].append(text)


def arxiv_cofirst(document):
    parser = ArxivAuthors()
    parser.feed(document)
    parser.close()
    byline = [name for name, _ in parser.authors]
    groups = defaultdict(set)
    for name, note in parser.authors:
        note = " ".join(note.split())
        if not EQUAL.search(note):
            continue
        groups[key(note)].add(name)
        # A note can identify its authors directly rather than repeating a marker.
        if byline and re.fullmatch(r"(?:Note:\s*)?co[- ]first author\.?", note, re.I):
            groups[key(note)].add(byline[0])
        elif match := re.search(r"\bfirst (two|three|four|five|[2-9]) authors?\s+contributed equally\b", note, re.I):
            number = {"two": 2, "three": 3, "four": 4, "five": 5}.get(match[1].lower(), match[1])
            if int(number) <= len(byline):
                groups[key(note)].update(byline[:int(number)])
        else:
            words = f" {key(note)} "
            named = {author for author in byline if author and f" {author} " in words}
            if len(named) >= 2:
                groups[key(note)].update(named)
    return shared_first_group(byline, groups.values())


@lru_cache(maxsize=256)
def confirmed_names(url, _bucket):
    request = Request(url, headers={"User-Agent": "Research-Signals/1.0"})
    html = url.startswith("https://arxiv.org/")
    try:
        with nullcontext() if html else PMC_REQUEST_LOCK:
            try:
                with build_opener(ScopedRedirect(ARTICLE_SOURCES)).open(request, timeout=4) as response:
                    if response.headers.get_content_type() not in {"text/html", "application/xml", "text/xml"}:
                        return set()
                    document = response.read(1_500_000)
            finally:
                # PMC requires sequential requests with at most three starts per second.
                if not html:
                    sleep(0.35)
        if html:
            return arxiv_cofirst(document.decode("utf-8", errors="replace"))
        return jats_cofirst(document)
    except (URLError, OSError, HTTPException, ValueError, ElementTree.ParseError):
        return set()


def confirmed_cofirst(works, bucket):
    """Return article citations indexed by work and author IDs."""
    lookups = []
    pmc = 0
    for work in works:
        if not (source := article_source(work)):
            continue
        if source[0].startswith("https://pmc.ncbi.nlm.nih.gov/"):
            if pmc >= PMC_SOURCE_LIMIT:
                continue
            pmc += 1
        lookups.append((work, source))
        if len(lookups) >= SOURCE_LIMIT:
            break

    def verify(entry):
        work, (url, citation) = entry
        names = confirmed_names(url, bucket)
        rows = work.get("authorships") or []
        byline = [key(row.get("raw_author_name") or (row.get("author") or {}).get("display_name")) for row in rows]
        if not names or not byline or byline[0] not in names:
            return work["id"], {}
        counts = Counter(byline)
        proofs = {author_id: citation for row, name in zip(rows, byline)
                  if (author_id := (row.get("author") or {}).get("id")) and name in names and counts[name] == 1}
        return work["id"], proofs

    if not lookups:
        return {}
    with ThreadPoolExecutor(max_workers=5) as pool:
        return {work: authors for work, authors in pool.map(verify, lookups) if authors}
