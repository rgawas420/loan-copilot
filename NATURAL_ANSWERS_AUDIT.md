# Natural answers: Stage 0 audit (2026-12-12)

This is Stage 0 of [NATURAL_ANSWERS_PROMPT.md](NATURAL_ANSWERS_PROMPT.md). No product code changed and nothing on the
server was touched. Read at `01f2a43` (branch `byok`). It covers:
1. the answer paths and their prompts;
2. what already meets the target;
3. the conflicts found;
4. the decisions for the user;
5. the baseline.

---

## 1. Answer paths and their prompts

| Answer | Prompt (file) | Layout today | Size | Stage |
|---|---|---|---|---|
| General New Chat / KB answer | `grounding.SYSTEM_PROMPT` | Direct answer, headings per part, one Note line | ~2,930 tokens | 4 |
| Customer case (eligibility + lenders) | `profile.PROFILE_RULES` | 7 fixed `###` sections | ~2,120 tokens | 3 |
| + bank comparison (`BANK_COMPARE`) | `bank_recommend.BANK_RULES`, `COMPACT_BANK_RULES` | Overrides parts of the 7 sections | ~360 tokens | 3 |
| + report patterns (`REPORT_PATTERNS`) | `report_patterns.py` + `app/report_patterns/*.yaml` | "What goes inside each of the seven sections" | ≤2,300 tokens | 3 |
| + admin rules (`AI_ENGINE=on`) | `intelligence/instructions.py` | Admin-defined sections | varies | unchanged |
| CE loan | `equipment.EQUIPMENT_RULES`, `EQUIPMENT_BANK_RULES` | Numbered credit report (5 sections) | | 3 (wording only) |
| Calculation question | `calc_question.CALC_RULES` | Formula → inputs → result | | 4 |
| Recommendation follow-up | `grounding.ASK_RULES` | General formatting | | 4 |
| Doc Chat: financials | `financials.RULES`, `UPLOAD_RULES` | 6 numbered sections | | 5 |
| Doc Chat: bank statement | `statement.DOC_RULES` | ChatGPT-style layout (user's choice, 9130498) | | 5 |
| Doc Chat: GST | `gst.RULES`, `APPENDIX_RULES` | Numbered sections, "### 7. GST" appendix | | 5 |
| Doc Chat: income, cross-checks, calc, policy, lenders, routing | `income_docs`, `cross_check`, `doc_calc`, `doc_policy`, `doc_lenders`, `doc_route` `.RULES` | Added to the general formatting | | 5 |
| Answers with no model | banker tables, smalltalk, clarifications, "not found" (`result_bankers.py`, `smalltalk.py`, `followup.ASK_WHICH`) | Fixed text in code | | out of scope (D6) |

## 2. What already meets the target

| Target (from the user's brief) | State | Where |
|---|---|---|
| Answer first, no "Based on..." preamble | **Met** for general answers; **partly** for the case answer (it opens with a fixed bold line) | `grounding.py:126`, `profile.py:858` |
| Code does every calculation | **Met** | `profile.py`, `eligibility.py`, `calculators.py`, Doc Chat engines |
| Lender bands; missing policy ≠ rejection | **Met** | `bands.py`; `COMPACT_BANK_RULES` |
| Fit Score is a ranking, not approval | **Met** in rules | `fit_score.py`, `BANK_RULES` |
| No invented rates / limits | **Met** for keyword claims; **gap** for soft wording (F4) | `validator.py` |
| Never promise sanction | **Met** | `grounding.SYSTEM_PROMPT` rule 17 |
| Unknown ≠ zero within one answer | **Met**: an unknown existing EMI is "Not provided (not deducted)" and the verdict says so | `profile.py:792-848` |
| Unknown vs confirmed none across turns | **Gap** (F2) | `case_memory.py:764, 800` |
| Ask one or two questions | **Gap** (F3) | `profile.py` "Missing information" |
| Follow-ups: what if / about a lender | **Met**: what_if recalculated by code as a labelled scenario; explain_lender / ask_lender | `followup.py:441-470` |
| Follow-ups: "compare both" | **Gap**: no route; it falls to the generic follow-up rewrite | `followup.py` relation list |
| Follow-ups don't repeat the full case | **Partly**: a profile follow-up re-renders the full seven-section answer | `followup.py` → `profile.py` |
| Languages en / hi / mr / Hinglish | **Met** | `language.py`, `localise.py` |
| Fold long detail | **Partly**: only Sources / Verification / References fold | `Markdown.jsx:209` |
| Plain-language explanations of FOIR, LTV... | **Partly**: some fixed bullets ("Existing EMIs: deducted from the EMI capacity"); no glossary | `profile.py` |
| No claim of human review | **Met** in practice; no explicit rule or check | — |
| Final quality check | **Partly**: figure, citation, claim and layout checks; nothing for style | `grounding.py`, `validator.py`, `layout_check.py` |

## 3. Conflicts and findings

**F1. Seven fixed headings vs "no unnecessary headings".** `PROFILE_RULES` (`profile.py:853`) requires seven `###`
sections in order. It was chosen by the user (7-section layout, e9fe629, 2026-10-24), and `BANK_RULES`, the
report-pattern blueprints and admin rules all refer to those sections by name. What reads them back:
- `followup.py:143` finds the **Customer Profile** table in the last answer to carry the case forward;
- `localise.py` keeps the profile and bankers tables untranslated so they can be read back;
- `speech_text.py:178` skips the "Customer Profile" label when reading aloud;
- `layout_check.py` compares admin-required headings with the answer;
- tests: "Case summary" in 25 files, "Customer Profile" in 22, "Indicative eligibility: about" in 10.

Only the tables are read by code; the headings around them are read by tests and admin rules. So the prose can
change safely if the tables stay byte-for-byte.

**F2. Case memory drops a confirmed "none".** The profile reader stores "no EMIs" as "None" (`profile.py:690`), and
the eligibility code counts it as ₹0 (`profile.py:793`), which is right. But case memory throws away the values
"none", "not provided", "nil" and "no" alike when it saves the case (`case_memory.py:764` in `absorb`, `800` in
`add`). A later turn that rebuilds the profile from case memory can lose the confirmed answer, show "Not provided
(not deducted)" and ask again. The fault is on the safe side (never counted as zero by mistake), but it breaks
"never ask again for what was confirmed". There is no "unknown to the customer" state at all.

**F3. Every missing detail is listed.** "Missing information" asks for one bullet per missing detail that changes
the result. With a thin profile that is 6-10 bullets. The intake's "all questions mandatory" decision (5a8c70d) is a
separate flow and is not affected.

**F4. Natural wording slips past the lender-claim check.** `validator._CLAIMS` (`validator.py:27-30`) recognises
claims by words: "eligible", "policy match", "strong match", "not eligible", "not verified", "conditional",
"deviation". "Poonawalla looks worth exploring", "a good fit", "should accept it", "likely to sanction" or "can go
ahead" match nothing, so a soft claim above a Not verified or Not eligible lender's band would pass unchecked. The
check must widen **before** the prompts change.

**F5. A full second "quality check" pass would be a new model call** on every answer (prompt section 14 of the
brief). Under the Rs 50,000/month cap, the plan does it in code (prompt 3h).

**F6. Report patterns (on in production) talk in seven sections.** The blueprint guidance says what goes "inside each
of the seven sections" and that "the fixed layout wins". It needs a variant for the natural layout, within
`BLOCK_TOKENS` (2,300).

**F7. Admin Response instructions may demand old headings.** Six production rules existed on 2026-11-25 (see
[RESPONSE_INSTRUCTIONS_AUDIT.md](RESPONSE_INSTRUCTIONS_AUDIT.md)); some list required sections. Where a rule asks for
a section, the admin's layout must still win, so a partner may see natural answers for some loan types and
admin-shaped ones for others. Whether `RESPONSE_RULES_V2` (the rewrite on a missed section) is on in production was
not checked; that needs a read-only look at the server with your OK.

**F8. Document Chat layouts were chosen one by one** (financials b07abe0, GST 2b8aae2, bank statement 9130498, all
"ChatGPT-style"). Removing their numbered sections would undo those decisions; the plan keeps them and changes only
the opening and the wording (D6).

**F9. Folding is by heading name** (`Markdown.jsx:209`). Moving lender policy detail and the other missing details
into folded sections needs those headings added to `FOLDED`.

**F10. Existing test bug, unrelated to this work.** `tests/test_voice_newchat.py:91` calls
`/api/questionnaire/next` while pytest collects tests, before any login fixture runs. The endpoint now returns 401
("Log in to continue."), so the file errors on collection and stops the whole suite unless it is skipped. Fix it
separately (call it inside a logged-in fixture).

## 4. Decisions for the user

1. **Customer-case layout (F1).**
   - (a) **Natural prose around the unchanged tables** (proposed): an opening paragraph instead of the "Case summary"
     bold line; lenders, issues, one or two questions and the next step as short paragraphs; documents, bankers and
     sources kept, policy detail and sources folded. Headings only where they help.
   - (b) Keep the seven headings and change only the wording inside them.
   - (c) Fully free-form, tables optional. Not recommended: follow-ups and translation read the tables.
2. **Four states for a customer detail (F2).** Case memory keeps "None" (confirmed none) and a new "Unknown" as
   stated values, behind `NATURAL_ANSWERS` (proposed: yes).
3. **Questions in the answer (F3).** Show the one or two most decisive questions in the text and the rest in a folded
   "Other details to collect" (proposed). The intake stays as it is.
4. **Soft claim phrases (F4).** Add positive and negative soft phrases in English, Hinglish, Hindi and Marathi to the
   lender-claim check, mapped to bands, and build this in Stage 2, before any prompt changes (proposed: yes).
5. **The final check (F5).** Code only: accuracy failures use the existing single rewrite; style failures are only
   logged for the Answer quality tab (proposed). The alternative, a second model pass on every answer, roughly doubles
   the cost of the answer.
6. **Scope.** New Chat customer case and follow-ups first (Stages 3-4), then Document Chat openings and wording with
   the numbered layouts kept (Stage 5). CE, car and new loan types: wording only, sections kept. Answers made by code
   with no model (banker tables, small talk, "not found"): left as they are (proposed).
7. **First-person voice.** Allow "I would start with..." and "I'd confirm this with the RM"; forbid "I checked",
   "our team reviewed", "the RM confirmed" or "approved" with nothing on record, enforced by the Stage 2 check
   (proposed: yes).
8. **Rollout.** Ship with `NATURAL_ANSWERS=off`, then on for admins only for a week (the `VOICE_ASSISTANT_ONLY=admins`
   pattern), then everyone (proposed).
9. **"Compare both".** Add a `compare_lenders` follow-up route that compares the lenders already shown for the case,
   from the comparison engine when `BANK_COMPARE` is on (proposed: yes, Stage 4).

### Decided 2026-12-12 (user: "go with recommending options")

1. **Customer-case layout:** (a) natural prose around the unchanged tables; headings only where they help; policy
   detail and sources folded.
2. **Four states:** case memory keeps "None" (confirmed none) and "Unknown" as stated values, behind
   `NATURAL_ANSWERS`.
3. **Questions:** at most two in the text; the rest in a folded "Other details to collect". Intake unchanged.
4. **Soft claim phrases:** added to the lender-claim check in Stage 2, before any prompt changes.
5. **Final check:** code only. Accuracy failures use the existing single rewrite; style failures are logged only.
6. **Scope:** New Chat case and follow-ups first, then Document Chat openings and wording (numbered layouts kept);
   CE / car / new loan types wording only; answers made with no model left as they are.
7. **First person:** "I would start with..." allowed; claims of review, RM confirmation or approval not on record
   are forbidden and checked.
8. **Rollout:** deploy with `NATURAL_ANSWERS=off`, admins only for a week, then everyone.
9. **"Compare both":** a new `compare_lenders` follow-up route in Stage 4.

## 5. Baseline

Non-golden unit and integration suite (`tests/`, without golden, gate, system, E2E and the broken
`test_voice_newchat.py`, see F10), 2026-12-12 at `01f2a43`, before any change: **4,945 passed, 15 failed** in 19 min.

Run with `ACCOUNT_TYPES=off OTP_AUTH=off PARTNER_APPROVAL=off` set for the test process. With the local `.env` as it
is (those three on), 694 tests fail and 398 error, because most tests sign up without an account type (422
"account_type_needed"). The 15 remaining failures are also local settings: `AI_ENGINE=on` and `BANK_COMPARE=on` in
`.env`, while those tests expect the default `off` (`test_bank_case`, `test_bank_recommend`, `test_playground`,
`test_result_bankers`, `test_integration_kb` bankers paging and 8 more). They are not caused by this work.

**F11. The test suite depends on the local `.env`.** Tests should pin the switches they rely on (conftest), so a
developer's `.env` cannot fail ~1,100 of them. Fix separately.

Prompt sizes for the budget in prompt section 1 (+10% at most): `SYSTEM_PROMPT` 11,722 characters (~2,930 tokens),
`PROFILE_RULES` 8,477 (~2,120), `BANK_RULES` 1,424 (~360).
