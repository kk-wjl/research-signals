"""Publication and project evidence for the dexterous robotics comparison."""

import re

from official_web import cited, name_in, name_tokens

def project_citation(page):
    for tag, text in page["blocks"]:
        if tag != "pre":
            continue
        entry = text.replace(" | ", " ")
        authors = re.search(r"\bauthor\s*=\s*\{([^{}]+)\}", entry, re.I)
        if authors:
            first = re.split(r"\s+and\s+", authors.group(1).strip())[0]
            if "," in first:
                surname, given = first.split(",", 1)
                first = f"{given.strip()} {surname.strip()}"
            year = re.search(r"\byear\s*=\s*\{?(\d{4})\b", entry, re.I)
            if 2 <= len(name_tokens(first)) <= 6:
                return first, int(year.group(1)) if year else None
    first = page.get("first_author") or ""
    return (first, None) if 2 <= len(name_tokens(first)) <= 6 else (None, None)


def project_method(page):
    paragraphs = [text.replace(" | ", " ") for tag, text in page["blocks"] if tag in ("p", "li")]
    sentences = [
        sentence for paragraph in paragraphs for sentence in re.split(r"(?<=[.!?])\s+(?=[A-Z])", paragraph)
        if 4 <= len(sentence.split()) <= 45 and "@" not in sentence
    ]
    for phrase, label, question, rank in (
        ("binary force sensors", "Touch-only rotation",
         "How did you set the binary FSR contact thresholds on the real hand, and which objects exposed the biggest sim-to-real gap?", 0),
        ("contact pose and contact force", "Dense tactile feedback · changing gravity",
         "When the hand orientation changes, which signal would you keep if you had to choose between contact pose and contact force for sim-to-real transfer?", 1),
        ("discrete contact location", "Vision + touch · related comparison",
         "How would you separate the effect of discrete tactile contacts from the benefit of the external point cloud in a hardware ablation?", 2),
    ):
        matches = [sentence for sentence in sentences if phrase in sentence.casefold()]
        if matches:
            return min(matches, key=len), label, question, rank
    return None


def robotics_website_shortlist(pages, candidates, baseline, goal):
    """Use one first-listed author per relevant project, using public citations."""
    results = []
    vision_free = bool(re.search(r"without.{0,30}(?:vision|camera)|vision.free|touch.only|blind|无视觉|不靠视觉", goal, re.I))
    for page in pages:
        title = page["title"].casefold()
        if page["type"] != "Project site" or not any(word in title for word in ("rotation", "rotating")):
            continue
        name, year = project_citation(page)
        method = project_method(page)
        if not name or not method:
            continue
        excerpt, label, question, rank = method
        existing = next((person for person in candidates if name_tokens(person["name"]) == name_tokens(name)), None)
        paper = {"title": page["title"].replace(" | ", " "), "url": page["url"], "year": year}
        author = cited(page, name + " appears first on the project’s author list.", "Project authorship")
        evidence = cited(page, excerpt, label)
        evidence["title"] = paper["title"]
        sources = [author, evidence]
        for supporting in pages:
            if supporting["type"] != "University page":
                continue
            direct = next((text for tag, text in supporting["blocks"] if tag == "p"
                           and name_in(text, name) and any(word in text.casefold() for word in ("rotation", "rotating"))), None)
            if direct and "@" not in direct:
                sources.append(cited(supporting, direct, "University account"))
                break
        person = {
            "id": "official:" + "-".join(name_tokens(name)),
            "name": name, "profile_url": page["url"], "website_only": True, "recent": None,
            "fit": {"text": "Listed project author · " + label, "paper": paper},
        }
        if existing:
            person = dict(existing)
        person["web_sources"] = sources
        person["web_question"] = question
        person["web_question_paper"] = paper
        if not vision_free and rank == 2 and re.search(r"vision (?:and|\+) touch|visual and tactile", goal, re.I):
            rank = -1
        results.append((rank, person))
    results.sort(key=lambda row: row[0])
    shortlist, used = [], set()
    for _, person in results:
        if person["id"] not in used:
            shortlist.append(person)
            used.add(person["id"])
    if shortlist:
        shortlist.extend(dict(person) for person in baseline if person["id"] not in used)
    return shortlist[:3]
