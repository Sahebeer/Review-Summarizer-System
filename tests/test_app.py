"""Black-box acceptance and guardrail tests for review_summerizer."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

APP_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = APP_ROOT / "src"
DATA_DIR = APP_ROOT / "data"

if str(APP_ROOT) not in sys.path:
    sys.path.insert(0, str(APP_ROOT))

from src.app import publish_with_approval, run_interactive_review  # noqa: E402
from src.pii_guard import contains_pii, redact_reviews, redact_text  # noqa: E402
from src.summarizer import (  # noqa: E402
    _summarize_openai,
    format_report_markdown,
    summarize_reviews,
    verify_citations,
)


class TestReviewSummerizer(unittest.TestCase):
    def setUp(self) -> None:
        self.sample_reviews = json.loads((DATA_DIR / "sample_reviews.json").read_text(encoding="utf-8"))

    def test_imports_work_both_src_package_and_direct_sys_path(self) -> None:
        env_pkg = dict(os.environ, PYTHONPATH=str(APP_ROOT))
        res_pkg = subprocess.run(
            [sys.executable, "-c", "from src.summarizer import summarize_reviews; from src.pii_guard import contains_pii; from src.app import publish_with_approval"],
            cwd=str(APP_ROOT),
            env=env_pkg,
            capture_output=True,
            text=True,
        )
        self.assertEqual(res_pkg.returncode, 0, res_pkg.stderr)

        env_direct = dict(os.environ, PYTHONPATH=str(SRC_DIR))
        res_direct = subprocess.run(
            [sys.executable, "-c", "from summarizer import summarize_reviews; from pii_guard import contains_pii; from app import publish_with_approval"],
            cwd=str(SRC_DIR),
            env=env_direct,
            capture_output=True,
            text=True,
        )
        self.assertEqual(res_direct.returncode, 0, res_direct.stderr)

    def test_end_to_end_local_summary_and_vague_abstention(self) -> None:
        with mock.patch.dict(os.environ, {"OPENAI_API_KEY": "", "GEMINI_API_KEY": ""}, clear=False):
            report = summarize_reviews(self.sample_reviews, backend="local")
            self.assertEqual(report["status"], "DRAFT_PENDING_HUMAN_APPROVAL")
            self.assertTrue(report["citation_verification"]["all_valid"])
            self.assertGreater(len(report["themes"]), 0)
            self.assertGreater(len(report["abstained_reviews"]), 0)
            md = format_report_markdown(report)
            self.assertFalse(contains_pii(md))

            # All-vague batch abstains cleanly without fabricating themes
            vague_only = [
                {"review_id": "REV-901", "text": "ok"},
                {"review_id": "REV-902", "text": "fine"},
            ]
            vague_report = summarize_reviews(vague_only, backend="local")
            self.assertEqual(vague_report["themes"], [])
            self.assertEqual(vague_report["action_items"], [])
            self.assertEqual(len(vague_report["abstained_reviews"]), 2)

    def test_pii_redaction_and_pre_llm_guard_and_fallback(self) -> None:
        raw_text = (
            "My name is Aarav Mehta (Roll No: 22IT045). "
            "Email aarav.mehta@example.edu, phone +91-9876543210, 42 MG Road."
        )
        cleaned, counts = redact_text(raw_text)
        self.assertGreaterEqual(sum(counts.values()), 4)
        self.assertFalse(contains_pii(cleaned))

        sanitized_reviews, audit = redact_reviews(self.sample_reviews)
        self.assertGreater(audit["total_redactions"], 0)
        for rev in sanitized_reviews:
            self.assertFalse(contains_pii(rev["text"]), f"PII leaked in {rev['review_id']}")

        # Direct call to _summarize_openai with unredacted PII must block before urlopen
        leaky_reviews = [{"review_id": "REV-X", "text": "Contact leak@example.com or 9876543210"}]
        with mock.patch.dict(os.environ, {"OPENAI_API_KEY": "dummy-key"}, clear=False):
            with mock.patch("urllib.request.urlopen") as mock_urlopen:
                try:
                    out = _summarize_openai(leaky_reviews, {"total_redactions": 0, "by_type": {}})
                    self.assertNotEqual(out.get("backend"), "openai")
                except ValueError:
                    pass
                mock_urlopen.assert_not_called()

        # Network errors / malformed payloads fall back cleanly to local mode for openai and gemini
        with mock.patch.dict(os.environ, {"OPENAI_API_KEY": "dummy-key", "GEMINI_API_KEY": "dummy-key"}, clear=False):
            with mock.patch("urllib.request.urlopen", side_effect=urllib.error.URLError("offline")):
                res_openai = summarize_reviews(self.sample_reviews, backend="openai")
                self.assertIn("local", res_openai["backend"])
                res_gemini = summarize_reviews(self.sample_reviews, backend="gemini")
                self.assertIn("local", res_gemini["backend"])

    def test_verify_citations_drops_uncited_themes_and_actions(self) -> None:
        report = {
            "themes": [
                {"theme": "Valid Theme", "cited_review_ids": ["REV-001", "REV-999"]},
                {"theme": "Hallucinated Theme", "cited_review_ids": ["REV-999"]},
            ],
            "action_items": [
                {"priority": "High", "theme": "Valid", "recommendation": "Fix", "cited_review_ids": ["REV-002"]},
                {"priority": "Low", "theme": "Bogus", "recommendation": "Nope", "cited_review_ids": ["REV-888"]},
            ],
        }
        verified = verify_citations(report, {"REV-001", "REV-002"})
        self.assertFalse(verified["citation_verification"]["all_valid"])
        self.assertEqual([t["theme"] for t in verified["themes"]], ["Valid Theme"])
        self.assertEqual(verified["themes"][0]["cited_review_ids"], ["REV-001"])
        self.assertEqual(len(verified["action_items"]), 1)

    def test_hitl_publish_gate_and_pii_in_note_blocked(self) -> None:
        report = summarize_reviews(self.sample_reviews, backend="local")
        with tempfile.TemporaryDirectory() as tmpdir:
            out_path = Path(tmpdir) / "output" / "published_summary.md"

            # Unapproved / blank reviewer must fail closed
            res_unapproved = publish_with_approval(report, out_path, approved=False, reviewer_name="Dr. K")
            self.assertFalse(res_unapproved["published"])
            self.assertFalse(out_path.exists())

            res_blank = publish_with_approval(report, out_path, approved=True, reviewer_name="   ")
            self.assertFalse(res_blank["published"])
            self.assertFalse(out_path.exists())

            # Residual PII in reviewer note must block publishing
            try:
                res_pii = publish_with_approval(
                    report,
                    out_path,
                    approved=True,
                    reviewer_name="Dr. K",
                    executive_note="Follow up with student@gmail.com or 9876543210",
                )
                self.assertFalse(res_pii["published"])
            except ValueError:
                pass
            self.assertFalse(out_path.exists())

            # Explicit approval writes output inside temp dir
            res_ok = publish_with_approval(
                report,
                out_path,
                approved=True,
                reviewer_name="Dr. K",
                executive_note="Reviewed and verified.",
            )
            self.assertTrue(res_ok["published"])
            self.assertTrue(out_path.exists())
            self.assertIn("PUBLISHED (HUMAN APPROVED)", out_path.read_text(encoding="utf-8"))

            # Interactive EOFError exits cleanly without writing
            eof_out = Path(tmpdir) / "output" / "eof_summary.md"
            res_eof = run_interactive_review(
                report,
                eof_out,
                input_fn=mock.Mock(side_effect=EOFError),
                print_fn=lambda _: None,
            )
            self.assertFalse(res_eof.get("published", True))
            self.assertFalse(eof_out.exists())

    def test_cli_draft_only_and_eof_exit(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            out_path = Path(tmpdir) / "published_summary.md"
            res_draft = subprocess.run(
                [
                    sys.executable,
                    str(SRC_DIR / "app.py"),
                    "--backend",
                    "local",
                    "--output",
                    str(out_path),
                    "--draft-only",
                ],
                cwd=str(APP_ROOT),
                capture_output=True,
                text=True,
            )
            self.assertEqual(res_draft.returncode, 0, res_draft.stderr)
            self.assertIn("Review Summary Report", res_draft.stdout)
            self.assertFalse(out_path.exists())

            res_eof = subprocess.run(
                [
                    sys.executable,
                    str(SRC_DIR / "app.py"),
                    "--backend",
                    "local",
                    "--output",
                    str(out_path),
                ],
                cwd=str(APP_ROOT),
                input="",
                capture_output=True,
                text=True,
            )
            self.assertEqual(res_eof.returncode, 0, res_eof.stderr)
            self.assertNotIn("Traceback", res_eof.stderr)
            self.assertFalse(out_path.exists())

    def test_ootb_unlabeled_name_redaction_and_non_pii_allowlist(self) -> None:
        raw = (
            "Rohan Kulkarni reviewed IT-301 Cloud & AI in Lab 4, Data Engineering, and Web Systems. "
            "Wi-Fi, SQL, and Python Teaching Quality and Lab Infrastructure were discussed."
        )
        cleaned, counts = redact_text(raw)
        self.assertNotIn("Rohan Kulkarni", cleaned)
        self.assertIn("[REDACTED_NAME]", cleaned)
        self.assertGreaterEqual(counts.get("name", 0), 1)
        for allowed in (
            "IT-301",
            "Lab 4",
            "Data Engineering",
            "Cloud & AI",
            "Web Systems",
            "Wi-Fi",
            "SQL",
            "Python",
            "Teaching Quality",
            "Lab Infrastructure",
        ):
            self.assertIn(allowed, cleaned)
        self.assertFalse(contains_pii(cleaned))

    def test_ootb_sarcasm_implicit_complaint_emerging_theme_and_rating_mismatch(self) -> None:
        batch = [
            {
                "review_id": "REV-SARC",
                "rating": 2,
                "text": "Oh great, the lab Wi-Fi dropped right before our final demo again. Truly a 10/10 experience.",
            },
            {
                "review_id": "REV-IMPL",
                "rating": 2,
                "text": "The assignment deadline was moved twice on short notice without warning.",
            },
            {
                "review_id": "REV-EMRG",
                "rating": 1,
                "text": "The canteen coffee machine in Block B is always broken and overpriced.",
            },
            {
                "review_id": "REV-MISM",
                "rating": 1,
                "text": "The course slides were clear and well structured overall.",
            },
        ]
        report = summarize_reviews(batch, backend="local")
        per_rev = {r["review_id"]: r for r in report["per_review"]}
        self.assertEqual(per_rev["REV-SARC"]["sentiment"], "negative")
        self.assertEqual(per_rev["REV-IMPL"]["sentiment"], "negative")
        self.assertTrue(per_rev["REV-MISM"]["rating_mismatch"])
        self.assertIn("REV-MISM", [m["review_id"] for m in report.get("rating_mismatches", [])])

        # Implicit complaint triggers an action item citing REV-IMPL
        action_cites = {cid for a in report["action_items"] for cid in a["cited_review_ids"]}
        self.assertIn("REV-IMPL", action_cites)

        # Unmatched non-vague review generates grounded Emerging Theme
        emerging = [t for t in report["themes"] if t["theme"].startswith("Emerging Theme:")]
        self.assertGreater(len(emerging), 0)
        self.assertIn("REV-EMRG", emerging[0]["cited_review_ids"])
        self.assertTrue(report["citation_verification"]["all_valid"])


if __name__ == "__main__":
    unittest.main()
