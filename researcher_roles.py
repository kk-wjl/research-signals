"""Find public academic role evidence for a bounded list of ORCID records."""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from functools import lru_cache
import json
import re
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


ROLE_NAMES = {"professor": "Professor", "phd": "PhD student", "masters": "Master’s student"}
ORCID_URL = re.compile(r"https://orcid\.org/(\d{4}-\d{4}-\d{4}-\d{3}[\dX])")
PROFESSOR = re.compile(r"\bprofessor\b|教授", re.I)
PHD = re.compile(r"\b(?:ph\.?\s*d\.?|doctoral|doctorate|doctor of philosophy)\b|博士", re.I)
MASTERS = re.compile(r"\b(?:master(?:['’]s)?|m\.?\s*(?:sc|s|eng|phil|a)\.?)\b|硕士|碩士", re.I)
ENROLLED = re.compile(r"\b(?:student|candidate|doctoral (?:researcher|fellow)|enrolled)\b|(?:博士|[硕碩]士)(?:研究)?生|在[读讀]", re.I)
POSTDOCTORAL = re.compile(r"\bpost[- ]?doc\w*\b|博士后|博士後", re.I)
FORMER = re.compile(r"\b(?:former|retired)\b|退休", re.I)
ORCID_CHECK_LIMIT = 36


def partial_date(value):
    """Use the earliest possible date when an ORCID record gives year/month only."""
    try:
        return date(*(int((value.get(part) or {}).get("value") or fallback)
                      for part, fallback in (("year", None), ("month", 1), ("day", 1))))
    except (AttributeError, ValueError, TypeError):
        return None


def organization_ror(organization):
    identifier = organization.get("disambiguated-organization") or {}
    if (identifier.get("disambiguation-source") or "").upper() != "ROR":
        return None
    value = (identifier.get("disambiguated-organization-identifier") or "").rstrip("/")
    if match := re.fullmatch(r"(?:https?://ror\.org/)?(0[a-z0-9]{8})", value):
        return "https://ror.org/" + match[1]
    return None


def role_evidence(data, kind, role, today, profile):
    matches = []
    for group in data.get("affiliation-group", []):
        for summary in group.get("summaries", []):
            item = summary.get(f"{kind}-summary") or {}
            title = (item.get("role-title") or "").strip()
            start = partial_date(item.get("start-date"))
            raw_end = item.get("end-date")
            end = partial_date(raw_end)
            if not title or not start or start > today or (raw_end and (not end or end <= today)) or FORMER.search(title):
                continue

            if role == "professor":
                valid = kind == "employment" and PROFESSOR.search(title) and not re.search(r"\bassistant to\b", title, re.I)
            else:
                level = PHD if role == "phd" else MASTERS
                explicit_student = ENROLLED.search(title)
                valid = level.search(title) and not POSTDOCTORAL.search(title) and (
                    (kind == "education" and end is not None) or explicit_student
                )
            if valid:
                organization = item.get("organization") or {}
                evidence = {"title": title, "organization": organization.get("name"), "url": profile,
                            "start_date": start.isoformat()}
                if ror := organization_ror(organization):
                    evidence["organization_ror"] = ror
                if country := (organization.get("address") or {}).get("country"):
                    evidence["organization_country"] = country
                matches.append((start, evidence))
    return max(matches, key=lambda match: match[0])[1] if matches else None


@lru_cache(maxsize=384)
def orcid_affiliations(orcid_id, kind, today):
    request = Request(f"https://pub.orcid.org/v3.0/{orcid_id}/{kind}s",
                      headers={"Accept": "application/vnd.orcid+json", "User-Agent": "Research-Signals"})
    try:
        with urlopen(request, timeout=4) as response:
            return json.load(response)
    except HTTPError as error:
        if error.code in (404, 410):
            return {}
        raise


def check_role(person, role, today):
    profile = person.get("orcid_url") or ""
    match = ORCID_URL.fullmatch(profile)
    if not match:
        return None, False
    lookups = ("employment",) if role == "professor" else ("education", "employment")
    unavailable = False
    for kind in lookups:
        try:
            data = orcid_affiliations(match.group(1), kind, today)
        except (URLError, TimeoutError, ValueError):
            unavailable = True
            continue
        evidence = role_evidence(data, kind, role, today, profile)
        if evidence:
            return {**person, "role_evidence": evidence}, False
    return None, unavailable


def doctoral_orcid_shortlist(people, limit=ORCID_CHECK_LIMIT):
    """Keep the strongest candidates and spread the remaining checks across papers."""
    if len(people) <= limit:
        return people
    keep = limit // 2
    lead_counts = Counter(person["papers"][0]["work_id"] for person in people[:keep])
    preferred, deferred = [], []
    for person in people[keep:]:
        lead = person["papers"][0]["work_id"]
        if lead_counts[lead] < 2:
            preferred.append(person)
            lead_counts[lead] += 1
        else:
            deferred.append(person)
    return (people[:keep] + preferred + deferred)[:limit]


def filter_roles(people, role, today, limit, distinct_works=True, *, check_limit=ORCID_CHECK_LIMIT):
    """Check the highest-ranked candidates first, optionally diversifying by lead work."""
    selected, used_works = [], set()
    checked, unavailable = 0, 0
    people = people[:check_limit]
    with ThreadPoolExecutor(max_workers=6) as pool:
        for offset in range(0, len(people), 6):
            results = list(pool.map(lambda person: check_role(person, role, today), people[offset:offset + 6]))
            checked += len(results)
            unavailable += sum(error for _, error in results)
            for person, _ in results:
                if person:
                    lead = person["papers"][0]["work_id"]
                    if not distinct_works or lead not in used_works:
                        used_works.add(lead)
                        selected.append(person)
                        if len(selected) == limit:
                            return selected, {"checked": checked, "unavailable": unavailable}
    return selected, {"checked": checked, "unavailable": unavailable}
