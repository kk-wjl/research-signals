"""Create a small, fixed OpenAlex corpus for author search."""
import argparse
import json
import os
from pathlib import Path
from datetime import datetime, timezone
from urllib.parse import urlencode
from urllib.request import Request, urlopen

TERMS = (
    "robotic dexterous hand in-hand manipulation",
    "tactile sensing robot manipulation",
    "robot fingertip tactile sensor slip detection",
    "visuotactile dexterous manipulation robotic hand",
)

def abstract_text(inverted):
    positions = {position: word for word, indices in (inverted or {}).items() for position in indices}
    return " ".join(positions[position] for position in sorted(positions))


def unique_works(works, start, end):
    first, last = start.isoformat() if start else "", end.isoformat()
    identifiers = set()
    for work in works:
        published = work.get("publication_date") or ""
        if ((published and not first <= published <= last) or (first and not published)
                or not (work.get("title") and work.get("id") and work.get("authorships"))):
            continue
        doi = (work.get("doi") or "").casefold()
        if work["id"] in identifiers or (doi and doi in identifiers):
            continue
        identifiers.update((work["id"], doi))
        yield work


def with_abstract(work):
    return {**work, "abstract": work.get("abstract") or abstract_text(work.get("abstract_inverted_index"))}


def document_text(work):
    return f"{work['title']}. {work['abstract']}"

def fetch():
    papers = {}
    sources = {}
    key = os.environ.get("OPENALEX_API_KEY")
    for term in TERMS:
        params = {
            "search": term, "per_page": 50,
            "filter": "from_publication_date:2018-01-01,to_publication_date:2026-11-27,type:article|preprint",
            "select": "id,doi,title,publication_year,abstract_inverted_index,authorships",
        }
        req = Request("https://api.openalex.org/works?" + urlencode(params))
        if key:
            req.add_header("Authorization", f"Bearer {key}")
        with urlopen(req, timeout=35) as response:
            results = json.load(response)["results"]
        sources[term] = len(results)
        for item in results:
            if not item["title"]:
                continue
            authors = [
                {"id": a["author"]["id"], "name": a["author"]["display_name"]}
                for a in item["authorships"] if a["author"].get("id") and a["author"].get("display_name")
            ]
            if authors:
                papers[item["id"]] = {
                    "id": item["id"], "doi": item["doi"], "title": item["title"],
                    "year": item["publication_year"], "abstract": abstract_text(item["abstract_inverted_index"]),
                    "authors": authors,
                }
    return {"fetched_at_utc": datetime.now(timezone.utc).isoformat(), "searches": sources, "papers": list(papers.values())}

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("data/openalex.json"))
    args = parser.parse_args()
    corpus = fetch()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(corpus, ensure_ascii=False, indent=2) + "\n")
    print(f"Saved {len(corpus['papers'])} papers to {args.output}")
