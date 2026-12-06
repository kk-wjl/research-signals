"""Retrieve recent OpenAlex papers and rank them for tactile robotics goals."""

from calendar import monthrange
from dataclasses import dataclass
from datetime import date
import re

from compare import bm25, encode
from fetch import document_text, unique_works, with_abstract
from fusion import reciprocal_rank_fusion

FIELDS = "id,ids,doi,title,type,publication_year,publication_date,authorships,abstract_inverted_index,primary_location"
HARDWARE = '(robot OR robotic OR robotics OR gripper)'
TOUCH = '(tactile OR visuotactile OR "touch sensing")'
TASKS = {
    "slip detection": (
        r"\b(?:slip(?:ping)?|slippage)\b|滑移|打滑|滑动检测",
        '("slip detection" OR "incipient slip" OR "slip prediction" OR "slip sensing")',
    ),
    "regrasp": (
        r"\b(?:re[- ]?grasp\w*|(?<!pre[- ])grasp (?:recovery|adjustment|correction)|recover\w* from (?:a )?(?:grasp failure|slip))\b|重抓|重新抓|抓取恢复|抓取纠正",
        '(regrasp OR regrasping OR "grasp recovery" OR "grasp adjustment" OR "grasp correction")',
    ),
    "in-hand rotation": (
        r"\bin[- ]hand (?:object )?rotation\b|手内(?:物体)?旋转",
        '("in-hand rotation" OR "object rotation")',
    ),
}
HAND = r"\b(?:hands?|fingertips?|multi[- ]?finger\w*|fingered)\b|灵巧手|机械手|机械指|机器人手|多指"
TOUCH_EVIDENCE = r"\b(?:tactile|visuo[- ]?tactile|haptic|touch)\b|触觉|触感"
ROBOT = r"\b(?:robots?|robotic\w*|grippers?|dexter\w*)\b|机器人|真机|灵巧手|机械手"
REVIEW = re.compile(r"\b(?:review|survey|meta-analysis|editorial|conference report)\b", re.I)
REVIEW_ABSTRACT = re.compile(r"\b(?:this (?:paper|article|work|study|survey|review)|we) (?:survey|review)s?\b", re.I)


@dataclass(frozen=True)
class RoboticsIntent:
    topic: str
    tasks: tuple[str, ...]
    searches: tuple[str, ...]
    rank_text: str


def robotics_intent(goal, planned=""):
    text = f"{goal} {planned}"
    tasks = tuple(task for task, (pattern, _) in TASKS.items() if re.search(pattern, text, re.I))
    if not (re.search(ROBOT, text, re.I) or re.search(HAND, text, re.I)):
        return None
    if not tasks and not re.search(TOUCH_EVIDENCE, text, re.I):
        return None
    topic = "tactile sensing for dexterous robot hands"
    if tasks:
        searches = tuple(f"{TASKS[task][1]} AND {TOUCH} AND {HARDWARE}" for task in tasks)
    else:
        searches = (f'{TOUCH} AND {HARDWARE} AND ("robot hand" OR "dexterous manipulation")',)
    focus = planned.strip()
    if goal.isascii():
        focus = goal
    rank_text = " ".join((topic, *tasks, focus)).strip()
    return RoboticsIntent(topic, tasks, searches, rank_text)


def six_months_before(today):
    year, month = divmod(today.year * 12 + today.month - 7, 12)
    return date(year, month + 1, min(today.day, monthrange(year, month + 1)[1]))


def fetch_candidates(openalex_works, intent, start, end):
    """Take a bounded relevance-ordered sample from each live OpenAlex query."""
    return list(unique_works(
        (work for search in intent.searches for work in fetch_page(openalex_works, search, start, end)),
        start, end,
    ))


def fetch_page(openalex_works, search, start, end, *, page=1, per_page=45):
    return openalex_works({
        "search": search,
        "filter": f"from_publication_date:{start},to_publication_date:{end},is_retracted:false,type:article|preprint|review",
        "page": page,
        "per_page": per_page,
        "select": FIELDS,
    })["results"]


def task_evidence(work, tasks):
    """Count task cues in title/abstract and demote surveys and reports."""
    title = work["title"]
    abstract = work["abstract"]
    text = f"{title}. {abstract}"
    if work.get("type") == "review" or REVIEW.search(title) or REVIEW_ABSTRACT.search(abstract):
        return -1
    if not re.search(TOUCH_EVIDENCE, text, re.I):
        return 0
    task_in_touch_title = re.search(TOUCH_EVIDENCE, title, re.I) and any(
        re.search(TASKS[task][0], title, re.I) for task in tasks
    )
    if not (task_in_touch_title or re.search(ROBOT, text, re.I) or re.search(HAND, text, re.I)):
        return 0
    return sum(bool(re.search(TASKS[task][0], text, re.I)) for task in tasks)


def hybrid_works(works, intent, lexical, vector):
    combined = reciprocal_rank_fusion((lexical, vector))
    ordered = sorted(combined, key=lambda index: (
        -task_evidence(works[index], intent.tasks), -combined[index], works[index]["id"],
    ))
    return [works[index] for index in ordered]


def rank_candidates(works, intent):
    """Use identical title/abstract inputs and corpus for all three search modes."""
    if not works:
        return {name: [] for name in ("bm25", "vector", "hybrid")}
    works = [with_abstract(work) for work in works]
    documents = [document_text(work) for work in works]
    keyword = bm25(documents, [intent.rank_text])[0]
    vectors = encode([*documents, intent.rank_text])
    semantic = vectors[:-1] @ vectors[-1]

    def ordered(scores):
        return sorted(range(len(works)), key=lambda index: (-scores[index], works[index]["id"]))

    lexical = [index for index in ordered(keyword) if keyword[index] > 0]
    vector = ordered(semantic)
    return {
        "bm25": [works[index] for index in lexical],
        "vector": [works[index] for index in vector],
        "hybrid": hybrid_works(works, intent, lexical, vector),
    }
