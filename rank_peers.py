"""Rank public GitHub contributors for the two peer discovery intents."""
from collections import Counter, defaultdict
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parent
TOPICS = ("dexterous-hand", "tactile-sensing")
TOPIC_SIGNALS = {
    "dexterous-hand": re.compile(
        r"servo|tendon|firmware|ros[12]|\burdf\b|\bv4 cad\b|\bsdk\b|"
        r"recording script|rotation policy|\brp2040\b", re.I
    ),
    "tactile-sensing": re.compile(
        r"camera|reconstruction|poisson|force.?field|sensor|rendering|shadow|show3d|\benv\.py\b",
        re.I,
    ),
}
NON_TECHNICAL = re.compile(
    r"readme|\bbibtex\b|citation|typo|rebrand|\bpoint x link\b|auto.?sync|"
    r"(?:^|\b)(?:doc\(|document|documentation|instructions)", re.I
)
PROJECT_RELEASE = re.compile(r"full repository|public release commit|added pypi support", re.I)


def evidence_strength(title, topic):
    if NON_TECHNICAL.search(title):
        return 0
    if TOPIC_SIGNALS[topic].search(title):
        return 2
    if PROJECT_RELEASE.search(title):
        return 1
    return 0


def recommend(snapshot, topic, limit=5):
    candidates = defaultdict(list)
    for repo in snapshot["repositories"]:
        if topic not in repo["topics"]:
            continue
        for commit in repo["commits"]:
            strength = evidence_strength(commit["title"], topic)
            if strength:
                candidates[commit["login"].casefold()].append({
                    **commit,
                    "project": repo["name"],
                    "project_summary": repo["summary"],
                    "repository": repo["repo"],
                    "repository_url": f"https://github.com/{repo['repo']}",
                    "archived": repo["archived"],
                    "strength": strength,
                })

    def priority(row):
        return row["strength"], not row["archived"], row["date"]

    leads = []
    for commits in candidates.values():
        evidence = sorted(commits, key=priority, reverse=True)
        leads.append(evidence[0])
    leads.sort(key=lambda row: (priority(row), row["login"].casefold()), reverse=True)

    results, per_repo = [], Counter()
    for lead in leads:
        repository = lead["repository"]
        if per_repo[repository] < 2:
            results.append(lead)
            per_repo[repository] += 1
        if len(results) == limit:
            break
    return results


def build_peer_results(snapshot):
    return {
        "fetched_on": snapshot["fetched_on"],
        "repositories": len(snapshot["repositories"]),
        "commits_per_repository": snapshot["commits_per_repository"],
        "commits": sum(len(repo["commits"]) for repo in snapshot["repositories"]),
        "topics": {topic: recommend(snapshot, topic) for topic in TOPICS},
    }


def main():
    snapshot = json.loads((ROOT / "data/github_peers.json").read_text(encoding="utf-8"))
    results = build_peer_results(snapshot)
    output = ROOT / "artifacts/github_peer_results.json"
    output.parent.mkdir(exist_ok=True)
    output.write_text(json.dumps(results, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for topic, people in results["topics"].items():
        print(topic)
        for rank, item in enumerate(people, 1):
            print(f"  {rank}. @{item['login']} · {item['project']} · {item['title']} · {item['url']}")


if __name__ == "__main__":
    main()
