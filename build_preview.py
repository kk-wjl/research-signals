"""Package the local evaluation results for the static browser preview."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def main():
    comparison = json.loads((ROOT / "artifacts/comparison.json").read_text(encoding="utf-8"))
    evaluation = json.loads((ROOT / "artifacts/evaluation.json").read_text(encoding="utf-8"))
    if set(comparison["queries"]) != set(evaluation["queries"]):
        raise ValueError("The comparison and evaluation reports cover different queries.")
    for query_id, query in comparison["queries"].items():
        for method, metrics in evaluation["queries"][query_id].items():
            cards = query[method]
            judgments = metrics["judgments"]
            if len(cards) != len(judgments) or any(
                author["evidence"][0]["id"].rsplit("/", 1)[-1] != judgment["paper"]
                or author["name"] != judgment["author"]
                for author, judgment in zip(cards, judgments, strict=True)
            ):
                raise ValueError(f"Out-of-date judgments for {query_id}/{method}. Run evaluate.py.")
    payload = json.dumps({
        "corpus": comparison["corpus"],
        "queries": comparison["queries"],
        "evaluation": evaluation["queries"],
    }, ensure_ascii=True, separators=(",", ":"))
    target = ROOT / "web/results.js"
    target.write_text(f"window.recommendationResults = {payload};\n", encoding="utf-8")
    print(f"Built {target.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
