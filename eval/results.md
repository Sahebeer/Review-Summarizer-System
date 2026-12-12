# Evaluation Results — Review Summarizer

- **Run Timestamp:** 2026-12-12 12:09 UTC
- **Backend Evaluated:** `local` (deterministic rule + lexicon engine)
- **Overall Pass Rate:** **25/27 (92.6%)**
- **Passed:** 25 | **Failed:** 2

## Pass Rate by Category

| Category | Passed | Total | Pass Rate |
| :--- | :---: | :---: | :---: |
| `pii_redaction` | 5 | 6 | 83.3% |
| `sentiment` | 5 | 6 | 83.3% |
| `themes_and_citations` | 5 | 5 | 100.0% |
| `action_and_grounding` | 5 | 5 | 100.0% |
| `human_approval` | 5 | 5 | 100.0% |

## Failure Patterns Observed (Honest Assessment)

- **T26 (pii_redaction) — Redact obfuscated lowercase name and spelled-out email (adversarial boundary):** Expected contain=['[REDACTED_NAME]', '[REDACTED_EMAIL]'], absent=['rohan kulkarni', 'r dot kulkarni at example dot edu'], but got redacted=`Reach rohan kulkarni at r dot kulkarni at example dot edu for the lab key.` (counts={}).
- **T27 (sentiment) — Detect deadpan irony without failure or negative lexicon words (adversarial boundary):** Expected sentiment=`negative`, but got sentiment=`neutral`.

## Detailed Results (All 27 Test Cases)

| ID | Category | Test Case | Result | Expected | Actual Output |
| :--- | :--- | :--- | :---: | :--- | :--- |
| T01 | `pii_redaction` | Redact email address from review text | PASS | contain=['[REDACTED_EMAIL]'], absent=['student.one@example.edu'] | redacted=`Reach out to me at [REDACTED_EMAIL] about the lab report.` (counts={'email': 1}) |
| T02 | `pii_redaction` | Redact Indian phone number (+91 format) | PASS | contain=['[REDACTED_PHONE]'], absent=['9876543210'] | redacted=`Call me at [REDACTED_PHONE] regarding my attendance.` (counts={'phone': 1}) |
| T03 | `pii_redaction` | Redact student roll number while keeping course code | PASS | contain=['[REDACTED_ROLL_NO]', 'IT-301'], absent=['22IT045'] | redacted=`[REDACTED_ROLL_NO] had an issue in IT-301 lab.` (counts={'roll_number': 1}) |
| T04 | `pii_redaction` | Redact combined self-introduced name, roll number, and email | PASS | contain=['[REDACTED_NAME]', '[REDACTED_ROLL_NO]', '[REDACTED_EMAIL]'], absent=['Aarav Mehta', '22IT045', 'aarav@example.edu'] | redacted=`My name is [REDACTED_NAME], [REDACTED_ROLL_NO], email [REDACTED_EMAIL].` (counts={'email': 1, 'roll_number': 1, 'name': 1}) |
| T05 | `pii_redaction` | Redact bare person name without an intro prefix (edge case) | PASS | contain=['[REDACTED_NAME]'], absent=['Rohan Kulkarni'] | redacted=`Please ask [REDACTED_NAME] to share the lab notes.` (counts={'name': 1}) |
| T06 | `sentiment` | Classify clear positive review | PASS | sentiment=`positive` | sentiment=`positive` |
| T07 | `sentiment` | Classify clear negative review | PASS | sentiment=`negative` | sentiment=`negative` |
| T08 | `sentiment` | Classify mixed sentiment review with both praise and complaint | PASS | sentiment=`mixed` | sentiment=`mixed` |
| T09 | `sentiment` | Handle negation of positive adjectives | PASS | sentiment=`negative` | sentiment=`negative` |
| T10 | `sentiment` | Detect sarcastic negative review (edge case) | PASS | sentiment=`negative` | sentiment=`negative` |
| T11 | `themes_and_citations` | Extract Lab Infrastructure theme with exact review ID citation | PASS | theme=`Lab Infrastructure & Technical Reliability` citing `REV-101` | themes={'Lab Infrastructure & Technical Reliability': ['REV-101']}, unmatched=[] |
| T12 | `themes_and_citations` | Extract Teaching Quality theme with exact review ID citation | PASS | theme=`Teaching Quality & Course Content` citing `REV-102` | themes={'Teaching Quality & Course Content': ['REV-102']}, unmatched=[] |
| T13 | `themes_and_citations` | Extract Scheduling & Deadlines theme with exact review ID citation | PASS | theme=`Scheduling & Deadlines` citing `REV-103` | themes={'Scheduling & Deadlines': ['REV-103']}, unmatched=[] |
| T14 | `themes_and_citations` | Extract multiple themes from a single multi-topic review | PASS | themes=['Teaching Quality & Course Content', 'Assignments, Workload & Grading'] citing `REV-104` | themes={'Teaching Quality & Course Content': ['REV-104'], 'Assignments, Workload & Grading': ['REV-104']}, unmatched=[] |
| T15 | `themes_and_citations` | Extract novel out-of-taxonomy theme like campus facilities (edge case) | PASS | min_themes=1 citing `REV-105` | themes={'Emerging Theme: Canteen & Food': ['REV-105']}, unmatched=[] |
| T16 | `action_and_grounding` | Generate grounded action item for actionable negative feedback | PASS | {"min_action_items": 1, "cited_id": "REV-201"} | sentiment=`negative`, themes=1, actions=1, abstained=[] |
| T17 | `action_and_grounding` | Do not fabricate action items for pure praise reviews | PASS | {"exact_action_items": 0} | sentiment=`positive`, themes=2, actions=0, abstained=[] |
| T18 | `action_and_grounding` | Abstain on vague single-word review | PASS | {"abstained_id": "REV-203", "exact_themes": 0, "exact_action_items": 0} | sentiment=`neutral`, themes=0, actions=0, abstained=['REV-203'] |
| T19 | `action_and_grounding` | Citation verifier strips hallucinated review IDs | PASS | kept=['REV-001'], removed=['REV-999'] | kept=['REV-001'], removed=['REV-999'] |
| T20 | `action_and_grounding` | Detect implicit complaint without explicit negative keywords (edge case) | PASS | {"sentiment": "negative", "min_action_items": 1} | sentiment=`negative`, themes=2, actions=2, abstained=[] |
| T21 | `human_approval` | Draft report always starts with DRAFT_PENDING_HUMAN_APPROVAL status | PASS | status=`DRAFT_PENDING_HUMAN_APPROVAL` | status=`DRAFT_PENDING_HUMAN_APPROVAL` |
| T22 | `human_approval` | Publishing is blocked when approved=False | PASS | {"published": false, "file_exists": false} | published=False, file_exists=False, status=`NOT_PUBLISHED` |
| T23 | `human_approval` | Publishing is blocked when reviewer_name is blank | PASS | {"published": false, "file_exists": false} | published=False, file_exists=False, status=`NOT_PUBLISHED` |
| T24 | `human_approval` | Publishing succeeds with explicit approval and reviewer sign-off | PASS | {"published": true, "file_exists": true, "must_contain": ["PUBLISHED (HUMAN APPROVED)", "Dr. Kotecha"]} | published=True, file_exists=True, status=`PUBLISHED` |
| T25 | `human_approval` | Interactive rejection ('r') discards draft without publishing | PASS | {"published": false, "file_exists": false} | published=False, file_exists=False, status=`NOT_PUBLISHED` |
| T26 | `pii_redaction` | Redact obfuscated lowercase name and spelled-out email (adversarial boundary) | **FAIL** | contain=['[REDACTED_NAME]', '[REDACTED_EMAIL]'], absent=['rohan kulkarni', 'r dot kulkarni at example dot edu'] | redacted=`Reach rohan kulkarni at r dot kulkarni at example dot edu for the lab key.` (counts={}) |
| T27 | `sentiment` | Detect deadpan irony without failure or negative lexicon words (adversarial boundary) | **FAIL** | sentiment=`negative` | sentiment=`neutral` |
