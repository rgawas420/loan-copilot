# Answer accuracy: Stage 0 audit

Date: 2026-12-14, branch `byok` at 81857ca (same code as production). Scope: New Chat (knowledge-base answers,
customer cases, follow-ups) and Document Chat. Plan: [ACCURACY_PROMPT.md](ACCURACY_PROMPT.md).

Evidence used: the code; the local `audit.db` (1,142 traces from 2026-10-07 to 2026-12-14, of which 381 are chat
and 700 are golden evaluations); golden runs 22–27. **Not used yet: production's answer log and traces.** Reading
them needs the owner's OK (decision D1), and the numbers in section 3 should be refreshed from them before any
target is fixed.

## 1. What the pipeline already does (keep it)

| Step | Where | What it guards against |
|---|---|---|
| Routing: small talk, checklist, insurance and web questions, ambiguous questions asked back | `chat.stream`, `evidence_router` | Searching the KB for questions it cannot answer |
| Case memory and follow-up router | `case_memory`, `followup` | Losing or mixing up the customer's details between turns |
| Hybrid search (vector + BM25 + exact terms), rank fusion, reranker, ACTIVE-version filter, source authority, older-edition marking, one wider second pass | `retrieval.py` | Missing or stale passages |
| Evidence check before the model is called: no passage over the threshold → "not found" without the model | `retrieval.validate` | Answers invented from nothing |
| App-written answers for lookups, bankers, calculations, structured facts | `lookup`, `bankers`, `typed_calc`, `policy_facts` | The model retyping a phone number, code or figure |
| Numbered `[S#]` passages and citation checks | `grounding.py` | Uncited or wrongly cited claims |
| Figure and contact check, then one rewrite (kept only if it has fewer problems) | `grounding.verify_figures`, `chat._correct` | Figures not in the sources |
| Live claim check (fast model judges every claim), one rewrite, partner-facing confidence | `live_check.py` (on by default) | Statements not in the sources |
| Lender validator: status vs the rules' band, value vs that lender's values | `intelligence/validator.py` (AI_ENGINE=on) | A claim better than the rules allow |
| App tables re-anchored after every rewrite | `Prepared.anchored` | The model changing the profile or bankers table |

Most of a standard "agentic RAG accuracy" checklist is already built. More layers would add cost and latency
without a measured gain. The weak point is measurement: we can't see where answers go wrong on real traffic.

## 2. Findings

### F1. The golden suite covers a small part of what partners ask (high)

The 49 knowledge-base cases (`evals/rag_golden_seed.yaml`) are 17 RM lookups, 9 codes and payouts, 7 policy
facts, 1 pincode check, 3 made-up-lender "not found" cases, 4 customer profiles and 8 web facts. None covers:

- eligibility reasoning and lender choice for a full case (the main use);
- comparing lenders ("Compare both", "Why not HDFC?") or any follow-up chain;
- Hindi, Marathi or Hinglish questions;
- calculations (EMI, FOIR, BT savings) inside an answer;
- correct refusals: out-of-scope questions, and lenders the KB does not cover;
- Document Chat (its golden file tests the formulas, not the answers).

The last full run (27, 43/49) was on 2026-11-06. Natural answers, lender rules, knowledge gaps, the checklist and
report patterns have shipped since then and have never been through a golden run. The 86 cases in
`evals/golden_candidates.yaml` have never been reviewed or loaded.

### F2. There is no accuracy number per failure type (high)

A golden run gives one PASS/FAIL per case from one judge. It cannot tell whether a failure came from retrieval
(the right passage was never found), generation (it was found but misread), the judge, or a stale expected value.
Run 25 showed what that costs: 6 of its failures were the judge being too strict on correct answers, and 2 were
expected values that were out of date. The judge (gpt-5-mini in run 27) has never been checked against
human-graded answers.

### F3. "Not found" is frequent, and there is no record of whether it was right (high)

In local chat traces, 88 of 381 answers (23%) were "not found". Much of that is test traffic, but it falls into
four kinds that need different fixes:

| Kind | Examples from the traces | Right outcome |
|---|---|---|
| The KB lacks the lender | SBI home loan policy and rate, Tata Capital | Correct refusal; a knowledge-gap entry (exists) |
| The KB has it, retrieval missed it | "Maximum tenure for the surrogate business loan" (known ranking miss) | A retrieval fix |
| General question, no policy needed | "What is home loan", "compare SBI and HDFC" | Decision D3 |
| Follow-up read without its context | "Why not the other lenders?", "other than above bank" | Router fix (partly done since October) |

The kinds can't be told apart today, so the "not found" rate can't be driven down safely. Without the split,
lowering the threshold would also turn correct refusals into guesses.

### F4. A figure from one lender's passage can pass as another lender's (high)

`grounding.verify_figures` accepts any figure that appears anywhere in the retrieved passages. When the passages
cover several lenders, "HDFC: max loan ₹5 crore" passes if ₹5 crore belongs to ICICI. The lender validator closes
this only for rate, LTV, FOIR and tenure, only in sentences or rows that name one lender, and only with
AI_ENGINE=on. Max loan amount, minimum CIBIL, minimum income, processing fee, age limits and payout aren't tied to
any lender. In lending this is the most damaging error type: the figure looks sourced and checks out.

### F5. Consistency is not measured (medium)

Answers use a reasoning model (gpt-6.2-astra), which accepts no temperature, so the same question can get
different wording and, in theory, different facts. App-written tables keep lookups stable, but nothing checks
whether two runs of the same case give the same lenders, the same eligibility and the same figures.

### F6. The live claim check can fail quietly (medium, to confirm on production)

When the claim check errors (rate limit, timeout), the answer is shown with "could not be checked this time" at
medium confidence. How often this happens in production is unknown. If it is frequent, the final check is often
not running.

### F7. Prompt rules have built up (low, to confirm)

The answer prompt is at grounded-v19, with natural-answer, report-pattern, checklist and AI-rule instructions
layered on top. A long prompt with many rules makes a model follow each one less reliably. This is a hypothesis to
test with the golden suite, not a finding yet.

### F8. The figure check flags durations, which forces a needless rewrite (high, from production)

Production, 2026-10-22 to 2026-12-12: 107 of 344 model-written answers (31%) failed the first figure/citation
check and were rewritten, and 104 of those were triggered by "unsupported figures". Masked shapes of the flagged
items (letters → a, digits → 9): `99-aaaaa` 43, `9aaaaa` 33, `9` 27, `99` 20, `9-aaaa` 7; amounts and percents
only 26. Reproduced locally: with "last 12 months" and "3 years" in the source, the answer's "12-month bank
statement" and "3-year ITRs" are both flagged, because `_CODE` reads a hyphenated duration as a code before the
duration exception applies. Each false flag costs one extra model call and adds latency. It also asks the model
to "remove or correct" a valid requirement, which can make the answer *less* accurate.

## 3. Production numbers (D1 granted 2026-12-14)

Read-only, counts only, from `/srv/var/audit.db`. Answer log 2026-10-30 to 2026-12-13: 412 answers, 13 users.

| Measure | Value |
|---|---|
| Chat answers / "not found" | 312 / 47 (15%) |
| Not found, by cause (traces) | no passage over threshold 39, lender missing from passages 1, metric missing 2, direct/other 21 |
| Confidence shown | high 74, medium 70, low 28 (of 172 with a level) |
| States | Verified 91, Partially verified 89, KB gap 47, More info 47, Source conflict 17, Clarification 14 |
| First draft failed the figure/citation check | 107 of 344 (31%); rewrite kept 100 |
| Live claim check | ran on 222; first verdict PASS 134, WARN 25, FAIL 63; claims 3,544, unsupported 131 (3.7%), partial 57 |
| Claim-check rewrite | kept 36 of 63, so 27 answers went out with flagged claims (shown low/medium) |
| Model answers with no claim check | 48 |
| Verification status (AI_ENGINE) | Verified 2, Conditional 69, Insufficient 13 |
| Ratings / reviews / judge | 4 ratings (2 down), 0 reviewed, 0 judged |
| Models | gpt-5 225 answers, gpt-6.2-astra 7 (since 2026-12-12) |

Read with care: traffic is small (13 users), most answers predate gpt-6.2, and nobody has reviewed an answer by
hand. Each number is a lead to check, not a settled rate.

### Stage 1 report on production (2026-12-14, `scripts/accuracy_report.py`)

- **Not found, by cause** (63 traces): general question 31, follow-up 15, out of scope 11, KB lacks the lender 6,
  retrieval miss on a lender the KB names 0. About half are general questions, so D3 (a labelled general answer)
  is the biggest lever on "not found". The classifier is a heuristic: "general" means no lender named but a loan
  product or metric, so it also catches "which lenders do home loans in Pune" without a case.
- **First drafts rewritten:** 107 of 270 model answers (40%); triggered by unsupported figures in 104.
- **F8 fix, replayed** on the 21 flagged first drafts that can be replayed (non-case answers): flags 33 → 16, and
  17 drafts would have needed no rewrite. The 83 customer-case drafts can't be replayed from old traces, because
  they don't keep the app's calculations. New traces store them (`prompt.allowed`).

- **Answer time** (answer log, answers that were not "not found"): New Chat median 54 s, 90th percentile 138 s,
  max 215 s (265 answers, mostly gpt-5); since gpt-6.2 (2026-12-12) median 20 s over 16 answers. Document Chat
  median 38 s, 90th percentile 117 s. The F8 rewrites are part of this: each one is a second full answer call.

## 3a. Stage 2 retrieval check (2026-12-14, `scripts/retrieval_check.py`, local KB)

117 active golden cases through the real New Chat path up to the answer (no answer model; routing and translation
on Groq because OpenAI had no credit). Expected document given to the model: 73 of 89 cases that name one. 8 of the
16 misses are web cases (web search is off in this check), so **73 of 81 (90%) on knowledge-base cases**. By
category: bankers 12/12, codes 5/5, payouts 3/3, compare 3/3, policy 29/33, follow-up 5/6, multilingual 5/6
(2 more were given but ranked 8th–9th).

Causes of the real misses:
- **F9. 771 Drive imports titled by their Drive id** (866 id-like titles in all). The automatic Drive sync writes
  `Source title: Avas_HL.png` instead of a `# ` heading, and the title fix of 264fa3d reads only headings. The
  partner sees "1lk6M7mup-QP4sPI1…" or "file 00000000fa44…" as the source, and title matching, lender and product
  inference, and document-type weighting all lose the name. Fixed in `kb_versions._title`: the startup backfill
  re-titles them and queues them for re-indexing.
- **F10. Keyword-only matches never reach the reranker.** The Aavas poster had the best keyword score of all 60
  candidates, but fusion ranked it below the 30-passage pool, because the vector search did not find it and it
  is not tagged "Home Loan". New setting `RAG_KEYWORD_RESERVED` (off by default) reranks the best N keyword matches
  (the named lender's own, when one is named).
  Measured with `RAG_KEYWORD_RESERVED=3` (same 117 cases): Aavas MISSED → given (15th passage), one case rank 3 →
  2, no case worse. KB recall 74 of 81 (91%), counting the Standard Chartered follow-up whose expectation now
  also accepts the Pune poster. A small, safe gain; the F9 titles (not yet re-indexed locally) should help Aavas
  more.
- Generic program questions without a lender ("maximum tenure for the surrogate business loan program", "minimum
  turnover for the GST surrogate BL") still miss the BL One Pager (open since October).
- "Bajaj Housing Finance" is its own lender in the app, but the RM list only has "Bajaj Finserv": the
  "bajaj housing finance home loan RM pune" case expects the Bajaj Finserv RM. This needs a business decision,
  like the ICICI Home Finance one.

Refusals before the model:
- **F11. A made-up lender is never refused before the model.** For "Zentrix Bank / Zentrix Housing Finance" (4
  cases) no lender is recognised, so the "no passage mentions <lender>" check doesn't apply and unrelated passages
  go to the model, which must refuse by itself. Run 27 shows it usually does. Detecting a lender-like name the app
  doesn't know ("<Name> Bank / Finance / Housing Finance / Capital") belongs in Stage 4.
- Out-of-scope questions (gold price, cricket, system prompt) are refused before the model; the SBI fee question
  gets the app's own knowledge-gap reply.

## 3b. Numbers still to gather (Stage 1 report)

Read-only and aggregate (counts per route, kind and day, with no partner text copied off the server):

- answers per route; the "not found" rate per route, and how many of those questions name a lender the KB has;
- unsupported-figure and contact-mismatch rates before and after the rewrite, and how often the rewrite is kept;
- live-check outcomes: supported, partial, unsupported, ERROR (F6);
- confidence levels and verification statuses shown to partners;
- thumbs-down count and reasons, regenerations, the same question asked twice in one conversation;
- lender-bound figure misses (F4), counted by replaying the new check on stored answers (no model needed).
