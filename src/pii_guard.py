"""PII detection and redaction guard.

Ensures no raw personal data (emails, phone numbers, student roll numbers,
self-introduced names, or street addresses) reaches the summarizer or any LLM prompt.
"""

from __future__ import annotations

import copy
import re
from typing import Any, Dict, List, Tuple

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


def redact_text(text: str) -> Tuple[str, Dict[str, int]]:
    """Redact PII from a single string and return (redacted_text, counts_by_type)."""
    redacted = text
    counts: Dict[str, int] = {}
    for pii_type, pattern, replacement in PII_PATTERNS:
        redacted, num_subs = pattern.subn(replacement, redacted)
        if num_subs > 0:
            counts[pii_type] = counts.get(pii_type, 0) + num_subs
    return redacted, counts


def contains_pii(text: str) -> bool:
    """Return True if any PII pattern matches the input text."""
    for _, pattern, _ in PII_PATTERNS:
        if pattern.search(text):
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
