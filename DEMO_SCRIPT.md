# 2-Minute Demo Script — Review Summarizer

> **Goal:** Plain-English walkthrough (no jargon) showing the problem, live app with PII redaction + sarcasm/implicit-complaint/emerging-theme handling + rating mismatch checks + human approval, and honest 27-case evaluation results.

---

### 0:00 – 0:25 | The Problem
**On screen:** Open `data/sample_reviews.json` and scroll past `REV-004` and `REV-013`.

**Say:**
> "After every course or workshop, faculty get dozens of raw student reviews. Reading them manually takes time, and pasting them straight into an AI tool is risky: students often drop their name, roll number, email, or phone number inside the comment—like right here in `REV-004`—and AI summaries can make up claims without proof. I built a small Review Summarizer that fixes all three problems: it strips personal data first, cites exact review IDs for every takeaway, and refuses to publish until a human approves the draft."

---

### 0:25 – 1:20 | Live Walkthrough (PII Redaction, Citations & Human Approval)
**On screen:** Run `python3 src/app.py` in the terminal.

**Say:**
> "When I run the app on our 18 synthetic reviews, the first thing you see at the top of the draft is the PII audit: **8 personal data items**—2 emails, 2 phone numbers, 2 roll numbers, and 2 names—were redacted *before* summarization ran.
>
> Next, we get a sentiment breakdown, key themes, and prioritized action items. Notice that sarcastic reviews like `REV-008` (*"Oh great, the lab Wi-Fi dropped... 10/10"*) and short-notice deadline shifts like `REV-006` are now classified accurately as `negative` rather than `mixed` or `neutral`, and every theme and action item cites exact review IDs. Out-of-taxonomy reviews cluster into grounded `Emerging Theme` groups, low ratings paired with neutral text trigger a `Rating vs. Text Mismatch` warning, and vague reviews like `REV-010` (`'ok'`) still abstain cleanly.
>
> Most importantly, nothing is published yet. At the bottom, the human approval gate asks me to approve, add a note, drop an item, or reject. I'll press `e` to add a quick coordinator note, then press `a` and enter my name to sign off. Only now does it write `output/published_summary.md` with my approval timestamp."

---

### 1:20 – 2:00 | Evidence of Checking (27-Case Eval & Honest Remaining Failures)
**On screen:** Run `python3 eval/run_eval.py`, then open `eval/results.md` and point to the summary table and `T26` / `T27`.

**Say:**
> "To test reliability instead of just hoping it works, I expanded our automated evaluation to 27 cases covering PII redaction, sentiment, theme citations, hallucination filtering, and the human approval gate. On this enhanced branch, it resolves all four baseline failures—including bare TitleCase names (`T05`), sarcasm (`T10`), emerging themes (`T15`), and implicit deadline complaints (`T20`)—passing **25 out of 27 cases (92.6%)**, including **5 out of 5** on the human approval gate.
>
> And I logged the 2 remaining adversarial failures honestly: in `T26`, an obfuscated lowercase name and spelled-out email (`'r dot kulkarni at example dot edu'`) bypassed our regex/TitleCase guard, and in `T27`, deadpan irony with zero negative or failure keywords (*'waiting for the attendance portal really builds character'*) scored `neutral`. Knowing these exact boundaries is why rating-mismatch alerts and the human approval gate stay essential."
