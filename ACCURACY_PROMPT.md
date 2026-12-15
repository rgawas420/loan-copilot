# Answer accuracy plan

Goal: answers that are correct, grounded in the documents, the same when asked twice, and honest when the KB
doesn't know. Findings and evidence: [ACCURACY_AUDIT.md](ACCURACY_AUDIT.md).

Ground rules for every stage:

- Measure first, then change. Every change is judged against the same suite and the same judge as its baseline.
- One stage at a time; stop for review after each. No commit or deploy without the owner's OK.
- No golden run, sample run or any other model-calling evaluation without the owner's OK, with the cost quoted
  first. Free checks (no model: retrieval-only, replays, rules golden suite) may run while building.
- No new model call in the answer path unless the owner agrees to it.
- Everything new ships behind a switch, off by default.

## Stage 1: Measure (no change to answers)

1. `scripts/accuracy_report.py`: the numbers in audit §3, read-only, aggregate. It runs on the server and prints
   counts only. Needs D1.
2. A "not found" classifier over stored traces (no model): the KB lacks the lender / the KB has a matching document
   that was not retrieved / general question / follow-up without context (audit F3).
3. A lender-bound figure replay over stored answers (no model): how often F4 actually happens.
4. Golden suite v2, `evals/rag_golden_v2.yaml`, about 150 cases. The 49 current cases are kept, plus new ones per
   missing category in audit F1, including multi-turn cases (a list of turns, with expectations on the last).
   Expected values come from the documents, with the source line in `notes`, and never from copying the app's own
   answer. Cases where the documents are unclear are marked `pending_review`. The 86 cases in
   `golden_candidates.yaml` are sorted into it.
5. Per-stage scores for each case (free where possible): **retrieval** (expected document in the top 5: no model),
   **faithfulness** (claim check), **correctness** (against the expected value), **abstention** (refused exactly when
   it should). One PASS/FAIL hides which stage failed.
6. Judge calibration: the owner grades about 30 answers by hand; the judge grades the same 30. Report their
   agreement and pick the judge model from that (D2).

Output: a baseline for each category and score. Cost: one golden v2 run (quoted before it starts).

**Status 2026-12-14 (uncommitted):**
- Item 1 done: `scripts/accuracy_report.py`, run on production (results in ACCURACY_AUDIT.md §3).
- Item 2 done inside the report: "not found" causes.
- Item 3 waits for Stage 3 (the lender-bound check is what gets replayed). The figure-check replay is built
  instead, and found F8.
- F8 fixed early (step 1b): `grounding.verify_figures` reads "12-month" / "3-year" as durations and "9paisa" as the
  app's own name. Traces keep `prompt.allowed`, so customer-case drafts can be replayed from now on.
- Item 4: `evals/rag_golden_v2.yaml`, 69 cases (118 with the 49 originals). 1 is pending review (the HDFC Xpress
  FOIR poster is unreadable). The candidate code, payout and RM questions are not in it yet: their newest sheets
  must be read first. The runner now asks a follow-up's earlier messages first and feeds the app's own answers
  back (`rag_debug._live_history`). Load with `python -m evals.seed_rag_golden --file evals/rag_golden_v2.yaml`.
- Item 5: already in `rag_debug.scores` (retrieval, faithfulness, correctness, false and correct refusals, per
  category).
- Item 6: `scripts/judge_calibration.py` (export 30 answers of a run without the verdict, the owner grades them,
  agreement score). Waits for the baseline run.
- Not run: the golden v2 baseline. It needs the owner's OK on cost and time.

## Stage 2: Retrieval recall (free to measure)

The retrieval-only check on golden v2 lists every case whose right document isn't in the top 5. Each miss gets
fixed at its cause: aliases, document type, query rewrite for Hinglish and Marathi, table-row splitting, ranking.
Target: retrieval recall @5 ≥ 95% on cases whose answer is in the KB. A generation fix can't make up for a passage
that was never retrieved.

## Stage 3: Lender-bound facts (audit F4)

Extend the lender value check to every policy figure: max and min loan, min CIBIL, min income, processing fee,
age, payout, LTV, FOIR, rate and tenure. A figure written next to a lender must appear in a passage, fact or rule
of *that* lender. A sentence or row comparing several lenders is split by lender. This is plain code, run on every
answer, not only with AI_ENGINE=on. A miss goes to the existing one-rewrite step. Switch: `LENDER_BOUND_FIGURES`.
The replay from Stage 1 sets the false-alarm rate before it is switched on.

## Stage 4: Right refusals (audit F3)

Using the classifier from Stage 1:

- **KB lacks it:** a clear refusal that names what is missing, plus a knowledge-gap entry (already built). Check
  the wording is the same everywhere.
- **KB has it, retrieval missed it:** fixed in Stage 2, and added as a golden case.
- **General question:** per D3.
- **Follow-up without context:** router cases added to golden v2 and fixed.

Target: no wrong refusals in golden v2, and no answers where the case expects a refusal.

## Stage 5: Consistency (audit F5)

1. Measure first: each golden v2 case run 3 times (costs 3 runs: ask first). Compare which lenders, which band
   and which figures each run gives, not the wording.
2. Then, only if the measurement shows drift: move the drifting facts into app-written parts (as already done for
   bankers and lookups), and/or a cache of factual answers keyed on the normalised question, KB version and prompt
   version (D5). A customer case is never cached.

## Stage 6: Prompt and check health (audit F6, F7)

- If production shows the live check failing often: retry with backoff, and an explicit "not checked" state that
  can't be shown as High confidence.
- Prompt slimming, tested against golden v2: remove rules that code now enforces (tables, figures, contacts) and
  rules no golden case needs. Keep a change only if the golden score is the same or better.

## Stage 7: Keep it measured

- `evals/gate.py` gets golden v2 and per-category floors. It reports by default and blocks a release only if the
  owner chooses that (D6). Deploys today skip the gate.
- A weekly accuracy report from production (Stage 1 script), shown in Admin > RAG quality.
- Every thumbs-down that a reviewer marks "wrong" in Feedback review becomes a golden v2 candidate.

## Decisions for the owner

**2026-12-14: the owner accepted every recommendation below ("go with recommend options").**

| # | Question | Recommendation |
|---|---|---|
| D1 | May Claude read production's answer log and traces (read-only, aggregate counts, nothing copied off the server)? | Yes: without it the plan is tuned on test traffic |
| D2 | Golden judge: gpt-6.2-sol (cheaper) or gpt-6.2-astra? | Decide after the 30-answer calibration in Stage 1 |
| D3 | General questions the KB doesn't cover ("what is home loan", "what is FOIR"): answer from general knowledge, labelled "general information, not a lender's policy", or "not found"? | Answer and label it; never for lender-specific figures |
| D4 | Who confirms the expected values in golden v2? | Claude writes them from the documents with the source line; the owner (or credit team) checks the `pending_review` ones |
| D5 | Cache factual (non-case) answers for consistency? | Only if Stage 5 measures drift |
| D6 | Should the golden gate block deploys? | Report only for now; block only on a fall in the lookup and refusal categories |

## Order and cost

Stage 1 → 2 → 3 → 4 first: they need no new model calls in the answer path, and they fix the most damaging errors
(wrong lender figures, wrong refusals). Stages 5–6 depend on what Stage 1 measures. Model costs come only from
evaluation runs, and each one is quoted and asked for first.
