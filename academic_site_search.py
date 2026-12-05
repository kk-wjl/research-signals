"""Discover publicly linked people pages from an institution's OpenAlex homepage."""

from functools import lru_cache
from http.client import HTTPSConnection
from ipaddress import ip_address
import re
import socket
from time import monotonic
from urllib.error import HTTPError, URLError
from urllib.parse import unquote, urljoin, urlsplit, urlunsplit
from urllib.request import HTTPSHandler, HTTPRedirectHandler, ProxyHandler, Request, build_opener
from urllib.robotparser import RobotFileParser
from xml.etree import ElementTree

from official_web import PublicPage


AGENT = "Research-Signals"
PAGE_LIMIT = 16
SITE_SECONDS = 14
SITEMAP_LIMIT = 4
LINK_TERMS = {"academic", "academics", "departments", "department", "directory",
              "faculty", "people", "members", "team", "school", "schools", "research",
              "lab", "labs", "graduate", "students", "programs", "degrees", "profiles"}
PEOPLE_TERMS = {"people", "members", "team", "students", "directory", "profiles"}
DOCTORAL_TERMS = {"phd", "doctoral", "doctorate", "candidates"}
UNHELPFUL = {"alumni", "former", "news", "events", "jobs", "admissions", "apply", "donate",
             "undergraduate", "faculty", "staff", "login", "giving", "gift", "library",
             "libraries", "blog", "career", "coaching", "searchworks", "event", "funding",
             "fellowship", "policies", "orientation", "centennial", "application",
             "applicants", "prospective", "story", "masters"}
GENERIC_QUERY_TERMS = {"study", "research", "find", "recent", "using", "student", "learning",
                       "with", "the", "and", "for", "data", "model", "evidence", "method"}
HOST = re.compile(r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)+")
DOCTORAL_LIST = re.compile(r"(?:current )?(?:ph ?d|doctoral) (?:students|candidates)(?: and candidates)?")


def campus_url(url, domain):
    if not isinstance(url, str):
        return None
    url = url.strip()
    if len(url) > 700 or re.search(r"[\x00-\x20\\]", url):
        return None
    try:
        parts = urlsplit(url)
        host = parts.hostname or ""
        path = unquote(parts.path)
        if (parts.scheme not in ("http", "https") or parts.netloc != host
                or (host != domain and not host.endswith("." + domain))
                or any(part in (".", "..") for part in path.split("/"))
                or re.search(r"\.(?:pdf|zip|gz|jpg|png|svg|mp4|docx?)$", path, re.I)):
            return None
        return urlunsplit(("https", host, parts.path or "/", "", ""))
    except ValueError:
        return None


def campus_home(homepage):
    try:
        host = urlsplit(homepage).hostname or ""
    except (TypeError, ValueError):
        return None
    if not HOST.fullmatch(host) or not host.rsplit(".", 1)[1].isalpha():
        return None
    domain = host.removeprefix("www.")
    if "." not in domain:
        return None
    home = campus_url(homepage, domain)
    return (domain, home) if home else None


def public_connection(address, timeout, source_address):
    """Pin the checked address while TLS still authenticates the original hostname."""
    host, port = address
    options = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    addresses = [ip_address(sockaddr[0]) for _, _, _, _, sockaddr in options]
    if not addresses or any(not ip.is_global or ip.is_multicast or ip.is_reserved for ip in addresses):
        raise OSError("Campus site did not resolve to public addresses.")
    for family, kind, protocol, _, sockaddr in options:
        connection = socket.socket(family, kind, protocol)
        try:
            connection.settimeout(timeout)
            if source_address:
                connection.bind(source_address)
            connection.connect(sockaddr)
            return connection
        except OSError:
            connection.close()
    raise OSError("Could not connect to the campus site.")


class CampusConnection(HTTPSConnection):
    def __init__(self, host, **kwargs):
        super().__init__(host, **kwargs)
        self._create_connection = public_connection


class CampusHTTPS(HTTPSHandler):
    def https_open(self, req):
        return self.do_open(CampusConnection, req, context=self._context)


class NoAutomaticRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def read_url(url, size):
    request = Request(url, headers={"User-Agent": AGENT, "Accept": "text/html, text/plain, application/xml"})
    with build_opener(ProxyHandler({}), CampusHTTPS(), NoAutomaticRedirect()).open(request, timeout=3) as response:
        return (response.headers.get_content_type(),
                response.read(size).decode(response.headers.get_content_charset() or "utf-8", errors="replace"))


@lru_cache(maxsize=192)
def campus_robots(domain, host, cache_bucket):
    url = f"https://{host}/robots.txt"
    parser = RobotFileParser(url)
    try:
        _, content = read_url(url, 200_000)
    except HTTPError as error:
        location = error.headers.get("Location")
        code = error.code
        error.close()
        if code in (301, 302, 307, 308) and location:
            target = campus_url(urljoin(url, location), domain)
            if target and urlsplit(target).path == "/robots.txt" and target != url:
                try:
                    _, content = read_url(target, 200_000)
                except (URLError, ValueError, OSError, LookupError):
                    return None
                parser.parse(content.splitlines())
                return parser
        if code in (404, 410):
            parser.allow_all = True
            return parser
        return None
    except (URLError, ValueError, OSError, LookupError):
        return None
    parser.parse(content.splitlines())
    return parser


@lru_cache(maxsize=384)
def campus_page(domain, url, cache_bucket):
    target = campus_url(url, domain)
    for _ in range(3):
        if not target:
            return None
        robots = campus_robots(domain, urlsplit(target).hostname, cache_bucket)
        if not robots or not robots.can_fetch(AGENT, target):
            return None
        try:
            content_type, content = read_url(target, 900_000)
        except HTTPError as error:
            location = error.headers.get("Location")
            redirected = error.code in (301, 302, 303, 307, 308) and location
            error.close()
            if not redirected:
                return None
            target = campus_url(urljoin(target, location), domain)
            continue
        except (URLError, ValueError, OSError, LookupError):
            return None
        if content_type != "text/html":
            return None
        parser = PublicPage()
        parser.feed(content)
        parser.close()
        parser.flush_block()
        return {"url": target, "blocks": parser.blocks, "links": parser.links,
                "links_by_block": parser.links_by_block}
    return None


def words(text):
    return re.findall(r"[^\W_]+", text.casefold())


@lru_cache(maxsize=96)
def sitemap_links(domain, location, cache_bucket, include_indexes=True):
    target = campus_url(location, domain)
    if not target:
        return ()
    robots = campus_robots(domain, urlsplit(target).hostname, cache_bucket)
    if not robots or not robots.can_fetch(AGENT, target):
        return ()
    try:
        _, content = read_url(target, 1_400_000)
        if "<!DOCTYPE" in content.upper():
            return ()
        root = ElementTree.fromstring(content)
    except (URLError, ValueError, OSError, LookupError, ElementTree.ParseError):
        return ()
    links = [node.text.strip() for node in root.findall("./*/{*}loc") if node.text]
    kind = root.tag.rsplit("}", 1)[-1]
    if kind == "sitemapindex" and include_indexes:
        return tuple(url for child in links[:2] for url in sitemap_links(domain, child, cache_bucket, False))
    return tuple(links) if kind == "urlset" else ()


def link_score(url, anchor, topic, names, profiles=False):
    parts = urlsplit(url)
    path_terms = set(words(unquote(parts.path)))
    label = " ".join(words(anchor))
    leaf = " ".join(words(unquote(parts.path.rstrip("/").rsplit("/", 1)[-1])))
    tokens = set(words(label + " " + leaf))
    subdomain = parts.netloc.split(".")[0]
    if label in names or leaf in names or (
        profiles and leaf and leaf.removesuffix(" htm").removesuffix(" html").replace(" ", "") in
        {name.replace(" ", "") for name in names}
    ):
        return 100 if profiles else 50
    exclusions = UNHELPFUL - {"faculty", "staff"} if profiles else UNHELPFUL
    if (path_terms | tokens | {subdomain}) & exclusions:
        return 0
    profile_score = 0
    if profiles:
        if len(anchor) > 90 or re.search(r"\b(?:positions?|visiting|alumni)\b", anchor, re.I):
            return 0
        profile_score = 35 * ("faculty" in tokens)
        profile_score += 24 * ("english" in tokens or "en" in tokens)
        profile_score += 23 * bool(tokens & {"institutes", "centers", "centres"})
        profile_score += 17 * bool(tokens & {"team", "lab", "labs", "members"})
        profile_score += 25 * (subdomain in topic and subdomain not in {"www", "english"})
        if "department" in path_terms or "院系" in anchor:
            profile_score += 25
        if {"computer", "computing", "cs"} & topic and re.search("计算机|计算研究", anchor):
            profile_score += 24
        if re.search("师资|教师|教学科研人员", anchor):
            profile_score += 12
    if any(DOCTORAL_LIST.fullmatch(text) for text in (label, leaf)):
        return 40
    match = len(tokens & topic)
    if not (tokens & (LINK_TERMS | DOCTORAL_TERMS) or match):
        return profile_score
    score = profile_score + 8 * match + 4 * bool(tokens & PEOPLE_TERMS)
    if tokens & DOCTORAL_TERMS and path_terms & PEOPLE_TERMS:
        score += 16
    if tokens & {"graduate", "doctoral"} and tokens & {"school", "programs", "degrees"}:
        score += 14
    if tokens & {"programs", "departments", "academics", "schools", "degrees"}:
        score += 9
    if match and path_terms & {"programs", "departments", "degrees", "units", "graduate"}:
        score += 13
    if leaf and set(leaf.split()) <= topic:
        score += 12
    return score


def discover_academic_pages(homepage, topic, names, cache_bucket, verify, *, profile_seeds=None):
    """Find named profiles and rosters within a bounded university site crawl."""
    site = campus_home(homepage)
    if not site:
        return {}, 0
    domain, home = site
    profiles = profile_seeds is not None
    topic = {term for term in words(topic) if len(term) >= (2 if profiles else 3)} - GENERIC_QUERY_TERMS
    names = {" ".join(words(name)) for name in names}
    pending, visited, sitemap_hosts = {home: 1}, set(), set()
    attempts = pages_checked = 0
    if profiles:
        for url, score in profile_seeds.items():
            if target := campus_url(url, domain):
                pending[target] = score
    matches = {}
    deadline = monotonic() + SITE_SECONDS
    while pending and attempts < PAGE_LIMIT and monotonic() < deadline:
        url = max(pending, key=pending.get)
        del pending[url]
        if url.rstrip("/") in visited:
            continue
        visited.add(url.rstrip("/"))
        attempts += 1
        if not (page := campus_page(domain, url, cache_bucket)):
            continue
        pages_checked += 1
        visited.add(page["url"].rstrip("/"))
        for name in verify(page):
            matches.setdefault(name, page["url"])
        if len(matches) >= (2 if profiles else 5):
            break
        page_parts = urlsplit(page["url"])
        host = page_parts.hostname
        if not profiles and host not in sitemap_hosts and len(sitemap_hosts) < SITEMAP_LIMIT:
            sitemap_hosts.add(host)
            robots = campus_robots(domain, host, cache_bucket)
            for location in (robots.site_maps() or [])[:1] if robots else ():
                for href in sitemap_links(domain, location, cache_bucket):
                    target = campus_url(href, domain)
                    if target and target.rstrip("/") not in visited:
                        score = link_score(target, "", topic, names, profiles)
                        if score > pending.get(target, 0):
                            pending[target] = score
        for href, label in page["links"]:
            target = campus_url(urljoin(page["url"], href.strip()), domain)
            if target and target.rstrip("/") not in visited:
                score = link_score(target, label, topic, names, profiles)
                if profiles and profile_seeds.get(url, 0) >= 75 and set(words(label)) & {"lab", "laboratory"}:
                    score = max(score, 80)
                if profiles and "lab" in host and set(words(label)) & {"team", "members", "people"}:
                    score = max(score, 72)
                # Program pages often link straight to the department's homepage.
                if (topic.intersection(words(page_parts.path))
                        and urlsplit(target).hostname != host
                        and ("website" in words(label) or label.startswith(("http:", "https:")))):
                    score = max(score, 32)
                if score > pending.get(target, 0):
                    pending[target] = score
    return matches, pages_checked
