#!/usr/bin/env python3
"""Automated 25-case evaluation harness for Review Summarizer.

Runs all test cases in eval/test_set.json programmatically and writes an honest
report of both passing and failing outputs to eval/results.md.
"""

from __future__ import annotations

import datetime
import json
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Tuple

EVAL_DIR = Path(__file__).resolve().parent
APP_ROOT = EVAL_DIR.parent
SRC_DIR = APP_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from app import publish_with_approval, run_interactive_review
from pii_guard import redact_text
from summarizer import classify_sentiment, summarize_reviews, verify_citations


def evaluate_case(case: Dict[str, Any]) -> Tuple[bool, str, str]:
    """Run one test case and return (passed, expected_summary, actual_summary)."""
    cat = case["category"]
    inp = case["input"]
    exp = case["expected"]

    if cat == "pii_redaction":
        redacted, counts = redact_text(inp["text"])
        ok_contains = all(tok in redacted for tok in exp.get("must_contain", []))
        ok_absent = all(tok not in redacted for tok in exp.get("must_not_contain", []))
        passed = ok_contains and ok_absent
        exp_str = f"contain={exp.get('must_contain')}, absent={exp.get('must_not_contain')}"
        act_str = f"redacted=`{redacted}` (counts={counts})"
        return passed, exp_str, act_str

    if cat == "sentiment":
        actual = classify_sentiment(inp["text"])
        passed = actual == exp["sentiment"]
        return passed, f"sentiment=`{exp['sentiment']}`", f"sentiment=`{actual}`"

    if cat == "themes_and_citations":
        report = summarize_reviews(inp["reviews"], backend="local")
        theme_map = {t["theme"]: t["cited_review_ids"] for t in report["themes"]}
        if "theme" in exp:
            tname = exp["theme"]
            passed = tname in theme_map and exp["cited_id"] in theme_map[tname]
            exp_str = f"theme=`{tname}` citing `{exp['cited_id']}`"
        elif "themes" in exp:
            passed = all(
                t in theme_map and exp["cited_id"] in theme_map[t] for t in exp["themes"]
            )
            exp_str = f"themes={exp['themes']} citing `{exp['cited_id']}`"
        else:
            passed = len(report["themes"]) >= exp.get("min_themes", 1) and any(
                exp["cited_id"] in t["cited_review_ids"] for t in report["themes"]
            )
            exp_str = f"min_themes={exp.get('min_themes', 1)} citing `{exp['cited_id']}`"
        act_str = f"themes={theme_map}, unmatched={report['unmatched_reviews']}"
        return passed, exp_str, act_str

    if cat == "action_and_grounding":
        if "valid_ids" in inp:
            mock_report = {
                "themes": [{"theme": "T", "cited_review_ids": list(inp["cited_ids"])}],
                "action_items": [{"theme": "T", "cited_review_ids": list(inp["cited_ids"])}],
            }
            verified = verify_citations(mock_report, set(inp["valid_ids"]))
            kept = verified["action_items"][0]["cited_review_ids"]
            removed = verified["citation_verification"]["invalid_ids_removed"]
            passed = kept == exp["kept_ids"] and removed == exp["removed_ids"]
            return (
                passed,
                f"kept={exp['kept_ids']}, removed={exp['removed_ids']}",
                f"kept={kept}, removed={removed}",
            )

        report = summarize_reviews(inp["reviews"], backend="local")
        actions = report["action_items"]
        abstained_ids = [a["review_id"] for a in report["abstained_reviews"]]
        checks = []
        if "min_action_items" in exp:
            checks.append(len(actions) >= exp["min_action_items"])
        if "exact_action_items" in exp:
            checks.append(len(actions) == exp["exact_action_items"])
        if "exact_themes" in exp:
            checks.append(len(report["themes"]) == exp["exact_themes"])
        if "cited_id" in exp:
            checks.append(any(exp["cited_id"] in a["cited_review_ids"] for a in actions))
        if "abstained_id" in exp:
            checks.append(exp["abstained_id"] in abstained_ids)
        if "sentiment" in exp:
            per_rev_sent = report["per_review"][0]["sentiment"]
            checks.append(per_rev_sent == exp["sentiment"])
        passed = all(checks)
        act_sent = report["per_review"][0]["sentiment"] if report["per_review"] else None
        act_str = (
            f"sentiment=`{act_sent}`, themes={len(report['themes'])}, "
            f"actions={len(actions)}, abstained={abstained_ids}"
        )
        return passed, json.dumps(exp), act_str

    if cat == "human_approval":
        if "reviews" in inp:
            report = summarize_reviews(inp["reviews"], backend="local")
            passed = report["status"] == exp["status"]
            return passed, f"status=`{exp['status']}`", f"status=`{report['status']}`"

        sample_report = summarize_reviews(
            [{"review_id": "REV-301", "text": "Lab Wi-Fi keeps disconnecting during practicals."}],
            backend="local",
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            out_path = Path(tmpdir) / "published.md"
            if "responses" in inp:
                answers = iter(inp["responses"])
                res = run_interactive_review(
                    sample_report,
                    out_path,
                    input_fn=lambda _: next(answers),
                    print_fn=lambda _: None,
                )
            else:
                res = publish_with_approval(
                    sample_report,
                    out_path,
                    approved=inp["approved"],
                    reviewer_name=inp["reviewer_name"],
                )
            file_exists = out_path.exists()
            content = out_path.read_text(encoding="utf-8") if file_exists else ""
            checks = [
                res["published"] == exp["published"],
                file_exists == exp["file_exists"],
            ]
            for token in exp.get("must_contain", []):
                checks.append(token in content)
            passed = all(checks)
            return (
                passed,
                json.dumps(exp),
                f"published={res['published']}, file_exists={file_exists}, status=`{res['status']}`",
            )

    raise ValueError(f"Unknown category: {cat}")


def main() -> int:
    test_set_path = EVAL_DIR / "test_set.json"
    results_path = EVAL_DIR / "results.md"

    cases = json.loads(test_set_path.read_text(encoding="utf-8"))
    rows: List[Dict[str, Any]] = []
    by_category: Dict[str, Dict[str, int]] = {}

    for case in cases:
        passed, exp_str, act_str = evaluate_case(case)
        rows.append(
            {
                "id": case["id"],
                "category": case["category"],
                "description": case["description"],
                "passed": passed,
                "expected": exp_str,
                "actual": act_str,
            }
        )
        cat_stats = by_category.setdefault(case["category"], {"passed": 0, "total": 0})
        cat_stats["total"] += 1
        if passed:
            cat_stats["passed"] += 1

    total = len(rows)
    passed_count = sum(1 for r in rows if r["passed"])
    failed_rows = [r for r in rows if not r["passed"]]
    pass_rate = round((passed_count / total) * 100, 1) if total else 0.0
    run_ts = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    md: List[str] = [
        "# Evaluation Results — Review Summarizer",
        "",
        f"- **Run Timestamp:** {run_ts}",
        "- **Backend Evaluated:** `local` (deterministic rule + lexicon engine)",
        f"- **Overall Pass Rate:** **{passed_count}/{total} ({pass_rate}%)**",
        f"- **Passed:** {passed_count} | **Failed:** {len(failed_rows)}",
        "",
        "## Pass Rate by Category",
        "",
        "| Category | Passed | Total | Pass Rate |",
        "| :--- | :---: | :---: | :---: |",
    ]
    for cat, stats in by_category.items():
        pct = round((stats["passed"] / stats["total"]) * 100, 1)
        md.append(f"| `{cat}` | {stats['passed']} | {stats['total']} | {pct}% |")

    md.extend(
        [
            "",
            "## Failure Patterns Observed (Honest Assessment)",
            "",
        ]
    )
    if not failed_rows:
        md.append("- No failures recorded in this run.")
    else:
        for fr in failed_rows:
            md.append(
                f"- **{fr['id']} ({fr['category']}) — {fr['description']}:** "
                f"Expected {fr['expected']}, but got {fr['actual']}."
            )

    md.extend(
        [
            "",
            "## Detailed Results (All 25 Test Cases)",
            "",
            "| ID | Category | Test Case | Result | Expected | Actual Output |",
            "| :--- | :--- | :--- | :---: | :--- | :--- |",
        ]
    )
    for r in rows:
        badge = "PASS" if r["passed"] else "**FAIL**"
        exp_clean = r["expected"].replace("|", "\\|")
        act_clean = r["actual"].replace("|", "\\|")
        md.append(
            f"| {r['id']} | `{r['category']}` | {r['description']} | {badge} | {exp_clean} | {act_clean} |"
        )

    md.append("")
    results_path.write_text("\n".join(md), encoding="utf-8")

    print(f"Evaluated {total} test cases: {passed_count}/{total} passed ({pass_rate}%).")
    if failed_rows:
        print("Failed cases:", ", ".join(r["id"] for r in failed_rows))
    print(f"Full results written to: {results_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
