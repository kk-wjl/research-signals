"""Score the top-five recommendation cards using stored pilot relevance judgments."""
import argparse
import json
import math
from pathlib import Path
from statistics import mean

from compare import write_json


METHODS = ("bm25", "embedding", "hybrid")
METHOD_NAMES = {"bm25": "BM25", "embedding": "MiniLM", "hybrid": "Hybrid + rerank"}


def dcg(grades):
    return sum((2**grade - 1) / math.log2(rank + 2) for rank, grade in enumerate(grades))


def write_report(path, comparison, evaluation):
    corpus = comparison["corpus"]
    lines = [
        "# Local collaborator ranking results", "",
        f"{corpus['papers']} OpenAlex works, {corpus['with_abstract']} abstracts, and {corpus['authors']} distinct author IDs.",
        "",
        "Strict Precision@5 is the fraction of five author cards with direct primary evidence.",
        "The assistant labeled the pooled lead papers after inspecting the outputs.",
        "The two original rankings use identical inputs and match their prior outputs.",
        "",
        "| Query | BM25 | MiniLM | Hybrid + rerank |",
        "| --- | ---: | ---: | ---: |",
    ]
    for query_id, scores in evaluation["queries"].items():
        fields = [f"{scores[method]['strict_precision_at_5']:.0%}" for method in METHODS]
        lines.append(f"| {query_id} | {' | '.join(fields)} |")
    averages = [f"{evaluation['macro_precision_at_5'][method]:.1%}" for method in METHODS]
    lines.append(f"| Macro average | {' | '.join(averages)} |")

    for query_id, query in comparison["queries"].items():
        lines.extend([
            "", f"## {query_id}", "", query["text"], "",
            f"Hybrid candidate papers after deduplication: {query['hybrid_unique_candidate_papers']}.", "",
            "| Method | Rank | Author | Lead paper | Grade |", "| --- | ---: | --- | --- | ---: |",
        ])
        for method in METHODS:
            judgments = evaluation["queries"][query_id][method]["judgments"]
            for rank, (author, judgment) in enumerate(zip(query[method], judgments, strict=True), 1):
                paper = author["evidence"][0]
                title = paper["title"].replace("|", r"\|")
                url = paper["doi"] or paper["id"]
                lines.append(
                    f"| {METHOD_NAMES[method]} | {rank} | [{author['name']}]({author['id']}) | "
                    f"[{title}]({url}) ({paper['year']}) | {judgment['grade']} |"
                )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--comparison", type=Path, default=Path("artifacts/comparison.json"))
    parser.add_argument("--labels", type=Path, default=Path("data/pilot_labels.json"))
    parser.add_argument("--output", type=Path, default=Path("artifacts/evaluation.json"))
    parser.add_argument("--report", type=Path, default=Path("artifacts/RESULTS.md"))
    args = parser.parse_args()
    comparison = json.loads(args.comparison.read_text())
    labels = json.loads(args.labels.read_text())
    outcomes = {}
    for query_id, query in comparison["queries"].items():
        rankings = {}
        best_by_author = {}
        for method in METHODS:
            entries = []
            if len(query[method]) > 5:
                raise ValueError(f"{query_id}/{method} contains more than five recommendations")
            for author in query[method]:
                paper = author["evidence"][0]["id"].rsplit("/", 1)[-1]
                grade, reason = labels[query_id][paper]
                entries.append({"author": author["name"], "paper": paper, "grade": grade, "reason": reason})
                best_by_author[author["id"]] = max(grade, best_by_author.get(author["id"], 0))
            rankings[method] = entries
        ideal = dcg(sorted(best_by_author.values(), reverse=True)[:5])
        outcomes[query_id] = {
            method: {
                "strict_precision_at_5": sum(row["grade"] == 2 for row in entries) / 5,
                "pooled_ndcg_at_5": round(dcg([row["grade"] for row in entries]) / ideal, 4) if ideal else 0,
                "judgments": entries,
            }
            for method, entries in rankings.items()
        }
    report = {
        "protocol": "Assistant annotation after examining pooled outputs. Grades apply to the first paper displayed on each author card, not the author or willingness to collaborate. Grade 2: direct primary evidence; grade 1: adjacent work or relevant review; grade 0: no useful evidence. nDCG uses the best observed grade for each unique author across both rankings as the pooled ideal.",
        "queries": outcomes,
        "macro_precision_at_5": {
            method: mean(outcome[method]["strict_precision_at_5"] for outcome in outcomes.values())
            for method in METHODS
        },
    }
    write_json(args.output, report)
    write_report(args.report, comparison, report)
    for query_id, models in outcomes.items():
        print(query_id, {method: (entry["strict_precision_at_5"], entry["pooled_ndcg_at_5"]) for method, entry in models.items()})

if __name__ == "__main__":
    main()
