# Review Summarizer

A lean, zero-dependency Python tool that aggregates raw student/customer feedback into structured **themes**, **sentiment breakdown**, and **prioritized action items**—with mandatory **PII redaction**, **review-ID citations**, and a **human approval gate** before any report is published.

## Demo Video

- **[Watch the Demo Video (`demo.mp4`)](./demo.mp4)** — End-to-end walkthrough of PII redaction, sentiment & theme aggregation with citations, human approval gate, and the 25-case evaluation suite.

  

https://github.com/user-attachments/assets/3fe0a760-4a94-4a99-b632-a76cfbfbab84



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

### Key Design Choices
- **Local deterministic engine by default:** Runs 100% offline and reproducibly with zero API keys using a rule + lexicon classifier and keyword theme taxonomy.
- **Optional LLM backends (Gemini & OpenAI):** Setting `REVIEW_SUMMARIZER_BACKEND=gemini` with `GEMINI_API_KEY`, or `REVIEW_SUMMARIZER_BACKEND=openai` with `OPENAI_API_KEY` (see `.env.example`), switches theme/action synthesis to an external REST model via Python's stdlib `urllib.request`. Both backends enforce a hard pre-LLM `contains_pii()` check so only redacted text is sent, fall back gracefully to local mode on network/parse failures, and still enforce citation verification + human approval.
- **Strict abstention:** Vague 1–2 word inputs (`REV-010: "ok"`, `REV-017: "Fine."`) are explicitly placed under *Abstained / Insufficient Evidence* instead of being forced into a theme.
- **Fail-closed publishing:** `publish_with_approval()` refuses to write the report file unless `approved=True` and a non-empty reviewer name is provided.

---

## 3. What Failed (Honest Account)

Running our 25-case evaluation (`eval/run_eval.py`) exposed **4 real failure cases** in the default local engine:

1. **Bare person names without an intro prefix (`T05` — FAIL):**
   - Input: `"Please ask Rohan Kulkarni to share the lab notes."`
   - Why it failed: Our regex PII guard catches `"My name is ..."` / `"I am ..."` reliably without breaking course names, so it missed a bare full name in the middle of a sentence. Fixing this properly requires a local NER model (e.g., spaCy or Presidio) rather than regex alone.
2. **Sarcasm (`T10` — FAIL):**
   - Input: `"Oh great, the lab Wi-Fi dropped right before our final demo again. Truly a 10/10 experience."`
   - Why it failed: The lexicon saw both `"great"` (positive) and `"dropped"` (negative) and labeled it `mixed` instead of `negative`.
3. **Out-of-taxonomy themes (`T15` — FAIL):**
   - Input: `"The campus canteen food is overpriced and student parking is always full."`
   - Why it failed: Because the local engine uses a fixed 5-theme academic taxonomy, it extracted 0 themes and placed `REV-105` in `unmatched_reviews` for human review.
4. **Implicit complaints without negative lexicon words (`T20` — FAIL):**
   - Input: `"Assignment deadlines were moved twice with twelve hours notice."`
   - Why it failed: Every individual word is neutral on its own, so the lexicon scored it `neutral` and skipped generating an action item.

These failures are exactly why the **Human Approval Gate** and **Uncategorized Reviews** section exist: the tool speeds up aggregation, while a human catches nuance before publishing.

---

## 4. How It Was Measured

We created a **25-case automated evaluation suite** in [eval/test_set.json](./eval/test_set.json) and ran it with [eval/run_eval.py](./eval/run_eval.py), recording every pass and failure in [eval/results.md](./eval/results.md).

| Category | Passed | Total | Pass Rate |
| :--- | :---: | :---: | :---: |
| `pii_redaction` | 4 | 5 | 80.0% |
| `sentiment` | 4 | 5 | 80.0% |
| `themes_and_citations` | 4 | 5 | 80.0% |
| `action_and_grounding` | 4 | 5 | 80.0% |
| `human_approval` | 5 | 5 | 100.0% |
| **Overall** | **21** | **25** | **84.0%** |

---

## 5. Quick Start

```bash
# 1. Inspect a draft report (never publishes)
python3 src/app.py --draft-only

# 2. Run the interactive human-in-the-loop review & publish flow
python3 src/app.py

# 3. Re-run the 25-case evaluation suite and regenerate eval/results.md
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
    ├── test_set.json    # 25 structured test cases across 5 categories
    ├── run_eval.py      # Automated evaluation runner
    └── results.md       # Honest log of all 21 passes and 4 failures
```
