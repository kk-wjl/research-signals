"""Fuse paper retrieval and prioritize evidence for the three pilot intents."""
from collections import defaultdict
import re


TOP_PAPERS_PER_RETRIEVER = 25
RRF_OFFSET = 60
PAPER_TIERS = {
    3: "direct primary evidence (rule)",
    2: "other or unconfirmed primary evidence",
    1: "review or survey",
    0: "conference report or editorial",
}

TOUCH = r"\b(?:tactile|haptic|touch)\b"
HAND = r"\b(?:hands?|multi[- ]?finger(?:ed)?)\b"
DEXTERITY = r"\b(?:dexter\w*|in[- ]hand|fingertip manipulation)\b"
INCIPIENT = r"\b(?:(?:incipient|early|onset of|partial|local)\s+slip|slip onset|before gross slip)\b"
VISUAL_TOUCH = (
    r"\b(?:visuo[- ]?tactile|visual[- ]tactile|vision[- ]tactile)\b"
    r"|\b(?:integrat\w*|combin\w*|fus\w*) [^.]{0,90}"
    r"\b(?:vision|visual|camera)\b[^.]{0,55}\b(?:and|with) tactile\b"
)
LEARNING = r"\b(?:policy|policies|learning|imitation)\b"
MANIPULATION = r"\b(?:manipulat\w*|contact[- ]rich|grasp\w*)\b"

# Query requirements are declared explicitly for the fixed pilot.
INTENT_REQUIREMENTS = {
    "dexterous-touch": (TOUCH, HAND, DEXTERITY),
    "slip-detection": (TOUCH, INCIPIENT),
    "visuotactile-learning": (VISUAL_TOUCH, LEARNING, MANIPULATION),
}

PRIMARY_TITLE = r"\b(?:design|learning|detection|algorithm|control|method|framework|interface)\b"
PRIMARY_ABSTRACT = (
    r"\b(?:we|this (?:paper|work|study|article|letter))\s+"
    r"(?:\w+\s+){0,2}(?:propos\w*|present\w*|introduc\w*|develop\w*|design\w*|demonstrat\w*)\b"
)


def evidence_priority(query_id, paper):
    title = paper["title"].lower()
    abstract = paper["abstract"].lower()
    if re.search(r"\b(?:editorial|conference report|report on the|meeting report|session report)\b", title):
        return 0
    if re.search(r"\b(?:review|survey|meta-analysis)\b", title):
        return 1
    text = f"{title}. {abstract}"
    has_primary_cue = re.search(PRIMARY_TITLE, title) or re.search(PRIMARY_ABSTRACT, abstract)
    if has_primary_cue and all(re.search(term, text) for term in INTENT_REQUIREMENTS[query_id]):
        return 3
    return 2


def reciprocal_rank_fusion(rankings, limit=TOP_PAPERS_PER_RETRIEVER):
    """Combine ordered identifiers from independent retrieval branches."""
    combined = defaultdict(float)
    for ranking in rankings:
        for rank, identifier in enumerate(ranking[:limit], 1):
            combined[identifier] += 1 / (RRF_OFFSET + rank)
    return combined


def fuse_papers(papers, bm25_scores, embedding_scores, query_id):
    """Combine paper ranks, keeping papers found by either retriever."""
    rankings = []
    for scores in (bm25_scores, embedding_scores):
        rankings.append(sorted(range(len(papers)), key=lambda index: (-scores[index], papers[index]["id"])))
    combined = reciprocal_rank_fusion(rankings)

    candidates = [papers[index] for index in combined]
    scores = list(combined.values())
    tiers = [evidence_priority(query_id, paper) for paper in candidates]
    return candidates, scores, tiers
