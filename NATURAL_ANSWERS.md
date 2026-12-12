# Natural answers: guide and release plan

Answers now read like an experienced loan advisor talking to a colleague, not like a report. The answer comes
first, figures are given in plain words, the answer asks at most two questions, and wording that sounds like an
approval is checked as strictly as a lender band. The facts, the lender rules, the bands and the calculations do
not change. Only the wording and the layout do.

Everything sits behind one switch, `NATURAL_ANSWERS`, which starts `off`. With it off, every prompt, check and
layout is exactly as before.

**Nothing here is in production yet.** The build plan is [NATURAL_ANSWERS_PROMPT.md](NATURAL_ANSWERS_PROMPT.md).
The audit, with the 9 decisions accepted on 2026-12-12, is [NATURAL_ANSWERS_AUDIT.md](NATURAL_ANSWERS_AUDIT.md).

## 1. The switch

| `.env` key | Value | Meaning |
|---|---|---|
| `NATURAL_ANSWERS` | `off` (default) | Old prompts, old layout, old checks. |
| | `admins` | Only answers that an admin asks for use the new style, in New Chat and in Document Chat. Partners see no change. |
| | `on` | Everyone gets the new style. |

The value is read on every answer, so changing `.env` and restarting the app is all it takes. No database change
is involved: answers already saved keep their old layout, and follow-ups still read them.

## 2. What changes when it is on

**New Chat, general questions** ([app/rag/grounding.py](app/rag/grounding.py)): the formatting part of the system
prompt is replaced by `NATURAL_FORMAT`. Rules 1-19 (accuracy, sources, bands) are unchanged. The table and
calculation rules are copied word for word.

**New Chat, customer cases** ([app/rag/profile.py](app/rag/profile.py)): `NATURAL_PROFILE_RULES` replace the 7
fixed sections.
- The answer opens with a short paragraph that gives the conclusion.
- Next comes the **Customer Profile** table. It is kept, because follow-ups, translation and voice read it.
- Then these sections, in order: Eligibility, Lenders to approach, What could hold it up, Before we go further
  (at most two questions), Next step, and Documents to keep ready.
- Banker codes, other details to collect, and lender policy details are folded.
- Figures come from code as plain sentences (`plain_figures`), for example "Indicative maximum loan: about
  ₹42 lakh, about ₹8 lakh below the requested amount". The model is told to use them as given.

**Follow-ups**: updates, what-ifs and lender questions get a short answer, then the profile on record, folded. A new
follow-up, "compare these two" (also "dono", "donhi", "दोनों", "दोन्ही"), gives a side-by-side table of the lenders
named or last shown ([app/rag/followup.py](app/rag/followup.py)).

**"None" and "not known"** ([app/rag/detail_states.py](app/rag/detail_states.py)):
- "No EMI" and "no loans" are kept as *confirmed none*. They count as zero and are never asked again.
- "CIBIL not known" and "property value not known" are kept as *unknown*. They are never assumed, and the answer
  says what was not deducted.
- Hinglish and Marathi forms are understood too. Questions about policy ("what is the minimum CIBIL") are not
  read as case details.

**Document Chat** ([app/rag/doc_chat_answer.py](app/rag/doc_chat_answer.py)):
- It uses the same natural formatting.
- A single figure gets a short answer.
- It never claims to have read a file it did not read.

**Hindi and Marathi** ([app/rag/language.py](app/rag/language.py)): lending terms (EMI, CIBIL, FOIR, LTV, ROI) stay
as they are, and the heading "Customer Profile on record" stays in English so follow-ups can find it.

## 3. The new checks

These run after the answer is written, with no extra model call except the one rewrite that already existed.

| Check | Code | What it catches | What happens |
|---|---|---|---|
| Soft lender claims | [validator.py](app/intelligence/validator.py) | "should get it", "good chance", "worth trying", "loan ho jayega" for a lender whose band says otherwise | Counted as a lender claim. One rewrite, then the line is removed, as with any wrong band. "Worth exploring" is wrong only for a Not eligible lender. |
| Approval claims | [answer_style.py](app/intelligence/answer_style.py) `accuracy()` | "our team reviewed the case", "we confirmed with the RM", "the loan is approved", "guaranteed" | Same handling: one rewrite, then removal. Negated ("not yet approved"), pre-approved offers and property or project approvals are not flagged. |
| Style notes | `style()` | stock openers, repeated sentences, more than two questions, asking for a detail the case already holds, stacked labels | Sent with the rewrite request, never removed. Recorded for Answer quality. |

## 4. Where to see it

- **Admin > Answer quality**: each New Chat answer's trace has `answer_style`, with `style` notes and `claims`,
  from before and after the rewrite. Document Chat answers carry the same in their meta.
- **Sample comparison**: [scripts/natural_answers_sample.py](scripts/natural_answers_sample.py) answers 16 made-up
  conversations (20 messages: English, Hinglish, Marathi in Latin script, Hindi, Marathi) with the switch off and
  on. It writes a side-by-side Markdown file and a score to `var/natural_answers/`.

  ```
  python scripts/natural_answers_sample.py                    # estimate only, no model call
  python scripts/natural_answers_sample.py --run --accept-cost
  python scripts/natural_answers_sample.py --score var/natural_answers/<file>.json   # rescore, no model call
  ```

  The estimate needs a price for the answer model in the `model_prices` table. The local model
  (`gpt-6.2`) has none yet, so the estimate shows `inr: null` until one is added under Prices in the admin Billing
  screen. Document Chat is not in the script, because it needs uploaded files; it is checked in the browser (step 1
  of the release plan).

## 5. Release plan

1. **Local check (before any deploy).**
   - Set `NATURAL_ANSWERS=on` locally.
   - Ask 5-6 real-looking cases in New Chat, including a follow-up, a "compare these two", a "no EMI" and a
     "CIBIL not known". Check one Hindi or Marathi answer.
   - Ask 2-3 Document Chat questions on a bank statement and an ITR. Document Chat is checked in the browser, because
     its layout is drawn by the app.
   - Optional, with cost OK: the sample script, and one golden run with the switch on (about Rs 420 and 1.5 hours;
     only with explicit OK).
2. **Deploy with `NATURAL_ANSWERS=off`.** Nothing changes for anyone. Confirm in Answer quality that traces look as
   before.
3. **`NATURAL_ANSWERS=admins` for about a week.** Admins use it on real cases. Each day, look at the
   `answer_style` notes in Answer quality and at any line the checks removed.
4. **`NATURAL_ANSWERS=on`** once the admin week shows no wrong claims and no lost profile tables.

**Rollback:** set `NATURAL_ANSWERS=off` and restart. Answers given in the new style stay readable, and follow-ups on
them still work, because the profile table and headings are kept.

## 6. Tests

`tests/test_detail_states.py`, `tests/test_answer_style.py`, `tests/test_natural_case.py`,
`tests/test_natural_followups.py`, `tests/test_natural_doc_chat.py` and `tests/test_natural_rollout.py`. None of
them calls a model. The local `.env` has `ACCOUNT_TYPES`, `OTP_AUTH` and `PARTNER_APPROVAL` on, so run the suite
with those three set to `off` (audit F11).
