"""Compare the website's three rankings on recent OpenAlex robotics papers."""

import argparse
from datetime import date, datetime, timezone
import json
from pathlib import Path

from robotics_search import fetch_candidates, rank_candidates, robotics_intent, six_months_before
from serve import openalex_works, robotics_people

QUERIES = {
    "early-slip": (
        "I want to talk to a researcher who detects early slipping from tactile signals during a robotic grasp, before the object falls.",
        "Original robotics research using tactile signals to detect slip during grasp or contact. Slip prediction or detection counts; a general grip classifier or a passive sensor material does not.",
    ),
    "failed-pickup": (
        "Who used tactile feedback to regrasp an object after a failed pickup or unstable grip on a physical robot?",
        "Original research showing a physical robot using tactile feedback to adjust or retry a grasp after instability or failure. Generic grasp planning, detection alone, or a policy with no documented grasp recovery does not count.",
    ),
    "multi-finger": (
        "Find researchers who worked on tactile slip detection or regrasping on a multi-finger robot hand in the last six months.",
        "Original research explicitly using tactile feedback for slip detection or reactive regrasp on a dexterous or multi-finger robotic hand. A two-jaw gripper or unspecified hand is insufficient.",
    ),
}


def collect(end):
    start = six_months_before(end)
    run = {"fetched_at_utc": datetime.now(timezone.utc).isoformat(),
           "start": start.isoformat(), "end": end.isoformat(), "queries": {}}
    for name, (goal, criterion) in QUERIES.items():
        intent = robotics_intent(goal)
        works = fetch_candidates(openalex_works, intent, start, end)
        rankings = {}
        evidence = {}
        for method, ranked in rank_candidates(works, intent).items():
            people = robotics_people(ranked)
            rankings[method] = [{"name": person["name"], "author": person["profile_url"],
                                 "work": person["papers"][0]["work_id"]} for person in people]
            for person in people:
                paper = person["sources"][0]
                evidence[paper["work_id"]] = {key: paper[key] for key in ("title", "date", "url", "abstract")}
        run["queries"][name] = {
            "goal": goal, "criterion": criterion, "papers_checked": len(works),
            "searches": intent.searches, "rankings": rankings, "evidence": dict(sorted(evidence.items())),
        }
    return run


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--as-of", type=date.fromisoformat, default=date.today())
    parser.add_argument("--output", type=Path, default=Path("artifacts/recent-robotics-run.json"))
    args = parser.parse_args()
    run = collect(args.as_of)
    args.output.write_text(json.dumps(run, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Saved three rankings and pooled evidence for {len(run['queries'])} queries to {args.output}")


if __name__ == "__main__":
    main()
