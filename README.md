# Review Summarizer

A lean, zero-dependency Python tool that aggregates raw student/customer feedback into structured **themes**, **sentiment breakdown**, and **prioritized action items**—with mandatory **PII redaction**, **review-ID citations**, and a **human approval gate** before any report is published.

---

## 1. The Problem

Course coordinators, department heads, and product teams collect dozens to hundreds of free-text feedback responses after every semester or release. Reading them manually is slow and prone to recency bias, while pasting raw reviews directly into a public LLM creates three real risks:

1. **Privacy leaks:** Students often include their names, roll numbers, phone numbers, or email addresses inside free-text comments.
2. **Unverified claims:** Generic AI summaries invent takeaways or exaggerate minor issues without pointing back to which reviews actually said them.
3. **Unchecked publishing:** Auto-publishing a summary directly to faculty or stakeholders risks spreading misclassified complaints (such as sarcasm or misread context).

---

## 2. The Approach

The system uses a strict three-stage pipeline in pure Python 3.9+ (zero external pip installs required):

```text
Raw Reviews (data/sample_reviews.json)
   │
   ▼  1. PII Guard (src/pii_guard.py)
Redacts emails, phone numbers, roll/student IDs, self-introduced names, and addresses
BEFORE any summarization or optional LLM call. Logs redaction counts.
   │
   ▼  2. Grounded Summarizer (src/summarizer.py)
Classifies sentiment, groups themes, drafts action items, abstains on vague reviews
("ok", "Fine."), and runs a citation verifier that strips any non-existent review ID.
   │
   ▼  3. Human Approval Gate (src/app.py)
Displays Draft -> Reviewer can add a note, drop an action item, Reject, or Approve
with name/initials -> Only then publishes output/published_summary.md.
```

### Key Design Choices & Out-of-the-Box Enhancements
- **Local deterministic engine by default:** Runs 100% offline and reproducibly with zero API keys using a rule + lexicon classifier and keyword theme taxonomy.
- **Unlabeled person-name redaction + entity allowlist:** Beyond structured PII (emails, phones, roll IDs, addresses, prefixed names), `src/pii_guard.py` redacts bare TitleCase person names (e.g., `Rohan Kulkarni`) while preserving allowlisted academic/technical entities (`IT-301`, `Lab 4`, `Data Engineering`, `Cloud & AI`, `Web Systems`, `Wi-Fi`, `SQL`, `Python`, `Teaching Quality`, `Lab Infrastructure`).
- **Sarcasm, implicit-complaint & emerging-theme detection:** `src/summarizer.py` flags sarcasm where praise superlatives (`great`, `10/10`) co-occur with failure events (`dropped`, `froze`, `crashed`), detects neutral-worded operational complaints (short-notice deadline shifts), and clusters out-of-taxonomy non-vague reviews into grounded `Emerging Theme: ...` groups.
- **Rating-vs-text mismatch warnings:** Reviews with `rating <= 2` paired with `neutral` or `positive` text are flagged under *Rating vs. Text Mismatch Warnings* and surfaced in the interactive approval prompt so human reviewers inspect hidden complaints before publishing.
- **Optional LLM backends (Gemini & OpenAI):** Setting `REVIEW_SUMMARIZER_BACKEND=gemini` with `GEMINI_API_KEY`, or `REVIEW_SUMMARIZER_BACKEND=openai` with `OPENAI_API_KEY` (see `.env.example`), switches theme/action synthesis to an external REST model via Python's stdlib `urllib.request`. Both backends enforce a hard pre-LLM `contains_pii()` check so only redacted text is sent, fall back gracefully to local mode on network/parse failures, and still enforce citation verification + human approval.
- **Strict abstention:** Vague 1–2 word inputs (`REV-010: "ok"`, `REV-017: "Fine."`) are explicitly placed under *Abstained / Insufficient Evidence* instead of being forced into a theme.
- **Fail-closed publishing:** `publish_with_approval()` refuses to write the report file unless `approved=True`, a non-empty reviewer name is provided, and no unredacted PII is present.

---

## 3. What Failed (Honest Account)

On this `feat/out-of-the-box` branch, the enhancements resolved all 4 baseline failures (`T05` bare TitleCase names, `T10` sarcasm with failure events, `T15` out-of-taxonomy emerging themes, and `T20` implicit deadline-change complaints), raising the score from **21/25 (84.0%)** to **25/27 (92.6%)**.

However, expanding our suite with harder adversarial boundary cases exposed **2 real remaining failure cases** in the zero-dependency local engine:

1. **Obfuscated lowercase names & spelled-out emails (`T26` — FAIL):**
   - Input: `"Reach rohan kulkarni at r dot kulkarni at example dot edu for the lab key."`
   - Why it failed: Our regex and TitleCase heuristic redactor relies on standard email punctuation (`@`, `.`) and capitalized name tokens, so obfuscated `"at"`/`"dot"` emails and all-lowercase names pass through unredacted. Catching adversarial obfuscation reliably requires semantic NER or de-obfuscation normalization.
2. **Deadpan irony without negative or failure keywords (`T27` — FAIL):**
   - Input: `"Spending three hours watching the attendance portal spin really builds character."`
   - Why it failed: Because there are no negative lexicon words, no failure verbs (`dropped`/`froze`/`crashed`), and no explicit sarcasm markers (`oh great`/`10/10`), the deterministic classifier scores it `neutral` instead of `negative`.

These remaining limits are why **Rating vs. Text Mismatch Warnings** and the **Human Approval Gate** stay mandatory before any summary is published.

---

## 4. How It Was Measured

We expanded the automated evaluation suite in [eval/test_set.json](./eval/test_set.json) to **27 cases** and ran it with [eval/run_eval.py](./eval/run_eval.py), recording every pass and failure in [eval/results.md](./eval/results.md).

| Category | Passed | Total | Pass Rate |
| :--- | :---: | :---: | :---: |
| `pii_redaction` | 5 | 6 | 83.3% |
| `sentiment` | 5 | 6 | 83.3% |
| `themes_and_citations` | 5 | 5 | 100.0% |
| `action_and_grounding` | 5 | 5 | 100.0% |
| `human_approval` | 5 | 5 | 100.0% |
| **Overall** | **25** | **27** | **92.6%** |

---

## 5. Quick Start

```bash
# 1. Inspect a draft report (never publishes)
python3 src/app.py --draft-only

# 2. Run the interactive human-in-the-loop review & publish flow
python3 src/app.py

# 3. Re-run the 27-case evaluation suite and regenerate eval/results.md
python3 eval/run_eval.py
```

## Folder Structure

```text
review_summerizer/
├── README.md            # Problem, approach, what failed, how measured
├── DEMO_SCRIPT.md       # 2-minute plain-English screen recording script
├── .env.example         # Optional LLM backend env vars
├── data/
│   └── sample_reviews.json  # 18 synthetic anonymized course/lab reviews
├── src/
│   ├── pii_guard.py     # PII detection & redaction before analysis
│   ├── summarizer.py    # Sentiment, themes, action items & citation verifier
│   └── app.py           # CLI with interactive human approval gate
└── eval/
    ├── test_set.json    # 27 structured test cases across 5 categories
    ├── run_eval.py      # Automated evaluation runner
    └── results.md       # Honest log of all 25 passes and 2 failures
```
