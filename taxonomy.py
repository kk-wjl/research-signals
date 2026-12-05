"""Refresh and validate the OpenAlex labels used by the cross-discipline picker."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from functools import lru_cache
import json
from pathlib import Path
from tempfile import NamedTemporaryFile


CATALOG = Path(__file__).resolve().parent / "web" / "taxonomy.json"
LEVELS = ("domain", "field", "subfield", "topic")
ENDPOINTS = ("domains", "fields", "subfields", "topics")


@lru_cache(maxsize=1)
def read_catalog(revision):
    snapshot = json.loads(CATALOG.read_text(encoding="utf-8"))
    labels = {f"{level}:{row['id']}": row["name"] for level, endpoint in zip(LEVELS, ENDPOINTS)
              for row in snapshot[endpoint]}
    return snapshot, labels


def catalog():
    return read_catalog(CATALOG.stat().st_mtime_ns)[0]


def scope_labels():
    return read_catalog(CATALOG.stat().st_mtime_ns)[1]


def id_part(url):
    return url.rstrip("/").rsplit("/", 1)[-1]


def regions():
    return {f"{kind}:{row['id']}": row["name"]
            for kind, key in (("region", "regions"), ("country", "countries")) for row in catalog()[key]}


def country_codes(place):
    kind, identifier = place.split(":", 1)
    if kind == "country":
        return (identifier,)
    return tuple(row["id"] for row in catalog()["countries"] if row["region"] == identifier)


def read_places(openalex_json):
    continents = openalex_json("continents", {"per_page": 100, "select": "id,display_name"})["results"]
    regions = [{"id": id_part(row["id"]), "name": row["display_name"]} for row in continents]

    def country_page(page):
        return openalex_json("countries", {"per_page": 100, "page": page, "sort": "id:asc",
                                          "select": "id,display_name,continent"})

    first = country_page(1)
    count = first["meta"]["count"]
    raw = first["results"]
    for page in range(2, (count + 99) // 100 + 1):
        raw.extend(country_page(page)["results"])
    if len({row["id"] for row in raw}) != count:
        raise ValueError("Incomplete country catalog in OpenAlex.")
    countries = [{"id": id_part(row["id"]), "name": row["display_name"],
                  "region": id_part(row["continent"]["id"])} for row in raw if row.get("continent")]
    print(f"regions: {len(regions)} · countries: {len(countries)}", flush=True)
    return sorted(regions, key=lambda row: row["name"]), sorted(countries, key=lambda row: row["name"])


def refresh(openalex_json):
    snapshot = {"updated_at": datetime.now(timezone.utc).date().isoformat()}
    for index, (level, endpoint) in enumerate(zip(LEVELS, ENDPOINTS)):
        parents = LEVELS[:index]

        def page(number):
            return openalex_json(endpoint, {"per_page": 100, "page": number,
                                            "sort": "id:asc", "select": ",".join(("id", "display_name", *parents))})

        first = page(1)
        count = first["meta"]["count"]
        rows = first["results"]
        with ThreadPoolExecutor(max_workers=4) as pool:
            for batch in pool.map(page, range(2, (count + 99) // 100 + 1)):
                rows.extend(batch["results"])
        if len(rows) != count or len({row["id"] for row in rows}) != count:
            raise ValueError(f"Incomplete or duplicate {endpoint} in OpenAlex taxonomy.")
        snapshot[endpoint] = sorted(({
            "id": id_part(row["id"]), "name": row["display_name"],
            **{parent: id_part(row[parent]["id"]) for parent in parents},
        } for row in rows), key=lambda row: (row["name"].casefold(), row["id"]))
        print(f"{endpoint}: {count}", flush=True)

    types = openalex_json("work-types", {"per_page": 100})["results"]
    snapshot["work_types"] = sorted(id_part(row["id"]) for row in types)
    snapshot["regions"], snapshot["countries"] = read_places(openalex_json)
    with NamedTemporaryFile(dir=CATALOG.parent, mode="w", encoding="utf-8", delete=False) as output:
        path = Path(output.name)
        try:
            json.dump(snapshot, output, ensure_ascii=False, separators=(",", ":"))
            output.write("\n")
            output.close()
            path.chmod(0o644)
            path.replace(CATALOG)
        finally:
            path.unlink(missing_ok=True)


if __name__ == "__main__":
    from serve import openalex_json

    refresh(openalex_json)
