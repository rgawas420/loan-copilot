# Document Chat

Users chat with their own documents (PDF, Word, Excel, CSV, text, JSON, images), separately from the knowledge base. Each chat has its own files and history. Answers come only from that chat's files and cite them as `[D1]` with file and page. The knowledge base is never searched here, and Document Chat never reads, changes or deletes the knowledge base.

```text
upload ──> checked (type by content, size) ──> var/doc_chat/tmp/<user>/<chat>/<file>/
       ──> read on this server (text; OCR only for pages without text) ──> chunks (+ embeddings for big files)
question ──> route (§14): whole-period figure ──> the app's analysis of every transaction / document (passages only to cite)
                          summary / comparison ──> the files whole when they fit, else an even spread
                          specific question ──> its best passages; widened when weak or not found
         ──> model ──> answer with [D#] citations
cleanup (every 15 min) ──> expired chats and removed files deleted from disk and recorded in doc_events
```

| Code | Role |
|---|---|
| `app/services/doc_chat_store.py` | Chats, files, lifecycle, cleanup, settings, metrics (`var/doc_chat.db`) |
| `app/services/doc_chat_process.py` | Reading a file: extract, chunk, index; memory/CPU measurement |
| `app/rag/doc_chat_search.py` | Finding the passages for one question |
| `app/rag/doc_chat_answer.py` | Answering: follow-ups, spreadsheet counts, citations, figure check, reuse |
| `app/rag/formulas.py` | The formula library: every calculation's method, inputs, source, test cases and verification status (§8) |
| `app/rag/doc_calc.py` | Calculations: facts read from the documents, checked inputs, results with sources, follow-ups (§8) |
| `app/rag/doc_policy.py` | Checking a customer against an uploaded policy; comparing policies; which documents are here (§8) |
| `app/rag/income_docs.py` | ITRs, Form 16, salary slips and sanction letters: read, checked, summarised (§10) |
| `app/rag/cross_check.py` | The same figure across documents: turnover, bank credits, profit, salary, EMIs (§11) |
| `app/rag/context_budget.py` | How much text a question may send, in the model's tokens (§12) |
| `app/rag/doc_coverage.py` | What an answer was given and what the app covered, told to the model (§12) |
| `app/rag/doc_route.py` | Which evidence a question gets: whole-period data, whole documents, or passages (§14) |
| `app/rag/doc_memory.py` | What this process holds from a file's reading, forgotten when the file is deleted (§1) |
| `app/api/doc_chat.py` | `/api/doc-chat/*` (users) and `/api/doc-chat/admin/*` (admins) |
| `frontend/src/components/DocumentChat.jsx`, `DocChatAdmin.jsx` | The screen and the admin section |
| `scripts/benchmark_document_chat.py` | The benchmark below |

## 1. What is kept, and for how long

| Kind | Where | Deleted |
|---|---|---|
| **Temporary** (default) | `var/doc_chat/tmp/<user>/<chat>/` | `DOC_CHAT_RETENTION_HOURS` (24 h) after the chat's last activity, or at once when the user deletes the chat. The original upload is deleted as soon as its text is out; only text, chunks and index stay. |
| **Saved** (the user pins 📌 a file) | `var/doc_chat/retained/<user>/` | Only when its owner deletes it. Counts against `DOC_CHAT_RETAINED_QUOTA_MB` per user. The original is kept so the file can be read again when the extractor changes. |
| Chat history | `doc_messages` in `var/doc_chat.db` | With the chat (answers quote the documents). |
| Customer case (what the partner typed: loan type, income, CIBIL ...) | `loan_cases` / `loan_case_facts` in the main database, scoped `doc:<chat id>` | With the chat (deleted or expired). Figures read from the documents are never stored there (§15). |
| Replaced files ("replace" / "keep both") | `doc_file_versions` | With the chat. The replaced file itself is not deleted by this; it goes with the chat as usual. |
| Events | `doc_events` | After 90 days. Ids, sizes and timings only, never file names or text. |
| Readings in memory | the app process: each file's analysis and the model's readings (financials, GST, income documents, statement labels) | When a temporary file is taken out of its chat, and whenever a file is deleted (by its owner, with its chat, or by the cleanup). A saved file keeps them until it is deleted. A restart clears them all. |

Every query filters by owner, so another user's chat or file is "not found". Folder names come only from generated ids, and every deletion checks that the path lies in its owner's folder. The AI model is sent the chat's document text: whole when it fits "Document text sent per question", otherwise the passages a question needs. With a user's own API key, that key answers and nothing is charged to the plan.

## 2. Settings

The `.env` values are the defaults. **Admin console → Document Chat → Settings** overrides them in `var/doc_chat.db` without a restart.

| Setting (console) | `.env` | Default | Notes |
|---|---|---|---|
| Document Chat is on | `DOC_CHAT_ENABLED` | `true` | Off: the user API answers 404 and the sidebar link disappears. Admin routes and cleanup keep running. |
| Users may save documents | (console only) | on | Off: nobody can pin new files. Files already saved stay, and owners can still unpin or delete them. |
| Delete unused chats after (hours) | `DOC_CHAT_RETENTION_HOURS` | 24 | A new value applies to each chat from its next activity. |
| Largest file (MB) | `DOC_CHAT_MAX_FILE_MB` | 25 | Enforced while the upload is copied in. |
| Most pages per file | `DOC_CHAT_MAX_PAGES` | 300 | |
| Most files per chat | `DOC_CHAT_MAX_FILES` | 10 | |
| Saved documents per user (MB) | `DOC_CHAT_RETAINED_QUOTA_MB` | 200 | |
| Keyword search only up to (chunks) | `DOC_CHAT_SMALL_CHUNKS` | 40 | Files above this get an embedding index. A chunk is about 1,000 characters, so a page is 1–3 chunks and 40 chunks is about 15–40 pages. See §5. |
| Document text sent per question (characters) | `DOC_CHAT_CONTEXT_CHARS` | 100000 | A ceiling: the models can lower it (§12). About 25k–33k tokens, roughly 40–100 pages. For a summary or comparison, a chat whose files fit is sent **whole** (no search), the way ChatGPT or Claude read a file; larger files are searched up to this size. A specific question starts from the smaller setting below and is widened up to this one when needed. See §6 and §14. |
| Passages for a specific question (characters; widened when not found) | `DOC_CHAT_SPECIFIC_CHARS` | 30000 | A specific question (a rate, a clause, one figure) gets its most relevant passages up to this (never under 12,000); files that fit are still sent whole. Widened to the setting above when the passages look weak or the answer is not found in them. Summaries, comparisons and whole-period figures are not limited by it. See §14. |
| (none) | `DOC_CHAT_SWEEP_MINUTES` | 15 | How often cleanup runs. |
| (none) | `DOC_CHAT_DIR`, `DOC_CHAT_DB` | `var/doc_chat`, `var/doc_chat.db` | In Docker `var/` is `/srv/var`, which is the `./storage` volume. |

## 3. Operating it

**Admin console → Document Chat**

- **Metrics** (last 24 h / 7 days / 30 days), all from `doc_events` and the usage ledger:
  - **Storage now:** active chats, temporary and saved files, and bytes on disk.
  - **Uploads and reading:** reading time, OCR pages, files with embeddings, index size, and peak memory and CPU while reading.
  - **Answers:** answer, first-word and search times; how often a repeated question reused its answer; "not found" answers; answers whose figures failed the check.
  - **Cost:** tokens and estimated cost per answer, plus how many were answered with users' own keys.
  - **Cleanup:** expired chats, files deleted, bytes freed and deletion failures.
- **Cleanup log:** every expiry and deletion, newest first. **Run cleanup now** runs one pass at once. It is safe at any time and is recorded in the log and in the admin activity log. A failed deletion is retried on later passes, up to 10 times.

Memory and CPU are measured for the whole server process (`psutil`), sampled every 50 ms while a file is read. On a busy server the CPU figure is an upper bound.

Things to watch:

- **Deletion failures above 0 for more than one pass.** Usually a file is locked or a permission is wrong on `storage/doc_chat`.
- **Files stuck in "reading".** After an hour the cleanup marks them failed, and the user can press Retry.
- **Disk:** the storage figure against free space on the volume.

## 4. Deploying and rolling back

**Deploy**

1. The image needs a rebuild: `psutil` was added to `requirements.txt`. Deploy the usual way (`DEPLOY.md`), which rebuilds the image.
2. Nothing to migrate. Document Chat has its own database (`storage/doc_chat.db`) and folder (`storage/doc_chat/`), both created on first use. No existing table changes. The `formula_approvals` table (§8) is added to `doc_chat.db` automatically on start; it starts empty, so no formula is Verified until an admin approves it.
3. Check it:
   - `GET /api/health` is OK.
   - Sign in, open **Document Chat** in the sidebar, upload a PDF and ask a question; the answer should cite `[D1]` with a page.
   - Admin console → Document Chat shows the upload in Metrics.
   - Delete the chat; the Cleanup log shows "Chat files deleted".

**Roll back**

1. **Switch it off:** Admin console → Document Chat → untick "Document Chat is on" (immediate), or set `DOC_CHAT_ENABLED=false` and restart. Users stop seeing it. Nothing else changes.
2. **Remove its data** (optional, after step 1): stop the app, then delete `storage/doc_chat/` and `storage/doc_chat.db`. This deletes users' saved documents and the formula approvals too, so tell them first (approvals must then be given again). Usage ledger rows for "Document Chat" stay, because that ledger is append-only.
3. **Previous code:** redeploy the previous bundle. The two paths above are simply never read.

## 5. Measurements (benchmark)

`python scripts/benchmark_document_chat.py` builds synthetic PDFs with facts planted on known pages and runs everything in a throwaway folder. Half the facts are named by a code ("scheme QX-12016") and half by a made-up word ("the Velora programme"); questions come in sets of 1, 5 and 20.

Three setups:

- **keyword:** BM25 only.
- **hybrid:** embeddings above the chunk cut-off (the default).
- **retained:** hybrid, saved and reused from a second chat.

Accuracy is whether the planted figure is in the passages sent to the model. Cost is those passages as input tokens at $0.15 per 1M tokens. Measured 2026-10-19 on the dev PC (8 cores) with bge-small embeddings and the app's reranker, without `--llm`.

| Setup | Pages | Ready in | On disk | Peak memory* | CPU | Accuracy (1 / 5 / 20 q) | Paraphrased† | Search (mean) | Tokens per question |
|---|---|---|---|---|---|---|---|---|---|
| keyword | 5 | 0.4 s | 24 KB | 590 MB | 0.5 s | 100 / 100 / 100% | 100% | 0.12 s | 1,787 |
| keyword | 60 | 3.1 s | 270 KB | 737 MB | 3.3 s | 100 / 100 / 100% | 33% | 0.37 s | 3,128 |
| keyword | 300 | 16.3 s | 1.3 MB | 784 MB | 16 s | 100 / 100 / 90% | 33% | 0.98 s | 3,342 |
| hybrid | 5 | 0.5 s | 24 KB | 819 MB | 0.7 s | 100 / 100 / 100% | 100% | 0.16 s | 1,787 |
| hybrid | 60 | 14.3 s | 315 KB | 955 MB | 47 s | 100 / 100 / 100% | 0% | 0.95 s | 3,359 |
| hybrid | 300 | 70.1 s | 1.6 MB | 1,006 MB | 227 s | 100 / 80 / 90% | 0% | 1.02 s | 3,375 |
| retained | 300 | 69.3 s, then **0.006 s** in the next chat | 1.6 MB | 1,013 MB | 227 s | 100 / 80 / 90% | 0% | 0.98 s | 3,375 |

\* The whole process, including the already-loaded embedding model and reranker (about 590 MB). Embedding a big file adds roughly 200 MB more than keyword-only reading.

† Paraphrased: three questions per document worded differently from the text ("close my loan early" for "foreclosure levy"). The filler around them is a jumble of loan words, so every chunk looks alike to an embedding model. These rows are a worst case for embeddings, **not** a fair measure of them.

Cost per question is about $0.0003–0.0005 of input at that price (1.8k–3.4k tokens), since the passage budget caps it whatever the document size.

**Before / after the search fix in this checkpoint.** The first run found that the reranker cannot tell codes apart: for "fee for scheme QX-12016", BM25 ranked the right page first every time, but the reranker pushed it to position 5–10, past the roughly 5 passages that fit. A passage holding a code or number the question names (with a digit, in at most 3 chunks) is now always kept.

| 20 questions | Before | After |
|---|---|---|
| keyword, 60 pages | 75% | 100% |
| keyword, 300 pages | 90% | 90–95% |
| hybrid, 60 pages | 75% | 100% |
| hybrid, 300 pages | 55% | 90–95% |

**What the results say about the defaults.**

- **Small files are sent whole,** at about 0.1 s and 100% accuracy in every setup.
- **Embeddings gave no measured accuracy gain,** while costing about 4× the reading time and about 14× the CPU for big files. A 300-page PDF uses about 227 CPU-seconds; on the production server's 2 vCPU that holds both cores for around 2 minutes and slows other users meanwhile.
- **The default stays at 40 chunks for now.** These synthetic documents can't show where embeddings should help (questions worded differently from the document), so there's no evidence yet to drop them.
- **Decide on your own documents:**

  ```bash
  python scripts/benchmark_document_chat.py --sizes "" --sample policy.pdf --sample-questions qs.json
  ```

  `qs.json` is `[{"q": "...", "expect": "exact figure"}]`, ideally including questions worded differently from the document. If hybrid doesn't beat keyword there, raise "Keyword search only up to (chunks)" in the console, for example to 1000 (keyword only up to the 300-page limit). No deploy is needed.
- **Reusing a saved file is instant** (6 ms instead of re-reading). Saving is worth it for documents a user comes back to.

## 6. How answers are written

- **Whole documents.** Up to "Document text sent per question" the model reads every page, so summaries, "list
  every condition" and questions worded unlike the text ("close my loan early" for "foreclosure") work without
  search. The §5 benchmark measured the older 12,000-character budget, which is now used only as a fallback.
- **Fallbacks to the best passages (12,000 characters):** when the AI provider refuses a request that large (Groq's
  tokens-per-minute limit, a model's context size; the answer is marked `shrunk` in its message meta), or when plan
  limits are on and the user's remaining allowance cannot cover the whole documents. A user's own key has no plan
  allowance, so it always gets the full size.
- **Cost.** At 100,000 characters a question is about 25–30k input tokens: on gpt-5-mini about $0.007, on gpt-5
  about $0.035. The instructions and documents open every prompt unchanged, so OpenAI's and Groq's automatic
  prompt caching bills follow-up questions on the same files at a discount. Lower the setting to cut cost.
- **Two kinds of request.** What a document says is answered strictly from it, with "I couldn't find this" when it
  is not there. Tasks with a document (explain a clause, draft a customer email, translate, check a case against
  its conditions) are done, with general explanation allowed but marked ("In general, ..."), and every figure
  still checked against the documents.
- **Files too long to send whole.** A fast model writes 3 search phrases worded the way a loan document would
  ("foreclosure charges" for "close my loan early"); their matches join the candidates, and the reranker judges
  them against the question as asked (shown as `variants` in the answer's meta). After the best passages, budget
  still left goes to the rest of their page or table (up to 3 chunks either side), then to further search matches,
  so a large budget is used on a large file instead of the ~15 reranked passages alone.
  Benchmark at the 12,000-character fallback (2026-10-20, no model, so without the search phrases): 20 questions
  100% in every setup (300 pages was 90%); paraphrased questions keyword 67% (was 33%), hybrid 33% (was 0%).
- **Conversation.** The last 12 messages go with each question: the last two exchanges nearly whole (1,500
  characters each), older ones shortened to 300. Answers can be up to 4,000 tokens long.
- **PDF report.** The download button under an answer (`GET /api/doc-chat/sessions/{sid}/messages/{mid}/pdf`,
  `app/services/doc_chat_report.py`) turns the stored answer into a branded A4 report, with no AI call: report
  details, the question, the answer's own top headings as numbered sections, and any figures the check could not
  find. Admins also get the documents table, the [D#] markers and the sources with their passages (`?sources=false`
  leaves them out); nobody else ever does, whatever the request says (`app/services/source_policy.py`, which also
  keeps sources out of the chat's streamed answers and history for non-admins). Every report has the same header (logo,
  report ID, date) and footer (confidential line, page X of Y). Only the title follows the document type (bank
  statement, GST, ITR, financials, bureau report, salary, loan papers, or "Document Analysis"), worked out from the
  file names, the question and the answer. Fonts and logo are in `app/assets/report` (Noto Sans, OFL, because the
  PDF base fonts have no ₹). Cell and box shading is painted by the module, not by CSS: pymupdf's Story repaints
  earlier pages' CSS backgrounds on every later page.

## 7. Known limits

- **Wording (files larger than the per-question size only):** keyword-only search can't find a passage that shares no words with the question ("close the loan early" vs "foreclosure"); the reranker only reorders what the search found. Embeddings are meant to cover this.
- **Search speed:** about 1 s per question on big files, mostly the reranker on CPU.
- **Scanned PDFs** are read with OCR page by page, which is much slower than text PDFs (counted in "OCR pages").
- **One process:** reading runs on one worker thread in the app process (`--workers 1`), so many large uploads at once queue up.
- **Calculations** use what the statement, financials, GST and income-document readers recognise (§8–§10); valuation reports, CIBIL reports and cash-flow statements are used through quoted passages only (no dedicated reader yet). GST: see §9 for what is read and its limits.
- **Policy conditions** are the kinds in §8; anything else a policy states is listed as "Other condition" for a person to check, so such a policy can at best be a Conditional Match.

## 8. Financial calculations and policy checks

The rule: documents provide the evidence, the formula library defines the calculation, code computes it, and the model only explains it. Nothing written in a document is executed.

**Formula library** (`app/rag/formulas.py`, Admin console → Document Chat → Formulas). Loan: EMI, total interest, FOIR, DBR, LTV (market value / lower of market and agreement value), margin money, loan amount by FOIR. Banking: ABB on sample dates and on every day, adjusted and gross BTO, monthly obligations, balance reconciliation. Ratios: current, quick, debt to equity, working capital, interest coverage, DSCR, net and EBITDA margin. Business: MPBF (Tandon second method, Nayak), annualised turnover. Each formula names its source, method, inputs and units, assumptions and limitations, and has test cases worked out by hand (shown in the console).

| Status | Meaning |
|---|---|
| Verified | Source, method and passing test cases, **and** an admin approved this exact version. A new version needs a new approval. |
| Pending approval | Source, method and passing cases in place; nobody has approved it yet. |
| Lender-configurable (unverified) | Lenders define it differently (FOIR, LTV basis, ABB dates, BTO exclusions, DSCR add-backs). The method used is always named; approving it approves that method, never a lender's policy. |
| Failing | A test case does not pass: it cannot be approved. |

Nothing is Verified after a deploy until an admin approves it. An RBI or committee source (Tandon, Nayak) establishes the regulator's method, not what a lender requires.

**A calculation question** ("calculate FOIR from these documents", "ABB on every day's balance"):
1. The app's facts from the chat's files: from a bank statement, credits / debits / non-business credits by month, sample-date and daily balances, opening and closing balance, ABB, adjusted BTO, each EMI and salary credits (both marked *inferred*), returns, and possible duplicate entries; from financial statements, line items checked to appear in the document. Each file is analysed once while it is unchanged.
2. A fast model picks the formula and, for each input, a fact, a quoted passage, a figure the user typed, or the previous calculation's value. It never calculates.
3. The app checks each pick (the quote is in the passage and the figure in the quote; the user's figure is in the message), drops what fails and says so, and shows two different values for one input as a **conflict** instead of choosing.
4. The app computes and the answer gives Result, Inputs (value, source, how sure, [D#]), Calculation (formula id, expression, method), Interpretation, Validation (reconciliation, inferred / OCR figures, rejected inputs, the formula's status) and Sources.
5. Follow-ups ("if the salary increases to ₹80,000", "exclude the personal loan EMI") recalculate from the saved inputs: changed values are labelled **hypothetical** beside the document's value, and the first result stays as it was. A new topic starts fresh.

**A policy uploaded to the chat**: its conditions (minimum income, CIBIL, maximum FOIR / LTV, age, experience, vintage, turnover, ABB, returns, loan amount, tenure; anything else as text) are read once per file and kept only when the policy's own words and threshold are quoted. Asked "what are the requirements", the answer shows them quoted; asked "is the customer eligible", the customer's figures (documents, the user's message, an earlier FOIR / LTV calculation) are compared by code:

| Status (Document Chat only) | When |
|---|---|
| Policy Match | Every condition is met by a stated figure |
| Conditional Match | Nothing fails, but something could not be verified, rests on an inferred or scanned figure, or applies to a customer type to confirm |
| Not Suitable | A condition fails on a stated figure |
| Unverified | No condition could be read, or none could be checked |

Missing information is "could not be verified", never a pass or a fail. The main Loan Assistant keeps its own statuses; `doc_policy.FROM_RULES_ENGINE` maps them (Strong Match → Policy Match, Possible – Credit Check Required → Conditional Match, Not Suitable → Not Suitable, anything else → Unverified). Two uploaded policies can be compared condition by condition. "Which documents are missing?" lists what each file is and, when the question names the loan type and profile, the admin's standard checklist.

**Financial statements asked about** ("calculate EMI eligibility, loan eligibility and all financial ratios",
"analyse these financials"): the whole analysis replaces the one-formula plan (a follow-up of an earlier
one-formula calculation stays with it; banking questions — ABB, BTO, bounces — go to the statement analysis).
- *Reading.* A long upload (an ITR bundle puts the statements after many pages of forms) sends the model the pages
  that look most like the statements, notes and tax computation, in their order, up to 40,000 characters. Lines
  printed with no total (interest as "bank interest" + "interest paid"; TDS, TCS, GST credit) are given as
  "9,910 + 31,753": the app checks each part is in the document and adds them. A figure read for two items is
  dropped when the balance sheet adds up only without it. The tax computation and the tax audit report's ratios
  are read too, in rupees whatever unit the statements print; a gross profit whose printed % does not match is
  not used.
- *Checks.* The profit and loss against the tax computation (and turnover against the tax audit report): a
  difference is a flag, and the **lower** profit is used for the ratios that use profit and for the repayment
  capacity until the CA reconciles it. Opening stock against the previous closing stock.
- *Answer.* An opening paragraph built from the app's strengths and concerns, then: 1 company and accounting
  checks (with the auditor's qualifications quoted from the document), 2 financial summary (every line item, each
  year, with an observation), 3 ratios with a reading (lender norms only as a named "common guide"), 4 repayment
  capacity (DSCR method on the average cash accrual, at DSCR 1.25 and 1.5), 5 illustrative loan amounts (14% /
  5 y unsecured, 12% / 7 y secured, 11% / 10 and 15 y LAP: placeholders, not quotes; the user's rate, tenure, DSCR,
  loan amount and existing principal repayments replace them) and the verdict, 6 credit concerns and the
  documents to ask for. Up to 7,000 answer tokens.

**Formula masters (added 2026-11-02).** The 9paisa formula workbooks (17 eligibility masters: PL, BL, HL, LAP, LRD, working capital, MSME/CGTMSE, RECHECKED, machinery, machinery refinance, construction equipment, medical equipment, CV, car, education, construction finance, builder project finance) are in the library as tested code, never as executable Excel. The workbook-by-workbook inventory, the 18 workbook mistakes that were *not* copied, and the four decisions are in `FORMULA_MASTERS_AUDIT.md`.
- *Formulas* (`app/rag/formula_masters.py`, arithmetic in `app/rag/calc_masters.py`): 121 more:
  - amortisation (EMI factor, reverse EMI, tenure and rate from an EMI, outstanding, part-prepayment, balloon, stress, flat-to-reducing, APR, schedule, NPV / IRR);
  - income programs (salaried, joint, variable pay, ITR net profit with optional add-backs, GST margin / multiplier, banking surrogate, professional receipts, EBITDA, rent, operating surplus, education);
  - obligations, FOIR and its variants, and LTV / LTC / DSCR caps;
  - the lowest-cap rule (`loan.indicative`), LRD, margins and asset / age gates;
  - BT, top-up, fees, net disbursal and refinance;
  - about 40 ratios, working-capital days, MPBF variants, drawing power (both creditor methods), CGTMSE screening, construction and project metrics, and education moratorium maths.

  Each formula has a hand-worked case, and the workbooks' QA sheets and default calculators are tests (`tests/test_formula_masters.py`). All are *Pending approval* or *Lender-configurable* until an admin approves them.
- *Products* (`app/rag/products.py`, formulas `eligibility.<product>`): 17 profiles. Each lists the caps whose minimum is the indicative loan, its gates and its illustrative defaults. Every cap within ₹1 of the lowest is named as binding.

  | Rule | How it works |
  |---|---|
  | Unsecured loans | LTV is never applied (PL, BL, unsecured professional) |
  | LTC | Only for self-construction and builder loans |
  | Builder funding need | Caps the loan |
  | Promoter shortfall | A funding gap; it never raises the loan |
  | Education | FOIR is tested on the EMI after moratorium interest is added to the loan |
  | Working capital | Drawing power, MPBF and the turnover method are shown side by side |
  | LRD | 90% of the mortgaged property's rent; existing EMIs are not subtracted |
  | DSCR | Cash = PAT + depreciation + interest, unless the documents or the user give CFADS |

  Gates: a minimum ticket, security not legally acceptable, and asset age at maturity or residual life. A missing input gives "To calculate this I need: …" with where it is usually found.
- *Lender parameters* (`app/rag/lender_params.py`; Admin console → Document Chat → Lender parameters): the FOIR, LTV, LTV bands by loan size, LTV by property type, LTC, minimum DSCR, caps and tenure used for a named lender.
  - They are seeded from the masters' lender evidence: 24 PENDING sets (HL, LAP, BL and machinery lenders) and 2 ILLUSTRATIVE CV samples.
  - An admin adds a set (a source is required) and approves the exact version they checked. An edit is a new version and goes back to PENDING. An illustrative set can never be verified.
  - Every lender number in an answer is labelled:

  | Label | Meaning |
  |---|---|
  | given | from the user or the documents |
  | lender policy (verified) | from a set an admin approved |
  | lender evidence, pending verification | from a set nobody has approved yet |
  | illustrative default, not a lender rule | from the workbook's example values |

  Nothing illustrative or pending is ever called a lender's policy.
- *Status* of an eligibility result:

  | Status | When |
  |---|---|
  | Unverified | Any lender number used is not from a verified set (an indicative figure is never a match), or a gate fails on unverified numbers |
  | Conditional Match | Every lender number used is from a verified set, and the request is within the limit. Credit, bureau, legal and document checks are still pending |
  | Not Suitable | Every lender number used is from a verified set, and the request exceeds the limit, there is no capacity, or a gate fails |

  A workbook's NUMERIC_PASS / "PASS - NUMERIC ONLY" is never shown.
- *Routing* (`app/rag/doc_calc.py`):
  - The planner sees at most 45 relevant formulas: the previous calculation's, those whose keywords the question uses, every product's eligibility formula for an eligibility question, and a core set.
  - An eligibility question goes to the named product's eligibility formula. If no product is named, the answer asks which loan it is.
  - A named product's eligibility ("machinery loan on these financials") is calculated even beside financial statements, whose line items are its facts. Other questions on financials keep the full analysis.
  - Lender numbers come only from the user, a passage or a fact. The AI never supplies them from its own knowledge.
  - Answers add **Binding constraint**, **Parameters**, **Status** and **Please provide**, and end with "Indicative calculation only…".
- *Number check:* a calculation answer that still has a figure the app did not compute, after one correction, is replaced by the app's own table (`meta.calc_template`).
- *To approve:*
  1. Formulas → check a formula's source, method and cases, then Approve.
  2. Lender parameters → check the source (circular, sanction terms, product page and date), then Approve.

  Neither approval makes an answer a sanction.

**Cost.** Only questions that look like a calculation, an eligibility check or a question about requirements call the fast model (one call to plan; for a policy, one more per file, once). Arithmetic adds no model cost. The planning prompt carries at most 45 formulas, however large the library grows.

## 9. GST analysis

`app/rag/gst.py`. A file is treated as GST when its text has at least four GST signs (GSTR form names, a GSTIN,
outward supplies, ITC, the tax heads, tax period, taxable value). A question about GST, turnover, ITC, tax liability,
returns or reconciliation, or a credit / loan question when there are no financial statements, gets the GST
analysis; one-formula calculations are not used for it.

**Reading.** A model reads each return or period of each file as printed (GSTR-3B, GSTR-1, GSTR-2B / 2A,
GSTR-9 / 9C, registration, challans, GST reports by period), 30,000 characters at a time, up to 8 parts per file
(the rest is reported as not read). A part never splits a return: parts start at a "Form GSTR" page, and a page's text
and tables stay together (a real 36-page file of twelve GSTR-3Bs lost a month and an ITC figure before this). The app then checks it: every figure must appear on the pages read, or it is
dropped and reported; figures printed without a total (tax heads, B2B + B2C) are added by the app after checking each;
every figure keeps its file and page / sheet, and pages that were OCR'd are marked. A value is *reported*, *zero*
(printed as zero), *unreadable*, *not shown* (the return has the table but not the figure) or *not applicable* (the
form has no such table); nothing missing is taken as zero. Each file is read once while unchanged.

**Turnover.** Total outward supplies = 3.1(a) taxable + 3.1(b) zero-rated + 3.1(c) nil / exempt + 3.1(e) non-GST,
of the categories the return shows; from a GSTR-1, net of its credit notes plus debit notes and amendments. Each
period comes from one return: the GSTR-3B, else the GSTR-1, else a GST report. Quarterly returns count as three
months. GSTR-9 / 9C are compared with the twelve months, never added. Per financial year: months counted, months due
with no return (never zero; a month's GSTR-3B is due on the 20th of the next month, later months are "not yet due"), total, taxable, average per month counted, highest and lowest month, and, for a part-year,
an annualised figure labelled an estimate. Growth: full year on full year, else over the months both years have.

**Duplicates and conflicts.** The same return in two files is counted once when the figures agree; when they
differ, both are shown and the period is left out of every total. Several GSTINs are reported as a concern, not
merged silently.

**Reconciliations** (each by matching period, with difference, %, and what the documents show; a difference is
"to explain", never called fraud or non-compliance):
- GSTR-1 (taxable + zero-rated − credit notes + debit notes ± amendments) against GSTR-3B 3.1(a) + (b);
  over 1% and ₹1,000 is "differs".
- GSTR-3B ITC available (4A) against GSTR-2B / 2A: above it is "claimed more than available: review".
- GST against the profit and loss (revenue from operations, §8 reader) for full years only; within 5% is "broadly
  consistent". A part-year is "not comparable".
- GST invoice value (supplies + tax) against all bank credits and business credits (the statement reader's
  classification, inferred), month by month; bank credits are never taken as GST turnover.

**Credit view.** A table of observations, each with its credit implication or the check to make (CREDIT VIEW):
positives (complete years, steady months, recent six months 15% or more above the six before, growth of 10% or
more, agreeing reconciliations, every GSTR-3B filed by its due date, returns current), concerns ranked by weight
(gaps between returns, unreadable or conflicting figures, several GSTINs, falling sales, variation over 35% of the
average, one month at twice the median or more, reconciliation differences, nil months, returns due after the latest
one, output tax ÷ taxable varying by 5 points or more, returns filed late (from the ARN date) and late fees) and
notes (no GSTR-1 to reconcile; GST shows neither collections nor profit). Months before the first return only make
the year a part-year, they are not a concern. A verdict (VERDICT) says whether the returns are enough to take the case
to a full appraisal, the main points to check, and which figure to use (the actual trailing 12 months; an annualised
figure only as provisional), and a lender's list of what to obtain before a loan amount. The PAN in the GSTIN tells
an individual (proprietorship) from a company or firm. GST turnover alone gives no loan eligibility, amount or
rating. A lender's turnover condition goes through the policy check (§8): each year's GST turnover is a fact
("computed from the returns" for a full year; a part-year and an annualised estimate are *inferred*, so they can
only give Conditional Match, never Policy Match or Not Suitable).

**Answer.** Short questions get a few lines. An analysis reads like a credit analyst's note: the result in one bold
line (HEADLINE: figure to the paisa, crore / lakh form, period, monthly average) and a one-line summary; business,
proprietor / legal name, GSTIN, source; Month-wise GST turnover (Month | Turnover | Output tax | Tax ÷ taxable |
Filed, with a Total row; the every-category MONTH-WISE TABLE only when categories, ITC or cash are asked); Turnover
by period (each financial year's part, the annualised estimate, latest 12 and 6 months); Tax and ITC when asked;
Reconciliation; Credit assessment (Observation | Credit implication / required check); "My credit view"; "Before
recommending a loan amount, obtain". An appraisal question with both financial statements and GST returns gets the
§8 financial analysis with a "7. GST analysis" section.

**Golden cases.** `evals/doc_chat_golden.yaml` → `gst` (12 cases) and three GST turnover policy checks, worked by
hand; run by `tests/test_doc_chat_golden.py` (needs approval like every golden run).

**Limits.** Invoice-level sales and purchase registers are not summed (only figures a document prints are used, so
a register's own totals or a summary sheet are needed). GSTR-1 tables are read as the totals the model is asked for
(B2B, B2C, exports, credit notes, amendments); unusual layouts may leave items "not shown". Reading costs one model
call per 30,000 characters of GST text, once per file.

## 10. Income and loan documents

`app/rag/income_docs.py`. A file is read as one of these when its text has the document's name and at least three
of its signs: **ITR** (ITR-1 to ITR-7, acknowledgement, computation of income), **Form 16**, **salary slip**,
**sanction letter**. A lender's policy mentions rates, tenures and fees too, but is not taken for a sanction letter.
Only the pages with these signs are read (an ITR bundle's financial statements are §8's), up to 4 parts of 30,000
characters per file; one model call per part, once per file while it is unchanged.

**Reading.** As with GST (§9): every amount, rate and tenure must appear on the pages read or it is dropped and
reported; figures printed without a total (TDS + advance tax + self-assessment tax) are added by the app; an item a
document does not show is "not shown", never zero; a tenure in years is converted to months; each figure keeps its
file and page, OCR pages marked. The same document in two files is counted once when the figures agree; a figure
that differs is a conflict and is not used. An ITR or Form 16 is placed by its financial year (AY 2025-26 = FY
2024-25); a slip by its month.

| Document | Figures read |
|---|---|
| ITR | Each income head, gross total income, Chapter VI-A deductions, total (taxable) income, exempt income, tax payable, taxes paid, refund, tax due, gross turnover (ITR-3 / 4) |
| Form 16 | Gross salary, section 10 exemptions, standard deduction, professional tax, income from salary, gross total income, deductions, taxable income, tax payable, TDS |
| Salary slip | Gross earnings, basic, total deductions, net pay, TDS, loan recovery |
| Sanction letter | Lender, loan type, date, amount, rate, tenure, EMI, processing fee |

**Checks (code).** Income heads against gross total income; total income against GTI less deductions (₹10, the
section 288A rounding); Form 16 income from salary against gross salary less exemptions, standard deduction and
professional tax, and against the ITR's salary for the same year (1%); a slip's gross less deductions against net
pay (₹2); a sanction letter's EMI against the EMI formula on its amount, rate and tenure (1%; the formula's EMI is
given, marked calculated, when the letter prints none). A difference is a point to check with its usual causes.

**Summary (code).** Latest gross total and taxable income, the monthly average (÷ 12), year-on-year growth when two
consecutive years are read (a fall of 10% or more is a point to check); latest and 3-slip average net pay (more than
25% variation is a point to check); Form 16 gross salary ÷ 12; the sanctioned EMIs, with the reminder that a
sanction does not prove disbursement. Every row says how it was computed.

**Use.** An income, tax, salary, EMI, eligibility or appraisal question in a chat holding these documents gets the
INCOME DOCUMENTS section; the answer keeps **From the documents**, **Calculated by the app** and **Observations**
apart. The figures are also facts for §8's calculations (`itr.*`, `form16.*`, `slip.*`, `sanction.*`), so "calculate
FOIR" can take the net pay from the slips and the EMIs from the bank statement and sanction letters.

## 11. Comparing documents with each other

`app/rag/cross_check.py`, built on §8's facts, so every figure keeps its document, page and status. Asked to
compare, reconcile, cross-check, verify or appraise, with at least two kinds of document in the chat:

| Comparison | How | "Consistent" within |
|---|---|---|
| Turnover by financial year | Books' revenue, GST total outward supplies (full years only; a part-year is listed as not compared), ITR gross turnover | 5% |
| Bank business credits vs GST | Month by month when the GST returns cover at least 3 of the statement's months; otherwise the statement's monthly average against the latest full year ÷ 12, labelled indicative | 0.70×–1.50× |
| Profit | ITR business income vs profit before tax in the books, same year | 10% (tax adjustments) |
| Salary | Each slip's net pay vs that month's salary credit in the bank | 1% |
| Obligations | Sanctioned EMIs vs bank EMI debits, matched by amount; unmatched on either side listed | 2% |

Bank business credits are total credits less those the statement reader classed as own transfers, loans, FD
closures, reversals and related parties (inferred); they include GST, which GST turnover excludes, and the answer
says so. A difference comes with its usual causes and what to ask for; the app never calls it fraud and never picks
one document's figure over another's. What could not be compared is listed as what to upload.

## 12. Large documents

**Every page is read; not every page is sent.** Extraction reads every page (OCR for pages without text) and the
app's readers work from the whole text: a bank statement's every transaction, whatever its size (tested to 1.1
million characters, 6,500 transactions, in under a second). Only the text *sent to the model* with a question is
limited.

**Manifest.** Each file's `manifest.json` (beside `text.txt`) holds the pages detected and read, the pages with no
text (blank, or a scan OCR could not read), OCR pages, tables, characters and chunks. Files read before it existed
use their "Page n" lines instead.

**Text per question, in the model's terms** (`app/rag/context_budget.py`). The setting is a ceiling in characters.
What is sent is the smaller of the setting and what fits the configured model: its context window (gpt-5: 400k
tokens, input capped at 272k; Groq gpt-oss: 131k), less the answer (up to 7,000 tokens), the instructions, the
conversation, the app's sections and a 2,000-token margin, at 3 characters a token (figures and tables tokenise worse
than prose; no tokenizer download is needed). `DOC_CHAT_MODEL_WINDOWS=model=tokens,...` adds or overrides windows.
The plan's allowance applies before this (a plan that cannot cover the text gets the best 12,000 characters).

| Setting | gpt-5 (primary) | gpt-oss-120b (fallback) |
|---|---|---|
| 100,000 | 100,000 sent | 100,000 sent |
| 200,000 | 200,000 | 200,000 |
| 300,000 | 300,000 | 300,000 |
| 1,000,000 | about 780,000 (the model's limit) | about 330,000 |

At gpt-5's published input price a full 300,000 characters is about 100k input tokens a question; the same
documents' follow-ups reuse the provider's prompt cache. Raise the setting only when users ask whole-document
questions of long files; totals never need it (below).

**A refused request** (Groq's tokens-per-minute limit, a context limit) is retried with what fits the smaller of the
primary and fallback models, then with the best 12,000 characters. The answer is marked `shrunk`.

**What each kind of question uses.**
- *Whole-period figures* (total credits, monthly turnover, ABB, EMIs, bounces, GST turnover): the app's analysis
  of every transaction / return, never the passages.
- *A lookup* ("EMI paid to Bajaj Finance", "the ₹26,511 debits", "payments to Vivek Sharma in July 2026"):
  every transaction is searched (`statement.find`): names matched with the narration's word breaks removed,
  amounts, months, and "paid to" / "received from" as debit / credit. MATCHING TRANSACTIONS lists them with their
  page and totals, up to 60 rows.
- *Several documents*: §11.
- *Anything else*: the passages, with the app's sections.

**Coverage, told to the model.** Every answer's DOCUMENT COVERAGE says, per file, the pages with no text, OCR
pages, whether the model has the whole text or so many passages from which pages, what the app's analysis covered
(all N transactions, their dates and pages), and any month or financial year the question names outside the
document's dates. Rule 10 of the instructions: never say the whole document was read when only passages were given.
The answer's meta keeps `budget`, `doc_chars`, `sent_whole` and `transactions_found`.

**Measured on the 63-page ICICI current-account statement** (102,893 characters of text; 113,904 with page labels):
511 transactions, all reconciled with the running balance; opening ₹3,53,219.36 + credits ₹5,13,33,654.72 − debits
₹5,02,54,335.72 = the last balance ₹14,32,538.36; pages 1–62 carry transactions. At the 100,000 setting it is
searched (passages); at 200,000 or more it is sent whole on both models. Its printed "available balance"
₹28,59,932.36 is ₹14,27,394 above the last balance (apparently the overdraft limit): reported, not reconciled.

**Limits.** Characters per token is an estimate (3.0); a provider may still refuse a request that fits. Lookups
read bank statements only (a GST or ITR question uses its reader). Only the financials reader selects pages (40,000
characters of a long upload, now noted in the answer); GST reads up to 8 parts of 30,000 characters per file and
income documents 8, each noting what was not read.


## 13. Load and cost (scaling phase 1)

What each question costs the server and the AI provider, cut without changing what is sent or how it is ranked:

- **Indexes kept in memory.** A question read a file's `index.chunks.json` / `index.vec.npy` five to seven times
  (its size, the search, the row match, the coverage...) and the next question read them again. The most recent
  32 files (at most 8 million characters of text) are now kept (`doc_chat_search.index`), keyed by the files'
  modification time and size, so a file read again gets a new entry; they are forgotten with the file
  (`doc_memory`, like the analyses).
- **Keyword statistics made once.** BM25 re-tokenised every chunk for each wording of the question (up to four)
  and again for the extra candidates; the word counts are now made once per file (`attachment_search.Terms`) and
  give the same scores. Each wording is embedded once for all the files, not once per file.
  Measured on a 1,600-chunk (300-page) synthetic file: loading and keyword search 0.86 s per question before,
  0.11 s for the first question after, 0.02 s for the next (the reranker, about 1 s on CPU, is unchanged).
- **Settings read from memory.** `store.conf()` opened the database on every call (several per request); the
  stored values are now kept for 5 s (`CONF_TTL_S`). A change in the admin console applies at once in this process.
- **OpenAI prompt cache.** The answer call carries `prompt_cache_key = doc-chat-<files signature>`, so the questions
  of a chat on the same files reach the same cache and the documents (the start of the prompt) are billed at the
  cached-input price. Only OpenAI's own API gets the key: never Groq, a partner's OpenAI-compatible endpoint,
  Anthropic or Gemini (`llm.cache_keyed`). Each answer records `input_tokens` and `cached_tokens`; the admin metrics
  show `input_tokens_p50` and `provider_cached_share` (cached ÷ input tokens).

### Phase 2, step 1: upload readers outside the web process

The queue is the database: an upload waits with status `uploaded`, and a reader claims it with one atomic update
(`store.claim_next`), so any number of readers share it and none reads a file twice. Claims are fair: a user whose
file is being read waits behind users with none (one user's ten 300-page scans do not hold everyone up).

| `DOC_CHAT_WORKER` | Who reads uploads |
|---|---|
| `inline` (default) | a thread of the web process, as before (woken at upload; also looks every 10 s) |
| `external` | the `doc-worker` containers (`python -m app.services.doc_chat_worker`); the web process reads only a file left waiting `DOC_CHAT_WORKER_FALLBACK_S` (120 s), so uploads never stall when no worker runs |

To switch on: `DOC_CHAT_WORKER=external` in `.env`, then
`docker compose --profile workers up -d --scale doc-worker=2` (and `docker compose up -d app` for the setting).
Workers share `./storage` (database and files) with the app, so they run on the same host for now; each takes one
file at a time (`--scale` sets how many in parallel; each needs ~1 GB and a CPU core for a 300-page file).
On `docker compose stop` a worker finishes its file for up to 45 s, otherwise puts it back in the queue.
The admin metrics show `processing.worker` and `processing.queue` (waiting, being read, oldest wait): a growing
`oldest_wait_s` means no worker is running or they are all busy.

### Phase 2, step 2: reranker service and shared rate limits

- **Reranker service** (`app/rerank_service.py`, compose service `reranker`): the same cross-encoder in its own
  process; requests arriving together are scored in one model run. Switch on with
  `RERANKER_URL=http://reranker:8100`. The app maps the service's raw logits exactly as before: measured on the
  real model, the scores are identical (max difference 0.0). If the service cannot be reached, the app scores with
  its own copy of the model for 30 s, then tries the service again (logged; the trace says which ran).
  Measured on the dev PC (8 cores), 20 users at once, 32 passages each: in-process 2.7-3.9 s, service 3.5-4.7 s.
  On one machine the service is not faster; what it buys is the web process's CPU and memory (one model for all
  web processes) and a reranker that can move to its own machine.
- **Redis rate limits** (`app/core/ratelimit.py`, compose service `redis`, no persistence): with
  `REDIS_URL=redis://redis:6379/0` a user's per-minute limit is one window across every web process. Redis down:
  the in-process limit applies for 30 s (logged).

Both, and the upload workers, start with `docker compose --profile workers up -d`; each is used only when its
setting is in `.env`.

### Phase 2, step 3: Document Chat records on Postgres

`DOC_CHAT_DATABASE_URL=postgresql://...` puts sessions, files, messages, events, settings and formula approvals in
Postgres instead of `var/doc_chat.db`, so several web processes, workers or servers share one set of records. Empty
(the default): the SQLite file, as before. The files themselves stay in `DOC_CHAT_DIR`. The main database (users,
chats, billing, usage) moves with `DATABASE_URL` (step 4); the search indexes stay SQLite on each server.

`app/services/sqldb.py` gives Postgres connections SQLite's interface (`?` placeholders, rows by name or position,
iterated as values), from a pool of `DB_POOL_SIZE` (20) per process; the schema is created once under an advisory
lock. SQL in the store is written to run on both (`RETURNING id`, `ON CONFLICT ... DO UPDATE`, `CASE` in `SUM`).
On Postgres, upload claims use `FOR UPDATE SKIP LOCKED`: measured with 4 processes and 200 waiting files, each file
was claimed once and the work split 53/59/44/44 (without it, three processes lost every race and stopped at 2-4).

To switch on: DEPLOY.md section 11 (both databases, one copy script, `scripts/migrate_to_postgres.py`; compose
service `postgres`, data in the `pg_data` volume, not published; the nightly backup dumps it).

Tests: `TEST_POSTGRES_URL=postgresql://... pytest` runs the whole suite on that database (emptied at the start of the
run, Document Chat's tables before each test: a database kept for tests only).

### Phase 2, step 4: the main database on Postgres

`DATABASE_URL=postgresql://...` moves what `AUDIT_DB` holds: accounts, login sessions, chats, billing (plans,
subscriptions, payments, charges, webhooks), the usage ledger and reservations, BYOK keys, the audit log, feedback,
ads, document checklists, recommendations and RAG traces / golden tests. Every module that opened the file now asks
`db.postgres()` first (`accounts`, `audit`, `feedback`, `ads`, `rag_debug`, and `db.connect` for billing, usage,
commercial, byok, doc_checklist).

What `app/services/sqldb.py` translates, so the existing SQL runs unchanged: `PRAGMA table_info` (the startup
column checks) from `information_schema`, other PRAGMAs ignored; DDL and scripts under a schema lock with
`ADD COLUMN IF NOT EXISTS` (several processes starting together); `BEGIN IMMEDIATE` as `BEGIN` plus one database-wide
advisory lock; `LIKE` as `ILIKE` (SQLite ignores case); bool and datetime parameters stored as SQLite stores them.
What was rewritten to run on both: `lastrowid` -> `RETURNING id`, `INSERT OR IGNORE` -> `ON CONFLICT DO NOTHING`,
`sqlite_master` -> `sqldb.table_exists`, `SUM(MAX(a, b))` and `SET x=(id=?)` -> `CASE`, a `GROUP BY` missing two
columns, an alias `day` without `AS`, the upsert's ambiguous `input_tokens=input_tokens+...` (now
`usage_totals.input_tokens`), the ledger's append-only triggers (a PL/pgSQL trigger on Postgres), BYOK's
`zeroblob` erase (on Postgres the old row version stays on disk until VACUUM; the key in it is encrypted).

Measured: the 1,201 unit tests pass on SQLite and on Postgres 16. 4 processes x 50 read-then-write transactions
through `db.transaction()` ended at exactly 200 (no lost update). The local `audit.db` (4,609 rows, 32 tables) and
`doc_chat.db` (275 rows) copied with every count matching; 13 old `rag_traces` rows from a manual test on 2026-10-08
had `user_id='probe'` (text in a number column) and are copied with an empty user. The app then served every page
that reads them (chats, usage, billing console, users, ads, RAG traces, Document Chat) for each of the 3 accounts.
## 14. Which evidence a question gets (hybrid strategy)

Decided 2026-10-23. Every question, a follow-up included (after it is rewritten as a standalone question), is routed
by `app/rag/doc_route.py` before anything is searched:

| Route | Questions | Evidence |
|---|---|---|
| **Whole-period** | totals, averages and month-by-month figures over a statement's period: turnover / BTO, ABB, credits, debits, inflows, monthly summaries, bounce counts, a summary of a bank statement; a reconciliation across documents | The app's analysis of **every transaction** of **every** bank statement (`statement.analyse`), the combined banking of several statements (`statement.combine`), and the cross-document checks (§11). Passages: 12,000 characters, only for citing. Rule: never add up, count or average figures from passages. |
| **Whole-document** | summaries and overviews (not of a bank statement), comparisons of documents | The files whole when they fit "Document text sent per question", else an even spread over each file. |
| **Specific** | everything else: a rate, a clause, a date, one figure, a transaction | The most relevant passages up to "Passages for a specific question" (30,000). |

**Widening a specific question.** Before answering: when the best passage's reranker score is under 0.2, the search
is widened at once to "Document text sent per question" (`expanded: weak_evidence`). After answering: when the model
says "I couldn't find this in the attached documents." and more text is available, the search is widened (with other
wordings of the question) and the question answered again; the screen replaces the first answer
(`expanded: not_found`). That second call happens only on a miss.

**Several statements** (two accounts, or one account in several files): each statement's analysis is sent, named by
its file, and a COMBINED BANKING section adds them up month by month: credits per account, combined credits and
debits, combined business credits (own-account transfers are not business credits, so money moved between the
holder's accounts is not counted twice as turnover), combined gross and adjusted BTO, and the combined ABB (the
accounts' monthly ABBs added, as lenders do for consolidated banking) over the full months every statement covers.
Before 2026-10-23 only the first statement was analysed.

**How a bank statement answer is laid out** (`Analysis.doc_section`, `statement.DOC_RULES`; Document Chat only, the
Loan Assistant keeps `Analysis.section` and `statement.RULES`): a one-line view with the ABB, the source file and
pages, the account and period, then **ABB calculation** (every calendar day's closing balance, a day without entries
carrying the last balance: full period, latest 180 and 90 days, last six and three complete months), **Month-wise
banking** (ABB, credits, debits; part months marked), **Banking summary** and **Credit perspective**. BTO, cheque, EMI
and overdraft tables are added when the question names them; the summary always carries their headline figures.

- The daily ABB is for presentation. The sample-date ABB (5th, 10th, 15th, 20th, 25th, last day) is still the figure
  given to calculations, lender checks and cross-checks, and it is a row of the banking summary.
- The view and the signals are computed in `_credit_view`, so the model only presents them. Liquidity: closing below
  ₹5,000 (`LOW_BALANCE`) on 50% of days or more is weak, 25% or more is moderate. An account with a limit or overdrawn
  days is read on those instead. Other signals: last complete month's credits down 30% or more on the month before,
  credits of ₹20,000 or more (`PASS_THROUGH_MIN`) paid out within a day for the same amount, minimum balance charges.
- "All N transactions reconcile" is said only when no line failed the running balance and the printed totals agree.

**A statement whose transactions cannot be read** (a scan, an unusual layout) gets the whole-period route without
data: the files go whole when they fit, and the model may give only totals printed in the statement itself; it says
a computed total needs a readable statement. It never totals a sample.

A plain whole-period figure ("What is the ABB?", "total turnover") is the statement analysis, not the one-formula
calculation plan; a formula (FOIR, DSCR, eligibility), a what-if or an explicit "calculate" still gets the
calculation (§8), whose facts come from the same full analysis.

Measured on the real 63-page ICICI statement (113,904 characters, 511 transactions), no model calls:

| Question | Route |
|---|---|
| Give me a monthly summary / What is the total turnover? / What is the ABB? / How many bounces? / Summarise this bank statement | whole-period |
| What was the balance on 15 June? / Who is the account holder? / Find the EMI paid to Bajaj Finance | specific |

"Give me a monthly summary" was before answered from 64 passages (41,846 characters) and **no** statement analysis
("monthly" was not one of the analysis words), so the model added up passages. Now: the monthly table from all 511
transactions (₹4,79,33,655 credits over the six full months Apr–Sep 2026, the part month 1 Oct shown apart) and
13 passages (9,875 characters) to cite.

Each answer records `route`, `route_reason`, `statements`, `search_chars` and `expanded` in its meta, and `route` /
`expanded` in the `answer` event. Tests: `tests/test_doc_route.py`.

## 15. Customer case memory and replaced files

Added 2026-11-03. **One customer per Document Chat**: a chat's files are one customer's, so their figures never mix
with another's. "Analyse another customer's documents" is answered with a pointer to a new chat.

**Customer case** (`app/rag/case_memory.py` with `single=True`, stored by `app/services/loan_cases.py` as
`doc:<chat id>`). What the partner *types* is kept for the whole chat, not only the last few messages: the loan type
("eligible for a LAP loan?"), income, CIBIL, existing EMI, property value and so on.
- A message that only gives details ("Customer's CIBIL is 720.") is noted by the app: no model call, no search.
- A correction ("Correction, income is 2 lakh") replaces the value; the old one stays in the case history. "undo"
  takes back the last change. A what-if ("What if CIBIL is 780?") is a scenario for that answer and is never stored.
- Naming another loan type changes this customer's loan type (the answer says so).
- Every answer gets a CUSTOMER CASE section, marked as typed by the partner and not evidence. A calculation gets the
  typed figures with the question, so the formula engine uses them beside the documents' own facts; where they
  differ, both are shown (§8). The documents' figures are **not** stored in the case: they are read from the files
  (`doc_calc.facts`), so nothing outlives a deleted file.
- An earlier calculation is found again when the question refers back to it ("recalculate the FOIR with ..."), even
  with other answers in between (`doc_calc.earlier_calc`).
- An identical question is reused only while the case is unchanged (`meta.case`), so "Calculate FOIR" after a
  corrected income is computed again.
- The chat's composer shows the case's subject (loan type, customer type; never figures), restored on reopening.
  The files each answer used are saved in `meta.used_files` and shown to **admins only**, like sources.

**Replaced files** (`app/rag/doc_versions.py`). Each ready file gets a fingerprint read by code: a bank statement's
account number (last 4 digits) and first and last transaction dates; an ITR's PAN and assessment year; a GST return's
GSTIN, form and tax period. A newer file of the same kind and account / PAN / GSTIN whose period overlaps (or is the
same return period) is suggested above the composer: **Replace older** (the older file stays, marked "Replaced", and
answers stop using it; **Use again** in the Files panel brings it back; removing the newer file brings it back too)
or **Keep both** (no more suggestion). Until the partner decides, answers get a FILE VERSIONS note that the periods
overlap and may be counted twice. The same account for different months is two statements, not a replacement.
Earlier answers are never changed. API: `POST /api/doc-chat/sessions/{id}/files/{fid}/replaces|keep-both`
(`{"other": older id}`), `POST .../files/{fid}/use-again`. Tests: `tests/test_doc_case_memory.py`,
`tests/test_doc_versions.py`.

**Documents of different people.** The same fingerprint names whose document it is: a statement's account holder,
an ITR's PAN, a GST return's business (the PAN inside its GSTIN). Two documents *of the same kind* for different
people (two PANs; two holders with fewer than two names in common, so "R K SHARMA" and "RAJESH KUMAR SHARMA" are one
person but "AMIT PATIL" and "SUNITA PATIL" are two) are flagged above the composer: **Same case** (a co-applicant's
document: both stay, answers keep each person's figures apart and add them only for joint figures) or **Not this
customer** (the file is removed from the chat, with the usual Undo, and the partner is pointed to a new chat). Until
then answers are told not to add the two people's figures together. Documents of different kinds are not compared (a
company's GST return and its director's ITR). Choices are kept in `doc_file_people`, deleted with the chat. API:
`POST /api/doc-chat/sessions/{id}/files/{fid}/same-case` (`{"other": earlier file id}`).

**Which lenders can fund this customer** (`app/rag/doc_lenders.py`). "Based on these documents, which banks can
provide LAP?" builds the customer profile and matches lenders the way New Chat does: the RM lists for the loan type
and city (`bankers.find`) and the rules engine for each of those lenders (`lender_eligibility`). No knowledge-base
passage is searched and no lender is said to approve.
- The profile takes what the partner typed first, then the documents' figures, each shown with its source and
  status: monthly income from salary slips (read) or the statement's salary credits (inferred), or for a
  self-employed customer the latest ITR's total income / 12; EMIs from sanction letters or the statement's EMI
  debits (inferred); turnover from a full year of GST returns or the ITR. **Bank credits are never income or
  turnover.** Employment is inferred from the documents only when the partner did not say it.
- A lender that passes its loaded rules on an inferred figure is shown as a **conditional** match, never a policy
  match. Lenders whose rules are not loaded are named without any conclusion, unless they have approved values.
- **Approved lender values** (`fact_search.for_lenders`): for the matched lenders, the admin-approved policy facts
  in force today (ROI, minimum CIBIL / income, FOIR, LTV, maximum amount, tenure, processing fee) as a table:
  each value checked against the profile ("Meets / Does not meet", by the app), the EMI at the lender's rate when
  the loan amount and tenure are known, the source document or official page, and "Check with the lender" when the
  lender's official page has changed or no longer states the value (institution monitor). Values for the other
  employment type or another loan-amount slab are left out; regulator ceilings are not lender values. A value met is
  one criterion met, never an eligibility.
- Without a loan type or a city the app asks for them (and shows what the documents gave so far), with no model call.
- The answer has the sections Customer Financial Profile, Document-Based Findings, Lender Policy Findings,
  Eligibility Gaps, Additional Documents Required and Recommended Next Steps. Each answer's meta keeps `lenders`
  (loan type, city, each lender's outcome, the inferred fields). Tests: `tests/test_doc_lenders.py`.

**PDF reports** carry a "Customer case" section when the chat has one: the details the partner had typed **as they
stood when that answer was written** (`LoanCase.as_of`, from the case history), so a report of an older answer never
shows a later correction. It is labelled as typed by the partner, not read from the documents, and is shown to
everyone (it is the partner's own input); sources and the document trail stay admin-only. A chat without a case keeps
the report's earlier layout.

## 16. AI Intelligence in Document Chat

With `AI_ENGINE=on` (off by default; see [AI_INTELLIGENCE.md](AI_INTELLIGENCE.md)):

- **Response Instructions** go under "RULES FOR THIS QUESTION", after the documents, so the provider's prompt cache keeps
  working. The system prompt does not change.
- **Saved answers** are reused only while the published rules are the same (`rules` in the answer's meta, beside `case`).
- **Lender matching** is ordered by eligibility band, then any preference rule. Figures read from documents keep a lender
  at Conditional at best.
- **The lender check** runs only on lender-matching answers. Elsewhere a rate belongs to the user's own document, whose
  pages do not always name the lender. A failed check gets one rewrite (one extra model call, only on failure), then the
  line is removed.
- **The status** is kept in the answer's meta (`verification_status`) and sent with the `message` event. It stops at
  Conditional, because Document Chat checks figures, not each statement.

Document Chat still never searches the knowledge base. Tests: `tests/test_validator.py`, `tests/test_response_instructions.py`,
`tests/test_ai_security.py`.
