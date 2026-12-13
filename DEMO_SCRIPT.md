# 2-Minute Demo Script — Review Summarizer

> **Goal:** Plain-English walkthrough (no jargon) showing the problem, live app with PII redaction + citations + human approval, and honest 25-case evaluation results.

---

### 0:00 – 0:25 | The Problem
**Run:**
```bash
cd /Users/sahebjotsb/Documents/intern_exercises/review_summerizer && clear
grep -A 5 "REV-004" data/sample_reviews.json
```

**Say:**
> "After every course or workshop, faculty get dozens of raw student reviews. Reading them manually takes time, and pasting them straight into an AI tool is risky: students often drop their name, roll number, email, or phone number inside the comment—like right here in `REV-004`—and AI summaries can make up claims without proof. I built a small Review Summarizer that fixes all three problems: it strips personal data first, cites exact review IDs for every takeaway, and refuses to publish until a human approves the draft."

---

### 0:25 – 1:20 | Live Walkthrough (PII Redaction, Citations & Human Approval)
**Run (when prompted: type `e` to add a quick note -> then type `a` -> enter your name -> Enter):**
```bash
python3 src/app.py
head -n 35 output/published_summary.md
```

**Say:**
> "When I run the app on our 18 synthetic reviews, the first thing you see at the top of the draft is the PII audit: **8 personal data items**—2 emails, 2 phone numbers, 2 roll numbers, and 2 names—were redacted *before* summarization ran.
>
> Next, we get a sentiment breakdown, key themes, and prioritized action items. Notice that every single theme and action item cites exact review IDs—for example, Lab Infrastructure cites `[REV-002, REV-004, REV-008, REV-011]`. And for vague reviews like `REV-010` which just says `'ok'`, the tool explicitly abstains instead of guessing.
>
> Most importantly, nothing is published yet. At the bottom, the human approval gate asks me to approve, add a note, drop an item, or reject. I'll press `e` to add a quick coordinator note, then press `a` and enter my name to sign off. Only now does it write `output/published_summary.md` with my approval timestamp."

---

### 1:20 – 2:00 | Evidence of Checking (25-Case Eval & Honest Failure)
**Run:**
```bash
python3 eval/run_eval.py
head -n 50 eval/results.md
```

**Say:**
> "To test reliability instead of just hoping it works, I built a 25-case automated evaluation covering PII redaction, sentiment, theme citations, hallucination filtering, and the human approval gate. It passes **21 out of 25 cases (84%)**, including **5 out of 5** on the human approval gate.
>
> And I logged the 4 failures honestly. For example, in `T10`, a sarcastic review—*'Oh great, the lab Wi-Fi dropped right before our final demo again. Truly a 10/10 experience'*—tricked our local keyword engine into labeling it `mixed` instead of `negative`. And in `T05`, a bare name without `'My name is'` slipped past our regex redactor. Seeing those real failures clearly shows what works today and why keeping a human in the loop matters."
