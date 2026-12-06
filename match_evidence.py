"""Assess research criteria against the same lead paper shown on an author card."""

import re

from compare import encode
from fetch import with_abstract
from research_qa import terms


MATCH_PRIORITY = {"direct": 2, "related": 1, "insufficient": 0}
CRITERION_BREAK = re.compile(
    r"[,;，；、]|\s+(?:and|using|with|for|during|on|under|across|via|from|to|in|at)\s+", re.I,
)
DATE_WINDOW = re.compile(
    r"\b(?:in |over |within |from )?(?:the )?(?:last|past) (?:\d+|one|two|three|four|five|six|twelve) "
    r"(?:months?|years?)\b", re.I,
)
SENTENCE_BREAK = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9])")
CLAUSE_BREAK = re.compile(r"(?<=[:;])\s+")
REVIEW = re.compile(r"\b(?:review|survey|meta[- ]analysis|conference report|editorial)\b", re.I)
REVIEW_ABSTRACT = re.compile(r"\bthis (?:systematic |narrative |scoping )?review\b", re.I)
BACKGROUND = re.compile(
    r"\b(?:prior work|previous work|related work|recent work|future work|we conjecture|"
    r"(?:our|these) results suggest (?:a|the) (?:\w+ ){0,5}path(?:way)? (?:to|toward))\b", re.I,
)
NEGATED = re.compile(
    r"\b(?:(?:did|does|do|was|were) not|not (?:tested|evaluated|validated)|no evidence)\b", re.I,
)
REPORTED_WORK = re.compile(
    r"\b(?:we (?:(?:also|then|therefore|further|experimentally) )?"
    r"(?:(?:present|propos|introduc|develop|show|evaluat|demonstrat|test|train|compar|measur|"
    r"collect|embed|replay|report|validat)\w*|us(?:e[ds]?|ing)|build|built|find|found)|"
    r"our (?:method|approach|framework|system|sensor|results?|"
    r"experiments?|model|augmented|study)|(?:the|this) (?:work|paper|study|article) (?:presents|proposes|"
    r"introduces|shows|evaluates|reports|describes)|(?:experiment\w*|evaluation\w*|tests?|trials?|comparisons?|ablations?|"
    r"results?) (?:on|with|show\w*|demonstrat\w*|"
    r"validat\w*|confirm\w*|reveal\w*)|generalizes|achieves)\b", re.I,
)
PAPER_QUALIFIERS = {"physical", "simulation", "industrial", "clinical", "failed", "unstable", "early", "before", "after"}
QUERY_FILLER = {"using", "find", "meet", "worked", "working", "used", "study", "research", "researcher", "researchers"}
REPORTING_WORDS = {"result", "show", "shows", "showed", "report", "test", "study", "develop", "present", "propose"}
WORD_FORMS = {
    "robotic": "robot", "robotics": "robot", "detecting": "detect", "detection": "detect", "detected": "detect",
    "slipping": "slip", "grasping": "grasp", "grip": "grasp", "gripping": "grasp", "regrasping": "regrasp",
    "incipient": "early", "learning": "learn", "training": "train", "trained": "train", "generation": "generate",
    "generating": "generate", "generated": "generate", "augmentation": "augment", "augmented": "augment",
    "tested": "test", "testing": "test", "evaluated": "test", "evaluation": "test", "evaluating": "test",
    "taxel": "tactile",
}
RELATED_SIMILARITY = 0.51
MAX_EXCERPT_WORDS = 65


def evidence_keywords(text):
    text = re.sub(r"\bvision[- ]language[- ]action\b", "vla", text, flags=re.I)
    text = re.sub(r"\breal(?:[- ]world|[- ](?=robots?\b))", "physical ", text, flags=re.I)
    text = re.sub(r"\bre[- ]grasp", "regrasp", text, flags=re.I)
    text = re.sub(r"\b(?:visuo[- ]?tactile|vibrotactile)\b", "tactile", text, flags=re.I)
    singular = (word[:-3] + "y" if len(word) > 5 and word.endswith("ies")
                else word[:-1] if len(word) > 4 and word.endswith("s") and not word.endswith(("ss", "sis"))
                else word for word in terms(text) - QUERY_FILLER)
    return {WORD_FORMS.get(word, word) for word in singular}


def research_criteria(topic, focus):
    """Keep the task and its stated qualifiers, with alternatives inside a criterion."""
    criteria = []
    seen = set()
    for text in (topic, focus):
        for segment in CRITERION_BREAK.split(DATE_WINDOW.sub("", text)):
            label = segment.strip(" .!?·")
            alternatives = tuple(words for piece in re.split(r"\s+or\s+", label, flags=re.I)
                                 if (words := evidence_keywords(piece)))
            key = frozenset(map(frozenset, alternatives))
            if key and key not in seen:
                criteria.append((label, alternatives))
                seen.add(key)
    return criteria


def reports_research(text):
    return bool(REPORTED_WORK.search(text) and not BACKGROUND.search(text) and not NEGATED.search(text))


def paper_passages(title, abstract):
    sentences = []
    passages = []
    for sentence in SENTENCE_BREAK.split(abstract):
        own = reports_research(sentence)
        words = evidence_keywords(sentence)
        sentences.append((sentence, words, own))
        excerpt = sentence
        if len(sentence.split()) > MAX_EXCERPT_WORDS:
            excerpt = CLAUSE_BREAK.split(sentence, maxsplit=1)[0]
            words, own = evidence_keywords(excerpt), reports_research(excerpt)
        if 4 <= len(excerpt.split()) <= MAX_EXCERPT_WORDS:
            passages.append((excerpt, "abstract", words, own))
    for (previous, previous_words, previous_own), (sentence, words, own) in zip(sentences, sentences[1:]):
        # Keep adjoining evidence only when both sentences describe the paper's work and share a term.
        if previous_own and own and (previous_words & words) - REPORTING_WORDS:
            quote = f"{previous} {sentence}"
            if len(quote.split()) <= MAX_EXCERPT_WORDS:
                passages.append((quote, "abstract", previous_words | words, True))
    passages.append((title, "title", evidence_keywords(title), False))
    return passages


def best_passage(passages, alternatives, primary):
    best = None
    for quote, kind, words, own in passages:
        if not words:
            continue
        for required in alternatives:
            hits = len(words & required)
            if not hits:
                continue
            exact = hits == len(required)
            title_support = kind == "title" and not (required & PAPER_QUALIFIERS)
            supported = bool(primary and exact and (own or title_support))
            key = (supported, hits / len(required), hits, kind == "abstract", -len(quote))
            if best is None or key > best[0]:
                best = (key, quote, kind)
    return best


def comparison_question(criteria):
    supported = next((row for row in criteria if row["status"] == "supported"), None)
    related = next((row for row in criteria if row["status"] == "related"), None)
    gap = next((row for row in criteria if row["status"] == "unconfirmed"), related)
    if supported and gap:
        return f'How would you adapt the approach in this paper for {gap["label"]}?'
    if supported:
        return f'What result on {supported["label"]} would you try to reproduce in a different setup?'
    if related and gap:
        return f'How would you test whether the approach in this paper applies to {gap["label"]}?'
    return ""


def assess_publications(works, topic, focus=""):
    """Return citation-backed evidence on deduplicated, already retrieved lead works."""
    criteria = research_criteria(topic, focus)
    if not criteria:
        return {}
    assessed = {}
    pending = []
    for identifier, work in works.items():
        abstract = " ".join(with_abstract(work)["abstract"].split())
        passages = paper_passages(work["title"], abstract)
        primary = bool(abstract and work.get("type") not in {"review", "editorial", "paratext"}
                       and not REVIEW.search(work["title"]) and not REVIEW_ABSTRACT.search(abstract))
        rows = []
        for label, alternatives in criteria:
            row = {"label": label, "status": "unconfirmed"}
            rows.append(row)
            if best := best_passage(passages, alternatives, primary):
                (supported, coverage, hits, *_), quote, kind = best
                if supported:
                    row.update(status="supported", quote=quote, source_kind=kind)
                elif coverage == 1 or (hits >= 2 and coverage >= 2 / 3):
                    row.update(status="related", quote=quote, source_kind=kind)
                elif coverage >= 0.5 or hits >= 2:
                    pending.append((row, quote, kind))
        assessed[identifier] = {"criteria": rows}

    if pending:
        texts = list(dict.fromkeys([*(row["label"] for row, _, _ in pending), *(quote for _, quote, _ in pending)]))
        vectors = dict(zip(texts, encode(texts)))
        for row, quote, kind in pending:
            if vectors[row["label"]] @ vectors[quote] >= RELATED_SIMILARITY:
                row.update(status="related", quote=quote, source_kind=kind)

    for match in assessed.values():
        rows = match["criteria"]
        supported = sum(row["status"] == "supported" for row in rows)
        has_evidence = any(row["status"] != "unconfirmed" for row in rows)
        match["status"] = "direct" if supported == len(rows) else "related" if has_evidence else "insufficient"
        if question := comparison_question(rows):
            match["question"] = question
    return assessed


def evidence_priority(person):
    match = person.get("match_evidence") or {}
    criteria = match.get("criteria", ())
    return (MATCH_PRIORITY.get(match.get("status"), 0),
            bool(criteria and criteria[0]["status"] != "unconfirmed"),
            sum(row["status"] == "supported" for row in criteria),
            sum(row["status"] == "related" for row in criteria))
