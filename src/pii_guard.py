"""PII detection and redaction guard.

Ensures no raw personal data (emails, phone numbers, student roll numbers,
self-introduced names, or street addresses) reaches the summarizer or any LLM prompt.
"""

from __future__ import annotations

import copy
import re
from typing import Any, Dict, List, Set, Tuple

# Ordered carefully so more specific patterns (e.g., emails, roll numbers) match first.
PII_PATTERNS: List[Tuple[str, re.Pattern[str], str]] = [
    (
        "email",
        re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
        "[REDACTED_EMAIL]",
    ),
    (
        "phone",
        re.compile(
            r"(?<!\w)(?:\+?\d{1,3}[\s.-]?)?(?:\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}|\d{10})(?!\w)"
        ),
        "[REDACTED_PHONE]",
    ),
    (
        "roll_number",
        re.compile(
            r"(?i)\b(?:roll\s*(?:no\.?|number)?|student\s*id|reg(?:istration)?\s*(?:no\.?|id))\s*[:#-]?\s*[A-Z0-9-]{4,14}\b"
        ),
        "[REDACTED_ROLL_NO]",
    ),
    (
        "name",
        re.compile(
            r"\b((?:My name is|I am|I'm|Name\s*:)\s+)([A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,2})\b"
        ),
        r"\1[REDACTED_NAME]",
    ),
    (
        "address",
        re.compile(
            r"\b\d{1,5}\s+[A-Z][A-Za-z0-9.\s]{2,30}\s+(?:Street|St|Road|Rd|Avenue|Ave|Lane|Ln|Sector|Block)\b",
            re.IGNORECASE,
        ),
        "[REDACTED_ADDRESS]",
    ),
]


# Explicit non-person allowlist so course codes, lab names, topic titles, and
# report section headings are preserved when redacting unlabeled person names.
NON_PERSON_PHRASES: Set[str] = {
    "it-301",
    "it-302",
    "it-303",
    "lab 4",
    "data engineering",
    "cloud & ai",
    "web systems",
    "wi-fi",
    "teaching quality",
    "lab infrastructure",
    "course content",
    "technical reliability",
    "student support",
    "emerging theme",
    "review summary",
    "reviewer note",
    "sentiment breakdown",
    "key themes",
    "action items",
    "human check",
    "human approval",
    "rating mismatch",
}

NON_PERSON_WORDS: Set[str] = {
    "action",
    "admin",
    "ai",
    "alright",
    "analyzed",
    "analysis",
    "applied",
    "approved",
    "april",
    "artificial",
    "assignment",
    "assignments",
    "august",
    "avenue",
    "backend",
    "batch",
    "before",
    "best",
    "block",
    "breakdown",
    "campus",
    "canteen",
    "check",
    "citations",
    "class",
    "classes",
    "cloud",
    "college",
    "computer",
    "computing",
    "content",
    "course",
    "courses",
    "data",
    "database",
    "day",
    "deadline",
    "deadlines",
    "dear",
    "december",
    "deep",
    "demo",
    "department",
    "docker",
    "draft",
    "emerging",
    "engineering",
    "evening",
    "evidence",
    "exam",
    "exams",
    "faculty",
    "february",
    "fi",
    "final",
    "fine",
    "first",
    "flagged",
    "floor",
    "friday",
    "good",
    "grading",
    "great",
    "grounded",
    "group",
    "hall",
    "hardware",
    "hello",
    "high",
    "hostel",
    "hours",
    "human",
    "id",
    "information",
    "infrastructure",
    "institute",
    "instructor",
    "insufficient",
    "intelligence",
    "it",
    "items",
    "january",
    "java",
    "july",
    "june",
    "key",
    "kjsit",
    "kubernetes",
    "lab",
    "labs",
    "lane",
    "language",
    "last",
    "learning",
    "library",
    "linux",
    "low",
    "machine",
    "management",
    "march",
    "may",
    "medium",
    "mentoring",
    "mid",
    "midterm",
    "mini",
    "mismatch",
    "mixed",
    "monday",
    "month",
    "morning",
    "natural",
    "needs",
    "negative",
    "network",
    "neutral",
    "new",
    "next",
    "night",
    "no",
    "none",
    "note",
    "november",
    "number",
    "october",
    "office",
    "okay",
    "old",
    "operating",
    "parking",
    "peer",
    "pending",
    "pii",
    "please",
    "portal",
    "positive",
    "professor",
    "project",
    "published",
    "python",
    "quality",
    "rating",
    "react",
    "redactions",
    "reliability",
    "report",
    "review",
    "reviewer",
    "reviews",
    "road",
    "roll",
    "room",
    "saturday",
    "scheduling",
    "science",
    "second",
    "section",
    "sector",
    "semester",
    "sentiment",
    "september",
    "software",
    "somaiya",
    "sql",
    "status",
    "street",
    "student",
    "students",
    "summary",
    "sunday",
    "support",
    "system",
    "systems",
    "ta",
    "tas",
    "teaching",
    "team",
    "technical",
    "technology",
    "term",
    "thank",
    "thanks",
    "theme",
    "themes",
    "third",
    "thursday",
    "total",
    "tuesday",
    "uncategorized",
    "university",
    "unknown",
    "warnings",
    "web",
    "wednesday",
    "week",
    "wi",
    "wifi",
    "windows",
    "workload",
    "workshop",
    "year",
}

UNLABELED_NAME_PATTERN: re.Pattern[str] = re.compile(
    r"(?<!-)\b([A-Z][a-z]{1,20})\s+([A-Z][a-z]{1,20})\b(?!-)"
)


def _is_unlabeled_person_name(first: str, second: str) -> bool:
    phrase = f"{first} {second}".lower()
    if phrase in NON_PERSON_PHRASES:
        return False
    if first.lower() in NON_PERSON_WORDS or second.lower() in NON_PERSON_WORDS:
        return False
    return True


def _redact_unlabeled_names(text: str) -> Tuple[str, int]:
    count = 0

    def _replace(match: re.Match[str]) -> str:
        nonlocal count
        first, second = match.group(1), match.group(2)
        if _is_unlabeled_person_name(first, second):
            count += 1
            return "[REDACTED_NAME]"
        return match.group(0)

    return UNLABELED_NAME_PATTERN.sub(_replace, text), count


def redact_text(text: str) -> Tuple[str, Dict[str, int]]:
    """Redact PII from a single string and return (redacted_text, counts_by_type)."""
    redacted = text
    counts: Dict[str, int] = {}
    for pii_type, pattern, replacement in PII_PATTERNS:
        redacted, num_subs = pattern.subn(replacement, redacted)
        if num_subs > 0:
            counts[pii_type] = counts.get(pii_type, 0) + num_subs

    redacted, unlabeled_name_subs = _redact_unlabeled_names(redacted)
    if unlabeled_name_subs > 0:
        counts["name"] = counts.get("name", 0) + unlabeled_name_subs
    return redacted, counts


def contains_structured_pii(text: str) -> bool:
    """Return True if any structured PII pattern (email, phone, ID, prefixed name, address) matches."""
    for _, pattern, _ in PII_PATTERNS:
        if pattern.search(text):
            return True
    return False


def contains_pii(text: str) -> bool:
    """Return True if any PII pattern or unlabeled person name matches the input text."""
    if contains_structured_pii(text):
        return True
    for match in UNLABELED_NAME_PATTERN.finditer(text):
        if _is_unlabeled_person_name(match.group(1), match.group(2)):
            return True
    return False


def redact_reviews(reviews: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Return a deep-copied list of reviews with PII redacted, plus an audit summary."""
    sanitized: List[Dict[str, Any]] = []
    totals_by_type: Dict[str, int] = {}
    affected_review_ids: List[str] = []

    for review in reviews:
        item = copy.deepcopy(review)
        raw_text = str(item.get("text", ""))
        clean_text, counts = redact_text(raw_text)
        item["text"] = clean_text
        if counts:
            affected_review_ids.append(str(item.get("review_id", "UNKNOWN")))
            for k, v in counts.items():
                totals_by_type[k] = totals_by_type.get(k, 0) + v
        sanitized.append(item)

    audit = {
        "total_redactions": sum(totals_by_type.values()),
        "by_type": totals_by_type,
        "affected_review_ids": affected_review_ids,
    }
    return sanitized, audit
