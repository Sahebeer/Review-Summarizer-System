#!/usr/bin/env python3
"""CLI entrypoint for the Review Summarizer with mandatory Human-in-the-Loop approval.

Workflow:
    Load Reviews -> Redact PII -> Generate Draft -> Human Review/Edit -> Approve or Reject -> Publish
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import sys
from pathlib import Path
from typing import Any, Callable, Dict, Optional

# Ensure local imports work regardless of current working directory.
SRC_DIR = Path(__file__).resolve().parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

try:
    from src.pii_guard import contains_pii, contains_structured_pii
    from src.summarizer import format_report_markdown, summarize_reviews
except ImportError:
    from pii_guard import contains_pii, contains_structured_pii
    from summarizer import format_report_markdown, summarize_reviews

APP_ROOT = SRC_DIR.parent
DEFAULT_INPUT = APP_ROOT / "data" / "sample_reviews.json"
DEFAULT_OUTPUT = APP_ROOT / "output" / "published_summary.md"


def publish_with_approval(
    report: Dict[str, Any],
    output_path: Path,
    approved: bool,
    reviewer_name: str = "",
    executive_note: str = "",
) -> Dict[str, Any]:
    """Enforce the Human-in-the-Loop publication gate.

    Never writes the published report unless `approved` is explicitly True and
    a non-empty `reviewer_name` is provided.
    """
    if not approved or not reviewer_name.strip():
        return {
            "published": False,
            "status": "NOT_PUBLISHED",
            "reason": "Explicit human approval and reviewer name are required before publishing.",
            "output_path": None,
        }

    if contains_pii(executive_note) or contains_structured_pii(reviewer_name):
        return {
            "published": False,
            "status": "BLOCKED_PII_DETECTED",
            "reason": "Refusing to publish: unredacted PII detected in reviewer note or sign-off.",
            "output_path": None,
        }

    draft_markdown = format_report_markdown(report, executive_note=executive_note)
    if contains_pii(draft_markdown):
        return {
            "published": False,
            "status": "BLOCKED_PII_DETECTED",
            "reason": "Refusing to publish: unredacted PII detected in report output.",
            "output_path": None,
        }

    timestamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    markdown = format_report_markdown(
        report,
        executive_note=executive_note,
        approved_by=reviewer_name.strip(),
        approved_at=timestamp,
    )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(markdown, encoding="utf-8")
    return {
        "published": True,
        "status": "PUBLISHED",
        "approved_by": reviewer_name.strip(),
        "approved_at": timestamp,
        "output_path": str(output_path),
    }


def run_interactive_review(
    report: Dict[str, Any],
    output_path: Path,
    input_fn: Callable[[str], str] = input,
    print_fn: Callable[[str], None] = print,
) -> Dict[str, Any]:
    """Display the draft report and require explicit human decision before publishing."""
    executive_note = ""

    try:
        while True:
            print_fn("\n" + "=" * 72)
            print_fn(format_report_markdown(report, executive_note=executive_note))
            print_fn("=" * 72)
            mismatches = report.get("rating_mismatches") or []
            if mismatches:
                flagged_ids = ", ".join(str(m.get("review_id", "")) for m in mismatches)
                print_fn(
                    f"WARNING: {len(mismatches)} rating-vs-text mismatch(es) flagged for human inspection: {flagged_ids}"
                )
            print_fn("HUMAN APPROVAL GATE (Draft will NOT be published without your sign-off)")
            print_fn("Options: [a] Approve & Publish | [e] Add reviewer note | [d] Drop an action item | [r] Reject")

            choice = input_fn("Choose an action (a/e/d/r): ").strip().lower()

            if choice == "e":
                note = input_fn("Enter reviewer note to include in report: ").strip()
                if contains_pii(note):
                    print_fn("Reviewer note contains PII and was rejected. Please remove personal data.")
                    continue
                executive_note = note
                continue

            if choice == "d":
                if not report["action_items"]:
                    print_fn("No action items to remove.")
                    continue
                raw_idx = input_fn(f"Enter action item number to remove (1-{len(report['action_items'])}): ").strip()
                if raw_idx.isdigit():
                    idx = int(raw_idx) - 1
                    if 0 <= idx < len(report["action_items"]):
                        removed = report["action_items"].pop(idx)
                        print_fn(f"Removed action item: {removed['theme']}")
                    else:
                        print_fn("Invalid item number.")
                else:
                    print_fn("Please enter a valid number.")
                continue

            if choice == "a":
                reviewer = input_fn("Enter your name/initials to sign off: ").strip()
                if not reviewer:
                    print_fn("Reviewer name cannot be blank. Approval cancelled.")
                    continue
                result = publish_with_approval(
                    report=report,
                    output_path=output_path,
                    approved=True,
                    reviewer_name=reviewer,
                    executive_note=executive_note,
                )
                if not result.get("published"):
                    print_fn(f"\n[BLOCKED] {result.get('reason', 'Report was not published.')}")
                    return result
                print_fn(f"\n[PUBLISHED] Report approved by {reviewer} and saved to: {result['output_path']}")
                return result

            if choice == "r":
                result = publish_with_approval(report=report, output_path=output_path, approved=False)
                print_fn("\n[REJECTED] Draft discarded. Nothing was published.")
                return result

            print_fn("Invalid choice. Please enter a, e, d, or r.")
    except (EOFError, KeyboardInterrupt):
        print_fn("\n[CANCELLED] Input interrupted. Nothing was published.")
        return publish_with_approval(report=report, output_path=output_path, approved=False)


def main() -> int:
    parser = argparse.ArgumentParser(description="Review Summarizer with PII Redaction, Citations & Human Approval")
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT, help="Path to JSON file of reviews")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT, help="Path for approved Markdown report")
    parser.add_argument("--backend", choices=["local", "openai", "gemini"], default=None, help="Summarization backend")
    parser.add_argument(
        "--draft-only",
        action="store_true",
        help="Print the draft summary without publishing (useful for inspection/CI).",
    )
    args = parser.parse_args()

    if not args.input.exists():
        print(f"Error: Input file not found: {args.input}", file=sys.stderr)
        return 1

    raw_reviews = json.loads(args.input.read_text(encoding="utf-8"))
    report = summarize_reviews(raw_reviews, backend=args.backend)

    if args.draft_only:
        print(format_report_markdown(report))
        print("\n[DRAFT ONLY] Not published. Run without --draft-only to review and approve.")
        return 0

    run_interactive_review(report, args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
