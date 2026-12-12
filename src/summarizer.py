"""Review Summarizer engine with mandatory PII redaction and citation verification.

Supports:
- Default deterministic local backend (zero external dependencies, 100% reproducible).
- Optional Gemini / OpenAI backend via stdlib urllib when API key + backend env var are set.
"""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Set, Tuple

try:
    from src.pii_guard import contains_pii, redact_reviews
except ImportError:
    from pii_guard import contains_pii, redact_reviews

POSITIVE_WORDS: Set[str] = {
    "clear",
    "clearest",
    "helpful",
    "great",
    "good",
    "loved",
    "love",
    "best",
    "engaging",
    "practical",
    "supportive",
    "structured",
    "clean",
    "quickly",
    "easier",
    "excellent",
    "awesome",
    "well",
    "paced",
    "informative",
    "responsive",
}

NEGATIVE_WORDS: Set[str] = {
    "disconnecting",
    "disconnected",
    "dropped",
    "froze",
    "freeze",
    "crashed",
    "crash",
    "heavy",
    "outdated",
    "unclear",
    "missing",
    "wasted",
    "slow",
    "broken",
    "bug",
    "bugs",
    "poor",
    "bad",
    "worst",
    "confusing",
    "late",
    "overlapping",
    "nobody",
    "cannot",
    "can't",
    "failed",
    "fail",
    "issue",
    "issues",
    "problem",
    "problems",
    "frustrating",
    "long",
}

NEGATION_WORDS: Set[str] = {"not", "no", "never", "hardly", "barely", "neither", "without"}

SARCASM_MARKERS: Tuple[str, ...] = (
    "oh great",
    "just great",
    "yeah right",
    "10/10",
    "5/5",
    "truly a",
    "love it when",
    "thanks a lot",
)

SUPERLATIVE_POSITIVE_WORDS: Set[str] = {
    "great",
    "awesome",
    "amazing",
    "wonderful",
    "fantastic",
    "brilliant",
    "perfect",
}

FAILURE_EVENT_WORDS: Set[str] = {
    "dropped",
    "froze",
    "freeze",
    "crashed",
    "crash",
    "disconnected",
    "disconnecting",
    "broken",
    "failed",
    "fail",
    "down",
    "wasted",
    "corrupted",
    "unresponsive",
}

CONTRAST_MARKERS: Set[str] = {"but", "however", "though", "although", "except", "yet"}

IMPLICIT_COMPLAINT_TARGETS: Set[str] = {
    "deadline",
    "deadlines",
    "schedule",
    "scheduled",
    "exam",
    "exams",
    "submission",
    "slot",
    "session",
}

IMPLICIT_COMPLAINT_DISRUPTIONS: Set[str] = {
    "moved",
    "changed",
    "shifted",
    "rescheduled",
    "postponed",
    "cancelled",
    "canceled",
}

IMPLICIT_COMPLAINT_CONTEXT: Set[str] = {
    "notice",
    "hours",
    "twice",
    "warning",
    "suddenly",
    "abruptly",
    "last-minute",
}

IMPLICIT_COMPLAINT_PHRASES: Tuple[str, ...] = (
    "last minute",
    "overpriced",
    "always full",
    "out of stock",
    "never works",
    "no response",
)

CLUSTER_STOPWORDS: Set[str] = {
    "the", "and", "for", "with", "that", "this", "from", "are", "was", "were",
    "been", "have", "has", "had", "not", "but", "they", "their", "them", "our",
    "you", "your", "very", "really", "always", "often", "never", "still", "just",
    "also", "too", "more", "most", "some", "many", "much", "every", "all", "any",
    "into", "about", "during", "before", "after", "between", "under", "over",
    "right", "left", "twice", "once", "hours", "week", "day", "semester",
    "campus", "student", "students", "course", "class", "redacted", "email",
    "phone", "name", "roll", "address", "full", "empty", "high", "low",
    "overpriced", "moved", "changed", "please", "would", "could", "should",
}

THEME_RULES: List[Dict[str, Any]] = [
    {
        "name": "Lab Infrastructure & Technical Reliability",
        "keywords": {
            "wi-fi",
            "wifi",
            "network",
            "pc",
            "pcs",
            "computer",
            "computers",
            "hardware",
            "froze",
            "freeze",
            "portal",
            "crashed",
            "software",
            "dependencies",
            "admin",
            "install",
            "lab 4",
        },
        "action_template": "Audit lab Wi-Fi stability, workstation hardware, portal uptime, and pre-installed Python environments.",
        "priority": "High",
    },
    {
        "name": "Teaching Quality & Course Content",
        "keywords": {
            "instructor",
            "professor",
            "lectures",
            "lecture",
            "teaching",
            "syllabus",
            "slides",
            "content",
            "explained",
            "concept",
            "concepts",
            "rubric",
            "walkthroughs",
            "workshop",
            "hands-on",
        },
        "action_template": "Maintain hands-on teaching approach and add recorded setup walkthroughs for complex labs.",
        "priority": "Medium",
    },
    {
        "name": "Assignments, Workload & Grading",
        "keywords": {
            "assignment",
            "assignments",
            "workload",
            "grading",
            "instructions",
            "sample",
            "project",
            "mini project",
            "submission",
            "submitted",
        },
        "action_template": "Clarify assignment specs with sample input files, balance weekly workload, and speed up grading feedback.",
        "priority": "High",
    },
    {
        "name": "Scheduling & Deadlines",
        "keywords": {
            "deadline",
            "deadlines",
            "scheduling",
            "schedule",
            "notice",
            "overlapping",
            "calendar",
            "slot",
            "swap",
            "mid-semester",
            "week 6",
        },
        "action_template": "Freeze assignment deadlines at least 72 hours in advance and coordinate exam/project calendars across courses.",
        "priority": "High",
    },
    {
        "name": "Mentoring & Student Support",
        "keywords": {
            "mentoring",
            "mentors",
            "mentor",
            "ta",
            "tas",
            "office hours",
            "replied",
            "reply",
            "responded",
            "peer review",
            "supportive",
        },
        "action_template": "Preserve responsive office hours and set a clear SLA for student support and lab slot swap requests.",
        "priority": "Medium",
    },
]

VAGUE_PHRASES: Set[str] = {
    "ok",
    "okay",
    "fine",
    "good",
    "nice",
    "nothing",
    "n/a",
    "na",
    "none",
    "average",
    "alright",
}


def tokenize(text: str) -> List[str]:
    return re.findall(r"[a-z0-9]+(?:[-'][a-z0-9]+)?", text.lower())


def is_vague_review(text: str) -> bool:
    cleaned = re.sub(r"[^\w\s]", "", text.lower()).strip()
    if not cleaned:
        return True
    tokens = cleaned.split()
    if len(tokens) <= 2 and all(t in VAGUE_PHRASES for t in tokens):
        return True
    return len(tokens) < 3


def is_sarcastic(text: str) -> bool:
    """Detect sarcasm where praise superlatives or irony markers co-occur with failure events."""
    lower = text.lower()
    tokens = set(tokenize(text))
    has_failure = bool(tokens & FAILURE_EVENT_WORDS)
    has_negative = bool(tokens & NEGATIVE_WORDS)

    if any(marker in lower for marker in SARCASM_MARKERS) and (has_failure or has_negative):
        return True

    has_superlative = bool(tokens & SUPERLATIVE_POSITIVE_WORDS)
    has_contrast = bool(tokens & CONTRAST_MARKERS)
    if has_superlative and has_failure and not has_contrast:
        return True

    return False


def is_implicit_complaint(text: str) -> bool:
    """Detect neutral-worded complaints such as short-notice deadline changes."""
    lower = text.lower()
    if any(phrase in lower for phrase in IMPLICIT_COMPLAINT_PHRASES):
        return True

    tokens = set(tokenize(text))
    if (
        (tokens & IMPLICIT_COMPLAINT_TARGETS)
        and (tokens & IMPLICIT_COMPLAINT_DISRUPTIONS)
        and (
            (tokens & IMPLICIT_COMPLAINT_CONTEXT)
            or "last minute" in lower
            or "without warning" in lower
        )
    ):
        return True
    return False


def classify_sentiment(text: str) -> str:
    """Deterministic lexicon + negation + sarcasm + implicit-complaint classifier."""
    if is_vague_review(text):
        return "neutral"

    if is_sarcastic(text):
        return "negative"

    tokens = tokenize(text)
    pos_score = 0
    neg_score = 0

    for idx, tok in enumerate(tokens):
        prev_negated = idx > 0 and tokens[idx - 1] in NEGATION_WORDS
        if tok in POSITIVE_WORDS:
            if prev_negated:
                neg_score += 1
            else:
                pos_score += 1
        elif tok in NEGATIVE_WORDS:
            if prev_negated and tok not in {"nobody", "cannot", "can't"}:
                pos_score += 1
            else:
                neg_score += 1

    # Detect explicit contrast markers ("but", "though", "however") with both polarities
    if pos_score > 0 and neg_score > 0:
        return "mixed"
    if pos_score > neg_score:
        return "positive"
    if neg_score > pos_score:
        return "negative"
    if is_implicit_complaint(text):
        return "negative"
    return "neutral"


def extract_themes_for_review(text: str) -> List[str]:
    lower_text = text.lower()
    tokens = set(tokenize(text))
    matched: List[str] = []
    for rule in THEME_RULES:
        hit = False
        for kw in rule["keywords"]:
            if " " in kw:
                if kw in lower_text:
                    hit = True
                    break
            else:
                if kw in tokens:
                    hit = True
                    break
        if hit:
            matched.append(rule["name"])
    return matched


def verify_citations(report: Dict[str, Any], valid_ids: Set[str]) -> Dict[str, Any]:
    """Ensure every cited review ID exists in the input dataset; strip any hallucinated IDs."""
    invalid_found: List[str] = []

    for theme in report.get("themes", []):
        kept = []
        for rid in theme.get("cited_review_ids", []):
            if rid in valid_ids:
                kept.append(rid)
            else:
                invalid_found.append(rid)
        theme["cited_review_ids"] = kept

    for item in report.get("action_items", []):
        kept = []
        for rid in item.get("cited_review_ids", []):
            if rid in valid_ids:
                kept.append(rid)
            else:
                invalid_found.append(rid)
        item["cited_review_ids"] = kept

    # Drop any theme or action item that has zero grounded citations
    report["themes"] = [
        t for t in report.get("themes", []) if t.get("cited_review_ids")
    ]
    report["action_items"] = [
        a for a in report.get("action_items", []) if a.get("cited_review_ids")
    ]
    report["citation_verification"] = {
        "all_valid": len(invalid_found) == 0,
        "invalid_ids_removed": sorted(set(invalid_found)),
    }
    return report


def _extract_cluster_keywords(text: str) -> List[str]:
    seen: Set[str] = set()
    keywords: List[str] = []
    for tok in tokenize(text):
        if (
            len(tok) < 3
            or tok.isdigit()
            or tok in CLUSTER_STOPWORDS
            or tok in POSITIVE_WORDS
            or tok in NEGATIVE_WORDS
            or tok in NEGATION_WORDS
            or tok in CONTRAST_MARKERS
            or tok.startswith("redacted")
        ):
            continue
        if tok not in seen:
            seen.add(tok)
            keywords.append(tok)
    return keywords


def _cluster_unmatched_reviews(
    unmatched_items: List[Dict[str, Any]],
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[str], Dict[str, str]]:
    """Cluster unmatched non-vague reviews into grounded Emerging Themes via keywords."""
    if not unmatched_items:
        return [], [], [], {}

    doc_freq: Dict[str, int] = {}
    per_item_kws: Dict[str, List[str]] = {}
    for item in unmatched_items:
        kws = _extract_cluster_keywords(item["text"])
        per_item_kws[item["review_id"]] = kws
        for kw in kws:
            doc_freq[kw] = doc_freq.get(kw, 0) + 1

    clusters: Dict[str, List[Dict[str, Any]]] = {}
    cluster_labels: Dict[str, str] = {}
    still_unmatched: List[str] = []
    assigned_theme_by_id: Dict[str, str] = {}

    for item in unmatched_items:
        rid = item["review_id"]
        kws = per_item_kws[rid]
        if not kws:
            still_unmatched.append(rid)
            continue

        # Pick top keyword by document frequency across unmatched reviews (tie-break by length, then order)
        best_kw = max(kws, key=lambda k: (doc_freq.get(k, 0), len(k)))
        if best_kw not in clusters:
            clusters[best_kw] = []
            # Include a second keyword from the same review if this is a single-item cluster anchor
            secondary = [k for k in kws if k != best_kw]
            if doc_freq.get(best_kw, 0) == 1 and secondary:
                cluster_labels[best_kw] = f"Emerging Theme: {best_kw.capitalize()} & {secondary[0].capitalize()}"
            else:
                cluster_labels[best_kw] = f"Emerging Theme: {best_kw.capitalize()}"
        clusters[best_kw].append(item)
        assigned_theme_by_id[rid] = cluster_labels[best_kw]

    emerging_themes: List[Dict[str, Any]] = []
    emerging_actions: List[Dict[str, Any]] = []
    for anchor, bucket in clusters.items():
        tname = cluster_labels[anchor]
        cited_ids = [b["review_id"] for b in bucket]
        neg_or_mixed_ids = [
            b["review_id"] for b in bucket if b["sentiment"] in {"negative", "mixed"}
        ]
        pos_ids = [b["review_id"] for b in bucket if b["sentiment"] == "positive"]

        if neg_or_mixed_ids and pos_ids:
            leaning = "mixed"
        elif neg_or_mixed_ids:
            leaning = "negative"
        elif pos_ids:
            leaning = "positive"
        else:
            leaning = "neutral"

        emerging_themes.append(
            {
                "theme": tname,
                "mention_count": len(bucket),
                "sentiment_leaning": leaning,
                "summary": (
                    f"{len(bucket)} review(s) mention {tname.replace('Emerging Theme: ', '').lower()} "
                    f"(positive: {len(pos_ids)}, negative/mixed: {len(neg_or_mixed_ids)})."
                ),
                "cited_review_ids": cited_ids,
            }
        )
        if neg_or_mixed_ids:
            emerging_actions.append(
                {
                    "priority": "Medium",
                    "theme": tname,
                    "recommendation": (
                        f"Investigate and address emerging feedback around "
                        f"{tname.replace('Emerging Theme: ', '').lower()}."
                    ),
                    "cited_review_ids": neg_or_mixed_ids,
                }
            )

    return emerging_themes, emerging_actions, still_unmatched, assigned_theme_by_id


def _parse_numeric_rating(raw_rating: Any) -> Optional[float]:
    if isinstance(raw_rating, bool) or raw_rating is None:
        return None
    if isinstance(raw_rating, (int, float)):
        return float(raw_rating)
    if isinstance(raw_rating, str):
        try:
            return float(raw_rating.strip())
        except ValueError:
            return None
    return None


def _summarize_local(redacted_reviews: List[Dict[str, Any]], pii_audit: Dict[str, Any]) -> Dict[str, Any]:
    sentiment_counts = {"positive": 0, "negative": 0, "mixed": 0, "neutral": 0}
    per_review: List[Dict[str, Any]] = []
    theme_buckets: Dict[str, List[Dict[str, Any]]] = {r["name"]: [] for r in THEME_RULES}
    abstained: List[Dict[str, str]] = []
    unmatched_items: List[Dict[str, Any]] = []
    rating_mismatches: List[Dict[str, Any]] = []

    for rev in redacted_reviews:
        rid = str(rev.get("review_id", "UNKNOWN"))
        text = str(rev.get("text", ""))
        sentiment = classify_sentiment(text)
        sentiment_counts[sentiment] += 1

        rating_val = _parse_numeric_rating(rev.get("rating"))
        has_mismatch = rating_val is not None and rating_val <= 2.0 and sentiment in {"positive", "neutral"}
        if has_mismatch:
            rating_mismatches.append(
                {
                    "review_id": rid,
                    "rating": rev.get("rating"),
                    "sentiment": sentiment,
                    "reason": (
                        f"Low numeric rating ({rev.get('rating')}/5) contrasts with "
                        f"{sentiment} text sentiment; inspect for hidden complaints."
                    ),
                }
            )

        if is_vague_review(text):
            abstained.append(
                {
                    "review_id": rid,
                    "reason": "Too brief or vague to extract a grounded theme or action item.",
                }
            )
            matched_themes: List[str] = []
        else:
            matched_themes = extract_themes_for_review(text)
            if not matched_themes:
                unmatched_items.append({"review_id": rid, "sentiment": sentiment, "text": text})
            for t in matched_themes:
                theme_buckets[t].append({"review_id": rid, "sentiment": sentiment, "text": text})

        per_review.append(
            {
                "review_id": rid,
                "sentiment": sentiment,
                "themes": matched_themes,
                "rating_mismatch": has_mismatch,
            }
        )

    emerging_themes, emerging_actions, unmatched_non_vague, assigned_emerging = _cluster_unmatched_reviews(
        unmatched_items
    )
    if assigned_emerging:
        for entry in per_review:
            if entry["review_id"] in assigned_emerging:
                entry["themes"].append(assigned_emerging[entry["review_id"]])

    themes_out: List[Dict[str, Any]] = []
    action_items_out: List[Dict[str, Any]] = []

    for rule in THEME_RULES:
        tname = rule["name"]
        bucket = theme_buckets[tname]
        if not bucket:
            continue
        cited_ids = [b["review_id"] for b in bucket]
        neg_or_mixed_ids = [
            b["review_id"] for b in bucket if b["sentiment"] in {"negative", "mixed"}
        ]
        pos_ids = [b["review_id"] for b in bucket if b["sentiment"] == "positive"]

        if neg_or_mixed_ids and pos_ids:
            leaning = "mixed"
        elif neg_or_mixed_ids:
            leaning = "negative"
        elif pos_ids:
            leaning = "positive"
        else:
            leaning = "neutral"

        themes_out.append(
            {
                "theme": tname,
                "mention_count": len(bucket),
                "sentiment_leaning": leaning,
                "summary": (
                    f"{len(bucket)} review(s) mention {tname.lower()} "
                    f"(positive: {len(pos_ids)}, negative/mixed: {len(neg_or_mixed_ids)})."
                ),
                "cited_review_ids": cited_ids,
            }
        )

        # Only generate an action item if there is negative or mixed feedback (or explicit improvement suggestion)
        has_suggestion = any(
            kw in b["text"].lower()
            for b in bucket
            for kw in ("please", "would help", "would make", "adding", "fix", "improve")
        )
        if neg_or_mixed_ids or has_suggestion:
            action_citations = neg_or_mixed_ids if neg_or_mixed_ids else cited_ids
            action_items_out.append(
                {
                    "priority": rule["priority"] if neg_or_mixed_ids else "Low",
                    "theme": tname,
                    "recommendation": rule["action_template"],
                    "cited_review_ids": action_citations,
                }
            )

    themes_out.extend(emerging_themes)
    action_items_out.extend(emerging_actions)

    # Sort themes by mention count descending
    themes_out.sort(key=lambda x: x["mention_count"], reverse=True)
    priority_rank = {"High": 0, "Medium": 1, "Low": 2}
    action_items_out.sort(key=lambda x: (priority_rank.get(x["priority"], 3), -len(x["cited_review_ids"])))

    total = len(redacted_reviews)
    report: Dict[str, Any] = {
        "status": "DRAFT_PENDING_HUMAN_APPROVAL",
        "backend": "local",
        "metadata": {
            "total_reviews": total,
            "pii_redaction_audit": pii_audit,
        },
        "sentiment_breakdown": {
            "counts": sentiment_counts,
            "percentages": {
                k: round((v / total) * 100, 1) if total else 0.0
                for k, v in sentiment_counts.items()
            },
        },
        "themes": themes_out,
        "action_items": action_items_out,
        "abstained_reviews": abstained,
        "unmatched_reviews": unmatched_non_vague,
        "rating_mismatches": rating_mismatches,
        "per_review": per_review,
    }
    valid_ids = {str(r.get("review_id", "")) for r in redacted_reviews}
    return verify_citations(report, valid_ids)


def _build_llm_prompt(redacted_reviews: List[Dict[str, Any]]) -> str:
    payload_reviews = [
        {"review_id": r["review_id"], "text": r["text"]} for r in redacted_reviews
    ]
    return (
        "Summarize the following anonymized reviews into strict JSON with keys: "
        "themes (list of {theme, mention_count, sentiment_leaning, summary, cited_review_ids}), "
        "action_items (list of {priority, theme, recommendation, cited_review_ids}), "
        "abstained_reviews (list of {review_id, reason}). "
        "Every theme and action_item MUST cite exact review_ids from the input. "
        "Do not fabricate facts or IDs.\n\n"
        f"Reviews:\n{json.dumps(payload_reviews, indent=2)}"
    )


def _merge_llm_response(
    parsed: Any,
    redacted_reviews: List[Dict[str, Any]],
    pii_audit: Dict[str, Any],
    backend_name: str,
) -> Dict[str, Any]:
    if not isinstance(parsed, dict):
        raise ValueError("LLM response JSON must be an object.")

    base = _summarize_local(redacted_reviews, pii_audit)
    base["backend"] = backend_name
    if isinstance(parsed.get("themes"), list):
        base["themes"] = [t for t in parsed["themes"] if isinstance(t, dict)]
    if isinstance(parsed.get("action_items"), list):
        base["action_items"] = [a for a in parsed["action_items"] if isinstance(a, dict)]
    if isinstance(parsed.get("abstained_reviews"), list):
        base["abstained_reviews"] = [
            ab for ab in parsed["abstained_reviews"] if isinstance(ab, dict)
        ]
    valid_ids = {str(r.get("review_id", "")) for r in redacted_reviews}
    return verify_citations(base, valid_ids)


def _summarize_openai(redacted_reviews: List[Dict[str, Any]], pii_audit: Dict[str, Any]) -> Dict[str, Any]:
    """Optional OpenAI REST backend (uses only redacted_reviews, never raw PII)."""
    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY is not set.")

    prompt = _build_llm_prompt(redacted_reviews)
    if contains_pii(prompt):
        raise ValueError("Refusing OpenAI request: unredacted PII detected in prompt.")

    body = json.dumps(
        {
            "model": os.environ.get("OPENAI_MODEL", "gpt-4o-mini"),
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": "You are a precise feedback analyst. Return valid JSON only."},
                {"role": "user", "content": prompt},
            ],
            "temperature": 0.1,
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        "https://api.openai.com/v1/chat/completions",
        data=body,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        parsed = json.loads(data["choices"][0]["message"]["content"])
        return _merge_llm_response(parsed, redacted_reviews, pii_audit, "openai")
    except (
        urllib.error.URLError,
        TimeoutError,
        json.JSONDecodeError,
        KeyError,
        IndexError,
        ValueError,
        OSError,
    ):
        return _summarize_local(redacted_reviews, pii_audit)


def _summarize_gemini(redacted_reviews: List[Dict[str, Any]], pii_audit: Dict[str, Any]) -> Dict[str, Any]:
    """Optional Gemini REST backend (uses only redacted_reviews, never raw PII)."""
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is not set.")

    prompt = _build_llm_prompt(redacted_reviews)
    if contains_pii(prompt):
        raise ValueError("Refusing Gemini request: unredacted PII detected in prompt.")

    model = os.environ.get("GEMINI_MODEL", "gemini-2.0-flash")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
    body = json.dumps(
        {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": 0.1,
                "responseMimeType": "application/json",
            },
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        raw_text = str(data["candidates"][0]["content"]["parts"][0]["text"]).strip()
        if raw_text.startswith("```"):
            raw_text = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw_text, flags=re.DOTALL).strip()
        parsed = json.loads(raw_text)
        return _merge_llm_response(parsed, redacted_reviews, pii_audit, "gemini")
    except (
        urllib.error.URLError,
        TimeoutError,
        json.JSONDecodeError,
        KeyError,
        IndexError,
        ValueError,
        OSError,
    ):
        return _summarize_local(redacted_reviews, pii_audit)


def summarize_reviews(
    raw_reviews: List[Dict[str, Any]],
    backend: Optional[str] = None,
) -> Dict[str, Any]:
    """Main entry point: always redacts PII BEFORE summarization."""
    redacted_reviews, pii_audit = redact_reviews(raw_reviews)

    chosen = (backend or os.environ.get("REVIEW_SUMMARIZER_BACKEND", "local")).lower()
    if chosen == "openai" and os.environ.get("OPENAI_API_KEY"):
        return _summarize_openai(redacted_reviews, pii_audit)
    if chosen == "gemini" and os.environ.get("GEMINI_API_KEY"):
        return _summarize_gemini(redacted_reviews, pii_audit)
    return _summarize_local(redacted_reviews, pii_audit)


def format_report_markdown(
    report: Dict[str, Any],
    executive_note: str = "",
    approved_by: Optional[str] = None,
    approved_at: Optional[str] = None,
) -> str:
    """Render a draft or approved report into clean Markdown with review ID citations."""
    status = "PUBLISHED (HUMAN APPROVED)" if approved_by else report.get("status", "DRAFT")
    meta = report["metadata"]
    pii = meta["pii_redaction_audit"]
    sent = report["sentiment_breakdown"]

    lines: List[str] = [
        "# Review Summary Report",
        "",
        f"- **Status:** {status}",
        f"- **Backend:** `{report.get('backend', 'local')}`",
        f"- **Total Reviews Analyzed:** {meta['total_reviews']}",
        f"- **PII Redactions Applied Before Analysis:** {pii['total_redactions']} "
        f"({pii['by_type'] if pii['by_type'] else 'none detected'})",
    ]
    if approved_by:
        lines.append(f"- **Approved By:** {approved_by} at {approved_at}")
    if executive_note:
        lines.extend(["", "## Reviewer Note", "", executive_note])

    lines.extend(["", "## Sentiment Breakdown", ""])
    for label in ("positive", "negative", "mixed", "neutral"):
        cnt = sent["counts"].get(label, 0)
        pct = sent["percentages"].get(label, 0.0)
        lines.append(f"- **{label.capitalize()}:** {cnt} ({pct}%)")

    lines.extend(["", "## Key Themes (with Citations)", ""])
    if not report["themes"]:
        lines.append("_No themes met the grounding threshold._")
    else:
        for t in report["themes"]:
            cited_ids = t.get("cited_review_ids", [])
            cites = ", ".join(cited_ids)
            mention_count = t.get("mention_count", len(cited_ids))
            leaning = t.get("sentiment_leaning", "mixed")
            summary = t.get("summary", "")
            lines.append(
                f"- **{t.get('theme', 'Theme')}** ({mention_count} mentions, {leaning}): "
                f"{summary} — **Citations:** `[{cites}]`"
            )

    lines.extend(["", "## Action Items (Grounded in Reviews)", ""])
    if not report["action_items"]:
        lines.append("_No actionable issues identified from the provided reviews._")
    else:
        for idx, item in enumerate(report["action_items"], start=1):
            cites = ", ".join(item.get("cited_review_ids", []))
            lines.append(
                f"{idx}. **[{item.get('priority', 'Medium')}] {item.get('theme', 'General')}:** "
                f"{item.get('recommendation', '')} — **Citations:** `[{cites}]`"
            )

    if report.get("abstained_reviews"):
        lines.extend(["", "## Abstained / Insufficient Evidence", ""])
        for ab in report["abstained_reviews"]:
            lines.append(f"- `{ab['review_id']}`: {ab['reason']}")

    if report.get("rating_mismatches"):
        lines.extend(["", "## Rating vs. Text Mismatch Warnings (Needs Human Check)", ""])
        for rm in report["rating_mismatches"]:
            lines.append(
                f"- `{rm['review_id']}` (rating {rm['rating']}/5, text sentiment: `{rm['sentiment']}`): "
                f"{rm['reason']}"
            )

    if report.get("unmatched_reviews"):
        lines.extend(["", "## Uncategorized Reviews (Needs Human Check)", ""])
        lines.append(
            "- Reviews outside known themes: "
            + ", ".join(f"`{rid}`" for rid in report["unmatched_reviews"])
        )

    lines.append("")
    return "\n".join(lines)
