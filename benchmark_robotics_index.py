"""Compare exact CPU KNN and Faiss HNSW on one saved OpenAlex corpus."""

import argparse
from datetime import date, datetime, timezone
import json
import platform
from pathlib import Path
from time import perf_counter_ns

import faiss
import numpy as np

from benchmark_recent_robotics import QUERIES
from compare import encode
from fusion import TOP_PAPERS_PER_RETRIEVER
from robotics_search import hybrid_works, robotics_intent, six_months_before
from robotics_vectors import HNSW_CONSTRUCTION, HNSW_LINKS, HNSW_SEARCH, LIBRARY, load_library
from serve import robotics_people

PROBES = (
    "Who uses tactile sensors to detect slip during a robot pinch grasp?",
    "Tactile friction and slip estimation on multi-finger robot hands under dynamic loading.",
    "Closed-loop tactile regrasping after a poor initial contact on a robotic hand.",
    "Detecting slip from fingertip vibrations on a robot gripper across novel objects.",
    "Real robot in-hand rotation with tactile sensing and no external camera.",
    "Learning visuotactile policies with a dexterous robot hand for cluttered scenes.",
    "Tactile contact localization on a robot hand when the object is occluded.",
    "Using soft robot fingers and touch feedback to grasp delicate objects.",
    "Find someone studying which tactile sensor helps a robot hand estimate grasp stability.",
)
SETTINGS = (32, HNSW_SEARCH, 128)


def latency(library, vectors, bounds, repeats):
    measurements = {method: [] for method in ("exact", *(f"hnsw_{ef}" for ef in SETTINGS))}
    methods = [("exact", HNSW_SEARCH), *(("hnsw", ef) for ef in SETTINGS)]
    for query in vectors:
        for method, ef in methods:
            library.neighbors(query, bounds, method, ef_search=ef)
    for attempt in range(repeats):
        for query in vectors:
            # Rotate order to reduce systematic cache and clock effects.
            for offset in range(len(methods)):
                method, ef = methods[(attempt + offset) % len(methods)]
                begin = perf_counter_ns()
                library.neighbors(query, bounds, method, ef_search=ef)
                elapsed = (perf_counter_ns() - begin) / 1e6
                measurements[method if method == "exact" else f"hnsw_{ef}"].append(elapsed)
    return {method: {"p50_ms": float(np.percentile(times, 50)),
                     "p95_ms": float(np.percentile(times, 95)), "calls": len(times)}
            for method, times in measurements.items()}


def evaluate(library, as_of, repeats):
    start = six_months_before(as_of)
    bounds = library.date_range(start, as_of)
    eligible = bounds[1] - bounds[0]
    if eligible < TOP_PAPERS_PER_RETRIEVER:
        raise ValueError("At least 25 eligible papers are required to benchmark Recall@25.")
    goals = {**QUERIES, **{f"probe-{i}": (text, None) for i, text in enumerate(PROBES, 1)}}
    intents = [robotics_intent(text) for text, _ in goals.values()]
    queries = [encode([intent.rank_text])[0].astype(np.float32) for intent in intents]
    metrics = latency(library, queries, bounds, repeats)
    run = {"evaluated_at_utc": datetime.now(timezone.utc).isoformat(),
           "hardware": platform.platform(), "faiss_version": faiss.__version__,
           "start": start.isoformat(), "end": as_of.isoformat(), "papers": eligible,
           "index_fetched_at_utc": library.metadata["fetched_at_utc"], "source_queries": library.metadata["queries"],
           "hnsw": {"M": HNSW_LINKS, "efConstruction": HNSW_CONSTRUCTION, "app_efSearch": HNSW_SEARCH},
           "hnsw_build_seconds": library.metadata["hnsw_build_seconds"],
           "top_k": TOP_PAPERS_PER_RETRIEVER, "latency": metrics, "queries": {}}
    for (name, (goal, criterion)), intent, vector in zip(goals.items(), intents, queries, strict=True):
        exact = library.neighbors(vector, bounds, "exact")
        neighbors = {ef: library.neighbors(vector, bounds, "hnsw", ef_search=ef) for ef in SETTINGS}
        if len(exact) != TOP_PAPERS_PER_RETRIEVER or any(
            not bounds[0] <= index < bounds[1] for row in [exact, *neighbors.values()] for index in row
        ):
            raise RuntimeError("A vector result violated the benchmark date range.")
        result = {"goal": goal, "criterion": criterion, "recall_at_25": {
            ef: len(set(exact) & set(hits)) / TOP_PAPERS_PER_RETRIEVER for ef, hits in neighbors.items()
        }}
        if criterion:
            lexical = library.lexical_top(intent.rank_text, bounds)
            result.update({"rankings": {}, "evidence": {}})
            for method, indices in (("exact", exact), ("hnsw", neighbors[HNSW_SEARCH])):
                ranked = robotics_people(hybrid_works(library.works, intent, lexical, indices))
                result["rankings"][method] = [
                    {"name": person["name"], "author": person["profile_url"], "work": person["papers"][0]["work_id"]}
                    for person in ranked
                ]
                for person in ranked:
                    paper = person["sources"][0]
                    result["evidence"][paper["work_id"]] = {key: paper[key] for key in ("title", "date", "url", "abstract")}
        run["queries"][name] = result

    for ef in SETTINGS:
        metrics[f"hnsw_{ef}"]["mean_recall_at_25"] = float(np.mean([q["recall_at_25"][ef] for q in run["queries"].values()]))
    return run


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--as-of", type=date.fromisoformat, default=date.today())
    parser.add_argument("--library", type=Path, default=LIBRARY)
    parser.add_argument("--repeats", type=int, default=80)
    parser.add_argument("--output", type=Path, default=Path("artifacts/robotics-index-run.json"))
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("--repeats must be positive")
    library = load_library(args.library)
    if library is None:
        parser.error("Build a matching vector library with robotics_vectors.py first.")
    faiss.omp_set_num_threads(1)
    run = evaluate(library, args.as_of, args.repeats)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(run, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(run["latency"], indent=2))


if __name__ == "__main__":
    main()
