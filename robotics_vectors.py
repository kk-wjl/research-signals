"""Build and search a local MiniLM index for recent robot manipulation papers."""

import argparse
from bisect import bisect_left, bisect_right
from datetime import date, datetime, timezone
from functools import lru_cache
from hashlib import file_digest
import json
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import perf_counter

from compare import BM25, MODEL_DIR, encode
from fetch import document_text, unique_works, with_abstract
from fusion import TOP_PAPERS_PER_RETRIEVER
from robotics_search import (
    fetch_page, hybrid_works, robotics_intent, six_months_before,
)

LIBRARY = Path(__file__).resolve().parent / "data" / "robotics-vectors.npz"
HNSW_LINKS = 32
HNSW_CONSTRUCTION = 100
HNSW_SEARCH = 64
CORPUS_SEARCHES = tuple(dict.fromkeys((
    *robotics_intent("Tactile slip detection or regrasping on a dexterous robot hand").searches,
    *robotics_intent("Tactile in-hand rotation on a robotic hand").searches,
    '("robot hand" OR "dexterous manipulation" OR "in-hand manipulation") AND (tactile OR visuotactile)',
    '("robot grasping" OR "robotic grasping" OR "robotic gripper") AND (tactile OR "force feedback")',
    '("robotic manipulation" OR "soft robot" OR "prosthetic hand") AND (tactile OR visuotactile)',
)))


@lru_cache(maxsize=2)
def file_hash(path, modified):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def model_hashes():
    return {path.name: file_hash(path, path.stat().st_mtime_ns)
            for path in (MODEL_DIR / "model.onnx", MODEL_DIR / "tokenizer.json")}


class VectorLibrary:
    def __init__(self, metadata, vectors, hnsw):
        self.metadata = metadata
        self.works = tuple(metadata["works"])
        self.vectors = vectors
        self.hnsw = hnsw
        self.dates = tuple(work["publication_date"] for work in self.works)
        if len(self.works) != len(vectors) or hnsw.ntotal != len(vectors) or hnsw.d != vectors.shape[1]:
            raise ValueError("The vector library has mismatched IDs and vectors.")
        self.documents = [document_text(work) for work in self.works]
        self.lexical = BM25(self.documents)

    def date_range(self, start, end):
        return (bisect_left(self.dates, start.isoformat()), bisect_right(self.dates, end.isoformat()))

    def neighbors(self, query, bounds, backend, *, k=TOP_PAPERS_PER_RETRIEVER, ef_search=HNSW_SEARCH):
        import faiss
        import numpy as np

        first, last = bounds
        k = min(k, last - first)
        if k <= 0:
            return []
        if backend == "exact":
            scores = self.vectors[first:last] @ query
            top = np.argpartition(-scores, k - 1)[:k]
            return (top[np.lexsort((top, -scores[top]))] + first).tolist()
        if backend != "hnsw":
            raise ValueError(f"Unknown robotics search backend: {backend}")
        params = faiss.SearchParametersHNSW()
        params.efSearch = ef_search
        if bounds != (0, len(self.works)):
            selector = faiss.IDSelectorRange(first, last)
            params.sel = selector
        _, indices = self.hnsw.search(query.reshape(1, -1), k, params=params)
        return [index for index in indices[0].tolist() if index >= 0]

    def lexical_top(self, query, bounds):
        first, last = bounds
        index = self.lexical if bounds == (0, len(self.works)) else BM25(self.documents[first:last])
        scores = index.score(query)
        ordered = sorted((i for i, score in enumerate(scores) if score > 0),
                         key=lambda i: (-scores[i], self.works[first + i]["id"]))
        return [first + i for i in ordered[:TOP_PAPERS_PER_RETRIEVER]]

    def hybrid(self, intent, bounds, backend):
        if bounds[0] == bounds[1]:
            return []
        query = encode([intent.rank_text])[0].astype("float32")
        lexical = self.lexical_top(intent.rank_text, bounds)
        return hybrid_works(self.works, intent, lexical, self.neighbors(query, bounds, backend))


@lru_cache(maxsize=2)
def read_library(path, modified):
    import faiss
    import numpy as np

    with np.load(path, allow_pickle=False) as data:
        metadata = json.loads(data["metadata"].item())
        for work in metadata["works"]:
            byline = work["authorships"]
            if any("author_position" in row for row in byline):
                continue
            # Earlier libraries saved the complete OpenAlex byline in order.
            for index, row in enumerate(byline):
                row["author_position"] = "first" if index == 0 else ("last" if index == len(byline) - 1 else "middle")
        return VectorLibrary(metadata, data["vectors"], faiss.deserialize_index(data["hnsw"]))


def load_library(path=LIBRARY):
    try:
        modified = path.stat().st_mtime_ns
    except FileNotFoundError:
        return None
    library = read_library(path, modified)
    return library if library.metadata["model_hashes"] == model_hashes() else None


def collect_works(openalex_works, start, end, pages):
    metadata = {"queries": {}, "start": start.isoformat(), "end": end.isoformat()}

    def results():
        for search in CORPUS_SEARCHES:
            seen = 0
            for page in range(1, pages + 1):
                rows = fetch_page(openalex_works, search, start, end, page=page, per_page=100)
                seen += len(rows)
                yield from rows
                if len(rows) < 100:
                    break
            metadata["queries"][search] = seen
            print(f"OpenAlex · {seen} records · {search}", flush=True)

    works = []
    for raw in unique_works(results(), start, end):
        work = with_abstract(raw)
        work.pop("abstract_inverted_index", None)
        work["authorships"] = [{
            "author": row["author"],
            "institutions": [{"display_name": inst.get("display_name")} for inst in row.get("institutions", [])],
            **{key: row[key] for key in ("author_position", "raw_author_name") if key in row},
        } for row in work["authorships"]]
        works.append(work)
    metadata["works"] = sorted(works, key=lambda work: (work["publication_date"], work["id"]))
    return metadata


def build(openalex_works, end, pages, path):
    import faiss
    import numpy as np

    metadata = collect_works(openalex_works, six_months_before(end), end, pages)
    if not metadata["works"]:
        raise ValueError("OpenAlex returned no eligible works for the vector library.")
    metadata["fetched_at_utc"] = datetime.now(timezone.utc).isoformat()
    metadata["model_hashes"] = model_hashes()
    documents = [document_text(work) for work in metadata["works"]]
    previous = load_library(path)
    cached = {text: vector for text, vector in zip(previous.documents, previous.vectors)} if previous else {}
    new_documents = list(dict.fromkeys(text for text in documents if text not in cached))
    if new_documents:
        print(f"Encoding {len(new_documents)} new title/abstract pairs on CPU…", flush=True)
        cached.update(zip(new_documents, encode(new_documents).astype(np.float32)))
    vectors = np.stack([cached[text] for text in documents])
    index = faiss.IndexHNSWFlat(vectors.shape[1], HNSW_LINKS, faiss.METRIC_INNER_PRODUCT)
    index.hnsw.efConstruction = HNSW_CONSTRUCTION
    started = perf_counter()
    index.add(vectors)
    metadata["hnsw_build_seconds"] = perf_counter() - started

    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as temporary:
        temporary_path = Path(temporary.name)
        try:
            np.savez_compressed(temporary, vectors=vectors, hnsw=faiss.serialize_index(index),
                                metadata=json.dumps(metadata, ensure_ascii=False))
            temporary.flush()
            temporary_path.replace(path)
        finally:
            temporary_path.unlink(missing_ok=True)
    print(f"Saved {len(vectors)} unique works ({vectors.shape[1]} dimensions) to {path}", flush=True)


def main():
    from serve import openalex_works

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--as-of", type=date.fromisoformat, default=date.today())
    parser.add_argument("--pages", type=int, choices=range(1, 11), default=5, metavar="1–10")
    parser.add_argument("--output", type=Path, default=LIBRARY)
    args = parser.parse_args()
    build(openalex_works, args.as_of, args.pages, args.output)


if __name__ == "__main__":
    main()
