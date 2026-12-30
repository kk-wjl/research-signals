"""Compare BM25 and MiniLM for intent-based author discovery."""
import argparse
from collections import Counter, defaultdict, OrderedDict
from functools import lru_cache
import hashlib
import json
import math
from pathlib import Path
import re
from threading import Lock

from fusion import PAPER_TIERS, RRF_OFFSET, TOP_PAPERS_PER_RETRIEVER, fuse_papers
from runtime_config import HOSTED_DEMO
from search_timing import stage

MODEL_DIR = Path(__file__).resolve().parent / "model"
_cpu = Lock()
HOSTED_BATCH = 8
_batch_vectors = OrderedDict()

QUERIES = {
    "dexterous-touch": "Tactile feedback for dexterous in-hand object manipulation with an anthropomorphic robot hand",
    "slip-detection": "Detecting incipient slip from a robot fingertip during grasping",
    "visuotactile-learning": "Learning dexterous manipulation policies by combining camera observations and touch",
}

def terms(text):
    return re.findall(r"[a-z0-9]+", text.lower())

class BM25:
    def __init__(self, documents):
        counts = [Counter(terms(document)) for document in documents]
        sizes = [sum(document.values()) for document in counts]
        self.size = len(counts)
        mean_size = sum(sizes) / self.size if any(sizes) else 1
        self.postings = defaultdict(list)
        for index, (document, size) in enumerate(zip(counts, sizes)):
            normalizer = 1.2 * (0.25 + 0.75 * size / mean_size)
            for term, frequency in document.items():
                self.postings[term].append((index, frequency * 2.2 / (frequency + normalizer)))

    def score(self, query):
        scores = [0.0] * self.size
        for term in sorted(set(terms(query))):
            matches = self.postings.get(term, ())
            inverse_frequency = math.log1p((self.size - len(matches) + 0.5) / (len(matches) + 0.5))
            for index, weight in matches:
                scores[index] += inverse_frequency * weight
        return scores


def bm25(documents, queries):
    index = BM25(documents)
    return [index.score(query) for query in queries]


@lru_cache(maxsize=2)
def load_encoder(model_dir, revision):
    import onnxruntime as ort
    from tokenizers import Tokenizer

    tokenizer = Tokenizer.from_file(str(model_dir / "tokenizer.json"))
    tokenizer.enable_truncation(max_length=160 if HOSTED_DEMO else 256)
    tokenizer.enable_padding(pad_id=0, pad_token="[PAD]")
    options = ort.SessionOptions()
    options.intra_op_num_threads = 1 if HOSTED_DEMO else 4
    session = ort.InferenceSession(str(model_dir / "model.onnx"), sess_options=options, providers=["CPUExecutionProvider"])
    return tokenizer, session, {item.name for item in session.get_inputs()}


def embed(texts, model_dir):
    import numpy as np

    revision = tuple((model_dir / name).stat().st_mtime_ns for name in ("model.onnx", "tokenizer.json"))
    tokenizer, session, input_names = load_encoder(model_dir, revision)
    batches = []
    batch_size = HOSTED_BATCH if HOSTED_DEMO else 16
    for start in range(0, len(texts), batch_size):
        encoded = tokenizer.encode_batch(texts[start : start + batch_size])
        mask = np.asarray([item.attention_mask for item in encoded], dtype=np.int64)
        inputs = {
            "input_ids": np.asarray([item.ids for item in encoded], dtype=np.int64),
            "attention_mask": mask,
            "token_type_ids": np.asarray([item.type_ids for item in encoded], dtype=np.int64),
        }
        tokens = session.run(None, {name: value for name, value in inputs.items() if name in input_names})[0]
        pooled = (tokens * mask[..., None]).sum(axis=1) / mask.sum(axis=1, keepdims=True)
        batches.append(pooled / np.linalg.norm(pooled, axis=1, keepdims=True))
    return np.concatenate(batches)


def encode(texts):
    model_dir = MODEL_DIR / "hosted" if HOSTED_DEMO else MODEL_DIR
    for name in ("model.onnx", "tokenizer.json"):
        if not (model_dir / name).is_file():
            raise FileNotFoundError(model_dir / name)
    if not HOSTED_DEMO:
        return embed(texts, model_dir)
    # Dynamic quantization depends on the other texts in the batch. Reuse
    # only identical ordered batches, keyed without retaining the raw inputs.
    import numpy as np

    revision = tuple((model_dir / name).stat().st_mtime_ns for name in ("model.onnx", "tokenizer.json"))
    batches = []
    with stage("encoder_wait"):
        _cpu.acquire()
    try:
        for start in range(0, len(texts), HOSTED_BATCH):
            batch = texts[start:start + HOSTED_BATCH]
            key = (revision, tuple(hashlib.sha256(text.encode()).digest() for text in batch))
            if key in _batch_vectors:
                _batch_vectors.move_to_end(key)
            else:
                with stage("encoder"):
                    _batch_vectors[key] = embed(batch, model_dir)
                if len(_batch_vectors) > 128:
                    _batch_vectors.popitem(last=False)
            batches.append(_batch_vectors[key])
    finally:
        _cpu.release()
    return np.concatenate(batches)


def rank_authors(papers, scores, limit=5, priorities=None):
    author_papers = defaultdict(list)
    tracks_evidence_tiers = priorities is not None
    if priorities is None:
        priorities = [0] * len(papers)
    for paper, score, tier in zip(papers, scores, priorities, strict=True):
        for author in paper["authors"]:
            author_papers[author["id"]].append((tier, float(score), paper, author))

    ranked = []
    for papers_for_author in author_papers.values():
        evidence = sorted(papers_for_author, key=lambda row: (-row[0], -row[1], row[2]["id"]))[:3]
        lead_tier, best, _, author = evidence[0]
        # Only similarly strong evidence contributes to the author ranking.
        score = best + 0.10 * sum(
            max(0, point) for tier, point, _, _ in evidence[1:] if tier == lead_tier
        )
        person = {
            **author, "score": round(score, 8),
            "evidence": [
                {key: paper[key] for key in ("id", "doi", "title", "year")}
                for _, _, paper, _ in evidence
            ],
        }
        if tracks_evidence_tiers:
            person["lead_evidence_tier"] = PAPER_TIERS[lead_tier]
        ranked.append((lead_tier, person))

    top, displayed_papers = [], Counter()
    for _, person in sorted(ranked, key=lambda row: (-row[0], -row[1]["score"], row[1]["id"])):
        primary = person["evidence"][0]["id"]
        if displayed_papers[primary] >= 2:
            continue
        top.append(person)
        displayed_papers[primary] += 1
        if len(top) == limit:
            break
    return top

def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path("data/openalex.json"))
    parser.add_argument("--model-dir", type=Path, default=Path("model"))
    parser.add_argument("--output", type=Path, default=Path("artifacts/comparison.json"))
    args = parser.parse_args()

    corpus = json.loads(args.data.read_text())
    papers = corpus["papers"]
    documents = [f"{paper['title']}. {paper['abstract']}" for paper in papers]
    queries = list(QUERIES.values())
    keyword = bm25(documents, queries)
    vectors = embed(documents + queries, args.model_dir)
    semantic = vectors[len(papers):] @ vectors[:len(papers)].T
    with (args.model_dir / "model.onnx").open("rb") as model_file:
        model_sha256 = hashlib.file_digest(model_file, "sha256").hexdigest()
    results = {
        "corpus": {
            "papers": len(papers),
            "with_abstract": sum(bool(paper["abstract"]) for paper in papers),
            "authors": len({author["id"] for paper in papers for author in paper["authors"]}),
            "fetched_at_utc": corpus["fetched_at_utc"],
            "sha256": hashlib.sha256(args.data.read_bytes()).hexdigest(),
        },
        "model": "sentence-transformers/all-MiniLM-L6-v2 (ONNX, mean pooling, L2 normalization)",
        "model_sha256": model_sha256,
        "tokenizer_sha256": hashlib.sha256((args.model_dir / "tokenizer.json").read_bytes()).hexdigest(),
        "hybrid": {
            "paper_candidates_per_retriever": TOP_PAPERS_PER_RETRIEVER,
            "rrf_offset": RRF_OFFSET,
            "evidence_tiers_high_to_low": [PAPER_TIERS[tier] for tier in sorted(PAPER_TIERS, reverse=True)],
        },
        "queries": {},
    }
    for index, (key, query) in enumerate(QUERIES.items()):
        candidates, fused_scores, tiers = fuse_papers(papers, keyword[index], semantic[index], key)
        results["queries"][key] = {
            "text": query,
            "bm25": rank_authors(papers, keyword[index]),
            "embedding": rank_authors(papers, semantic[index]),
            "hybrid": rank_authors(candidates, fused_scores, priorities=tiers),
            "hybrid_unique_candidate_papers": len(candidates),
        }
    write_json(args.output, results)
    print(f"Wrote results for {len(queries)} queries to {args.output}")

if __name__ == "__main__":
    main()
