# Urban Money Loan Copilot

An internal tool for loan channel partners (DSAs). The partner describes a case in one line or answers
questions one at a time. The copilot checks the case against every lender program for that loan type and
recommends a lender, program, Banker/RM and Urban Money Code. It shows the reasoning as a lender-by-lender
comparison and answers follow-up questions about the result.

**Design rule: the rules engine decides, the LLM explains.** The status, lender, contacts and codes always
come from structured policy data and deterministic checks, never from the LLM. The LLM only phrases the
explanation, reads free-text notes, and answers follow-up questions.

Stack: FastAPI, LangGraph, Groq, HuggingFace embeddings, Pinecone or in-memory vector store, Tavily, SQLite,
React + Vite frontend (plus the original plain HTML/JS page at `/classic`), Docker, pytest.

## How a case flows

```text
Free-text note  ──(LLM extracts fields, validated)──┐
Question by question (critical questions first) ────┴─> case sheet ─> "enough information" gate
                                                                          │
check_case ──missing──> More Information Required                          ▼
   │ ready
compute_eligibility (income source per loan type)
   │
match_policies (rules engine over data/policies/*.yaml)
   ├─ programs found ─> retrieve_evidence ─> explain (LLM, or template)       source: structured_policy
   └─ none ─> build_query ─> retrieve_kb ─> grade_kb
                 GOOD ─> recommend_from_text (capped at "Possible")           source: private_kb
                 WEAK ─> rewrite_query ─> retrieve_kb (once)
                 WEAK again ─> search_web ─> web_guidance (no lender named)   source: web_general
```

Statuses: **Strong Match**, **Possible - Credit Check Required**, **Not Suitable**, **More Information Required**.

Each check is pass, fail, deviation, unknown or warn. The rules engine sets a program's status like this:

| Check results | Program status |
|---|---|
| any **fail** | Not Suitable |
| any **deviation** or **unknown** | Possible - Credit Check Required |
| all pass | Strong Match |
| **warn** (stale or sample policy) | shown as a concern, status unchanged |

The agent's steps stream to the screen as they happen (server-sent events).

## Setup

```bash
python -m venv venv && source venv/bin/activate     # Windows: venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                  # add GROQ_API_KEY (and TAVILY_API_KEY if wanted)
python ingest_sample_kb.py                            # only needed with Pinecone
python sync_urban_money.py                            # first index of data/URBAN MONEY (the app also syncs at startup)
python run.py                                         # http://127.0.0.1:8000  (API docs at /docs)
```

### Frontend (React)

The React app lives in `frontend/` and needs Node 20.19+ or 22.12+.

```bash
cd frontend
npm install
npm run build        # writes frontend/dist; FastAPI then serves it at http://127.0.0.1:8000/
npm run dev          # or: live-reload dev server on http://127.0.0.1:5173, proxying /api to :8000
```

Without a build, `/` shows the original HTML/JS page, which is always available at `/classic`.

The React app is a chat workspace in the style of ChatGPT:

- **Accounts.** Users sign up and log in with email and password. Each user sees only their own chats.
- **One chat per loan case.** Describe the case in your own words, or pick the loan type and answer one question
  at a time. Option questions show as chips, with Back and Skip where allowed. The case sheet (right panel) shows
  every answer and has Change links. When there is enough information, **Find suitable banks** runs the agent.
  Its steps stream into the chat, and the result (with the comparison table) appears as a reply. Follow-up
  questions about the result, or questions to the knowledge base, use the same composer (switch with the
  mode button).
- **Car Loan intake.** Picking "Car Loan" starts a dedicated intake (`app/rag/car_intake.py`) that follows the car
  loan flowcharts in order. It asks the basic details, then New / Used / Refinance-top-up, salaried or
  self-employed (and ITR or no-ITR), the residence profile, personal or commercial use, credit history, and the
  documents and consistency check. A skipped question is an open item: the case sheet shows **Not complete**
  with what is missing, who will provide it and by when, and **Find suitable banks** stays off until the case is
  complete. Documents still to come are recorded with an owner and date. Answers that do not add up (loan above
  the on-road price, EMI above what the customer can afford, outstanding above the valuation, …) must be
  reviewed with the customer before matching. The requirement files the case under the products the lender
  policies use: New Car, or Used Car (used purchase and refinance).
- **Streaming answers.** Questions ("Ask anything", or follow-ups about a result) go to `POST /api/chat/stream`
  (server-sent events). The chat shows the real retrieval steps as they happen (searching the knowledge base,
  reading N documents, preparing the answer), then the text arrives token by token from the model with a
  cursor, rendered as Markdown (tables, lists, code blocks with syntax highlighting and Copy). Sources appear as
  cards when the answer is complete; click one to see the passage the answer used (admins can also download
  the file). Stop cancels generation and keeps the partial answer. Answers have Like, Dislike, Regenerate (in
  place, no duplicate question) and Copy. A failed request shows Try again; a stream that breaks off keeps
  the partial text and offers Continue (the model picks up where it stopped) or Retry. Auto-scroll follows the
  answer until you scroll up; a ↓ button jumps back to the latest content.
- **Attachments.** The + button attaches up to 5 files (PDF, Word, Excel, CSV, text, images with OCR) to a
  question. Their text is extracted on the server, kept per user (`ATTACHMENT_DIR`) and added to that question's
  prompt only; attachments never enter the shared knowledge base.
- **History.** Chats save automatically after every turn, including answers, sources and feedback. The sidebar
  groups them by date and lets you search (titles and message text), pin, rename, archive, delete and reopen them.
- **Admin console** (admins only): usage overview, users (change role, disable or enable, reset password,
  delete, add), the knowledge-base documents (below), an activity log, and the earlier policies and audit tools. The activity log records actions
  such as logins and recommendation outcomes. It never stores case details.

Old saved-case links (`/?case=ID#t=TOKEN`) open that case in a new chat. The original page at `/classic` is
unchanged and still uses `ADMIN_API_KEY` for its admin tools.

### Managing knowledge-base documents (Admin console, Knowledge base tab)

The documents behind the copilot's answers are the files in the Urban Money folder (see below). The Knowledge
base tab manages that folder from the browser:

- **Upload** files by drag and drop or a file picker (up to 50 at a time, `KB_UPLOAD_MAX_MB` each, default 50),
  optionally into a subfolder. Every upload is **checked first** (`app/services/kb_staging.py`): text extracted,
  sections counted, exact duplicate (SHA-256), and the existing documents it may be a new version of (file name,
  document type, bank / product, content overlap; the month in the name, e.g. "AUG 26", becomes the version label
  and effective date). A file that matches nothing is added at once as a new document. A possible new version, an
  exact duplicate or an image waits under **Review uploads**: *Activate* (the current version is archived and
  kept for rollback, the new one becomes ACTIVE in one step; the database allows only one ACTIVE version per
  document), *Add as new document*, or *Reject*. Nothing waiting for review is searched.
- **Compare versions** before activating (`app/services/kb_review.py`): table rows are matched on their key
  columns (e.g. BANK NAME) and each changed cell is shown old → new, with rows added and removed; text is diffed
  line by line, and every figure found in only one version is listed. *Details* compares any earlier version with
  the active one.
- **Knowledge tests**: golden tests (RAG quality tab) whose expected document is this document must find their
  expected answer in the new version. If any fail, activation is refused until the admin chooses *Activate
  anyway* (recorded in the version note). The full golden run follows automatically after activation.
- **Verified text for images and scanned PDFs** (`app/services/kb_verify.py`, checks in `app/services/ocr_review.py`):
  documents read by OCR are marked *OCR · not verified*. *Verify text* shows each scanned page as the OCR saw it,
  with the flagged text boxed on the image, and a checklist the admin must tick before saving: every page
  ("I compared this page with the original"), OCR boxes below `OCR_LOW_CONFIDENCE` (0.85), boxes too uncertain to be
  indexed at all, figures that look misread (letters run into a figure, as in "RO18.50%" for "ROI 8.50%"; O / I / l
  inside numbers; percentages above 100; two decimal points), pages where OCR found no text, and every figure on
  which OCR and an independent **second reading** by a vision model disagree. The second reader is
  `OCR_SECOND_READER` = auto (OpenAI `gpt-5` when `OPENAI_API_KEY` is set, else Groq `VISION_MODEL`), openai, groq or
  off; it reads at most `OCR_SECOND_READER_MAX_PAGES` pages per document (paid: one vision call per page, run once per
  file content when an image upload is checked or the screen is first opened; *Run checks again* repeats it). Its
  transcription can be used as a page's text (its Markdown tables become table rows, like a spreadsheet's).
  Saving is refused while the checks run, while an item is unticked, while `[unreadable]` markers remain, if
  suspicious figures were not accepted, and if someone else saved after the screen was opened. For a PDF with real
  text pages, only its scanned pages are edited and replaced; for an image or a fully scanned PDF the verified text
  replaces the whole extraction. The verified text is used for search, answers, previews and comparisons (the
  original stays the document's file); every earlier verified text is kept in its history. An uploaded image waits
  for review until its text is verified; an image OCR cannot read can be rescued by typing its text. Removing the
  verified text goes back to OCR. Chunks carry `extraction` = text / ocr / verified. `OCR_REVIEW=false` turns the
  checks off.
- **Source priority** (*Details* > Source priority): each document has a source type (Official policy 100,
  Payout sheet 90, Rate sheet 90, Code book 85, Internal reference 70, Reference 50, Old document 30, FAQ 20),
  by default from its document type; admins can set the type or a custom priority (applies at once, no
  re-indexing). Unverified OCR text counts 20 lower, a version past its effective-until date 30 lower. Retrieval
  orders evidence by it (and favours the document type the question asks for: payout → payout sheets), and every
  passage in the prompt shows its authority, dates and text quality; when passages disagree the higher priority
  applies, equal priorities are reported as a conflict. The model never decides authority itself.
- **Change history**: an audit log of every knowledge-base change (upload, add, activate, reject, process,
  remove, archive, restore, delete, rollback, merge, verify, metadata and priority changes) with who, when,
  document and version; searchable in the Knowledge base tab and per document under *Details*.
- **Historical search** (*Test retrieval* > Historical): keyword search over archived versions, for audits.
  Users' answers only ever use ACTIVE versions.
- **Possible duplicates** scans the documents already in the folder (e.g. Code Book-3, -4, -5); keep the current
  one and the others become its archived versions. Files copied into the folder directly are added as they are.
- **Processing** (text extraction, OCR, chunking, embeddings, keyword index) runs in a background job queue, one
  job at a time, so uploads, reprocessing and syncs never overlap. The page shows live progress.
- **Status per file**: indexed, keyword index (very large lists), not processed (new or changed on disk),
  queued, processing, failed (with the error), unsupported type, too large. Filter by status or folder, and
  search by name.
- **Actions**: preview the text the copilot reads from a file, download the original, reprocess, archive,
  restore, or delete. Reprocess, archive and delete also work on a multi-row selection.
  **Process new and changed** picks up files copied into the folder by other means.
  **Rebuild everything** re-reads and re-indexes every file.
- **Archive** moves a file to the folder's hidden `.archive` subfolder, which sync ignores, and removes it from
  the index. Restore puts it back.
- **Test retrieval** runs a question through the same hybrid search the copilot uses, to confirm that a
  document is found.

Every upload, reprocess, sync, archive, restore and delete is recorded in the activity log.

### Accounts and security

- The **first account registered becomes admin**. Any email listed in `ADMIN_EMAILS` also becomes admin when it
  signs up. Admins can promote other users. The app always keeps at least one active admin, and an admin
  cannot demote, disable or delete their own account.
- Passwords are hashed with scrypt (standard library). Sessions are random tokens in an `HttpOnly`,
  `SameSite=Lax` cookie (also `Secure` when `APP_ENV=production`). Only a hash of each session token is stored.
  Sessions last `SESSION_DAYS`. Disabling a user or resetting their password signs them out everywhere.
- Every conversation query is filtered by the owner's user id. Requesting another user's chat returns 404.
- Login and sign-up have a separate rate limit (`AUTH_RATE_LIMIT_PER_MIN` per IP).
- Set `ALLOW_REGISTRATION=false` to close public sign-up. Admins can still add users in the console.
- Staff endpoints (`/api/ingest`, `/api/policies`, `/api/audit`, `/api/kb/*`) accept a logged-in admin or
  the `X-Admin-Key` header.
- Accounts, sessions and chats live in the same SQLite file as the audit log (`AUDIT_DB`).

### Keys and fallbacks

- **Without `GROQ_API_KEY`** the app still works in rules-only mode. Lender matching, comparison and
  template explanations work. Free-text intake, follow-up chat and text-only recommendations are disabled.
- **`VECTOR_STORE=local`** (recommended) keeps the vectors in one file (`VECTOR_INDEX_PATH`, default `var/vectors.npz`)
  and searches them in memory: exact cosine search, a few milliseconds, no network (Pinecone queries stall now and
  then for 8-45 s). The sync keeps it up to date and saves it after each change; at startup it re-indexes any file
  whose vectors are missing from it (e.g. an older backup restored). A running app checks for a newly saved index
  on each search and loads completed imports automatically, without a restart or a user selecting files. It keeps
  unsaved in-process indexing work and the last valid snapshot if a replacement cannot be read. Normal loan
  questions also search the structured tables and banker directory automatically; sources and pending approval
  remain attached to the retrieved evidence. `python migrate_to_local_vectors.py` copies the
  vectors from Pinecone once, without re-embedding. See [app/rag/localvectors.py](app/rag/localvectors.py).
- **Without `PINECONE_API_KEY`** the app builds an in-memory KB from the Urban Money folder, `data/sample_kb/`
  and earlier uploads at startup (re-embedding everything on each start; OCR results are cached). Set the key to use Pinecone; the index dimension 384 matches `BAAI/bge-small-en-v1.5` (changing `EMBEDDING_MODEL` re-indexes every file once at the next sync).
- **Without `TAVILY_API_KEY`** the web step is skipped.

Run the tests (no API keys or network needed): `pytest`.
Run the golden cases through the full agent with your real configuration: `python -m evals.run_evals`.

## Urban Money knowledge base (primary source)

Every document in `data/URBAN MONEY/` (found case-insensitively, or set `URBAN_MONEY_DIR`) is part of the
knowledge base, including subfolders. No file names are hard-coded: drop a file in, remove it, or replace it,
and the next sync picks it up.

| Format | How it is read |
|---|---|
| PDF | Text layer per page; pages with no text (scans) are OCR'd |
| DOCX (DOC via LibreOffice if installed) | Paragraphs and tables |
| TXT, MD | As text (WhatsApp exports included) |
| CSV, XLS, XLSX, XLSM, XLSB | Every sheet; each row becomes `Header: value \| ...`, title rows are kept as context |
| JSON | Flattened to `key.path: value` (a list of objects becomes one row per object) |
| HTML | Visible text (scripts and styles dropped) |
| VCF | Contact name, phone, organisation, email |
| PNG, JPG, WEBP, BMP, TIFF, GIF | OCR (RapidOCR, runs locally, no system install needed) |

Audio, video and other formats are listed as skipped. Every chunk starts with `Source: <file> | <sheet/page>`,
because file names often carry the lender, product or RM.

**Sync** runs at startup (`KB_SYNC_ON_STARTUP`), from `python sync_urban_money.py [--full | --dry-run]`, or
through `POST /api/kb/sync`. It hashes each file and, in Pinecone, indexes new files, re-indexes changed ones
and deletes the vectors of removed ones; chunk ids are deterministic, so an interrupted sync is safe to rerun.
Extracted text is cached by content hash in `KB_CACHE_DIR`, so OCR runs once per file. `GET /api/kb/status`
lists every file with its status, chunk count and any error.

**Retrieval** is hybrid. Urban Money chunks rank ahead of other sources, and exact terms in a question
(pincodes, DSA codes, phone numbers, quoted names) are also matched in a local SQLite full-text index
(`KB_INDEX_DB`), which finds rows in large sheets that embeddings miss. The recommendation agent, the
follow-up chat and `POST /api/kb/ask` all treat these documents as authoritative and cite file names.

## Grounded answers: the RAG pipeline

Knowledge-base answers must say what the documents say, not what the model thinks. Every question in the
chat (and `POST /api/kb/ask`, `POST /api/chat`) goes through the same pipeline:

```text
question ─> understanding: banks, products, the fact asked for (max amount, ROI, FOIR, LTV, CIBIL, code, ...)
         ─> rewriting: follow-ups are resolved from the conversation ("What about HDFC?"); conversational questions
            are rewritten by the fast model, which may not add banks, numbers or codes (checked; else rejected);
            precise questions are searched as written
         ─> hybrid search per query: vectors + BM25 keywords + exact terms (codes, pincodes, phones)
         ─> fusion (reciprocal rank) ─> metadata filtering: ACTIVE versions only, other banks' documents dropped,
            other products demoted
         ─> reranking of the top 20 (local cross-encoder; lexical fallback) ─> top 6 above the relevance threshold
         ─> evidence check: relevant passages, the bank covered, the asked-for fact present with a value
              insufficient ─> search again, wider (once) ─> still insufficient ─> "I couldn't find this information
              in the available knowledge base." (the LLM is not asked)
         ─> table lookup (app/rag/lookup.py), for list / contact / code / payout / "how many" questions: every
            spreadsheet row matching the bank, product and other words of the question (e.g. the city), counted
            in code, goes first as [S1].. (passage search alone sees only 6 chunks and cannot count rows)
         ─> strict grounding prompt (app/rag/grounding.py, versioned) with numbered passages [S1]..[S6]
         ─> answer ─> citations mapped back to the exact passages (document, page, section, version)
         ─> figure check: every amount, percentage, code and number in the answer must appear in the sources
            (₹50 lakh = 50,00,000); a failing answer is rewritten once with the problems pointed out (kept only
            if it has fewer); anything still unmatched is shown to the user as "check before use"
```

**Extraction keeps structure.** PDFs keep page numbers, headings (font size / bold), tables (as rows) and drop
running headers and footers; Word keeps its heading hierarchy, lists and tables in order; Markdown and HTML are
split by heading. Every chunk starts with a context header (file, page, document title, bank, product, version,
section) and carries the same fields as metadata (`document_id`, `version_id`, `bank`, `product`, `category`,
`section`, `page`, `chunk_index`, `status`). Changing the chunker (`CHUNKER_VERSION`) re-indexes every file once.

**Versions.** A document is one logical source ("Payout Sheet") with versions that may have different file names
("215 PLUS APRIL 2026 PAYOUT SHEET.xls" → "AUG 26 PAYOUT SHEET.xls"), each with a label and effective dates; only
the ACTIVE one is in the folder, indexed and searched. Activating a new version archives the old one (its bytes
are kept in `.versions`, so it can be rolled back, under its own file name); archiving or deleting a document
disables it. Retrieval checks each chunk's version against the registry, so a stale vector
can never be used. Admins see versions, and edit a document's bank / product / category / title, under
*Knowledge base > Details*. Bank and product are inferred from the file name when a document is first seen.

**RAG quality (Admin console).**
- *Test a question*: runs the full pipeline and shows every step: rewritten question, every candidate passage
  with its vector, keyword, fusion and reranker scores and why it was used or dropped, the evidence check, the
  final context, the prompt, the model and parameters, the answer, citations and the figure check. Enter the
  expected answer / document / page and it diagnoses the first failing stage: extraction, chunking, retrieval,
  metadata filtering, reranking, final context, prompt / generation.
- *Question log*: the same trace for every question users asked (last `RAG_TRACE_KEEP`; attachment names only).
  Filter by "not found", weak evidence or unmatched figures. Turn off with `RAG_DEBUG_LOG=false`.
- *Golden tests*: questions with the expected answer, document and page. They run on demand and automatically
  when the configuration changes (model, temperature, prompt version, embeddings, reranker, chunking, retrieval)
  or documents are added, changed or removed. Each run stores its configuration; regressions are highlighted.
- *Configuration*: the exact settings every answer uses (`RAG_*`, `RERANKER` in `.env`; nothing changes per request).

When an answer differs from what you expect (or from another chatbot), check in this order: is the document
extracted correctly (Preview) -> are the chunks right -> did retrieval find them -> did filtering keep the right
document / version -> did reranking select them -> did the final context contain the answer -> did the model
use it. The diagnosis does exactly this. Do not switch LLM providers before the earlier stages are right.

## Lender policies: two kinds of data

| | Structured policy (`data/policies/*.yaml`) | Policy text (`data/sample_kb/*.md`, uploads) |
|---|---|---|
| Used for | The decision: the rules engine checks every rule | Supporting evidence shown to the LLM and cited |
| Contains | CIBIL minimum and deviation band, age, income, job and business vintage, turnover, amount range, LTV slabs, FOIR, ROI, tenure, accepted and case-to-case legal categories, RERA, salary mode, unsecured loans, enquiries, bounces, overdue and settlement rules, RM, mobile, code, verification date | Free text, one `## Program:` section per program with a `Loan type:` line |
| If missing | The loan type falls back to the text-only path, where status is capped at "Possible" and contacts must appear word for word in the text | No supporting text; the decision is unaffected |

See [data/policies/sample_lender_a.yaml](data/policies/sample_lender_a.yaml) for the format; every rule is
optional. Upload a `.yaml` through *Add lender policy*, or commit it to `data/policies/`. Uploaded YAML is
validated before it is saved.

Uploaded documents are deduplicated by content hash and can be tagged with a lender and loan type. Without a
loan-type tag, a PDF or DOCX can only be judged by the LLM grader. Uploads can be listed with
`GET /api/policies` and deleted with `DELETE /api/policies/doc/{id}`. In in-memory mode they are reloaded
from `uploads/` at startup.

## IMPORTANT: replace the sample data before real use

- `data/policies/` and `data/sample_kb/` hold **fictitious** Sample Lender A, B and C, with made-up RMs,
  mobiles and codes. Every result from them carries a "Sample data" warning.
- `app/rag/eligibility.py`: `ASSUMPTIONS` (FOIR, ROI, tenure per loan type) and `WC_TURNOVER_SHARE` are
  placeholders. They apply only when a program has no FOIR, ROI or tenure of its own.
- `evals/golden_cases.yaml` is written against the sample policies. Rewrite it with your credit team for
  your real policies; it is your regression suite.

## Endpoints

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/health` | Status, vector store, key configuration, number of structured programs |
| POST | `/api/questionnaire/next` | Body `{case}`: next question (with type and placeholder), progress, readiness, case sheet |
| POST | `/api/questionnaire/answer` | Body `{case, key, value}` or `{case, key, skip: true}`: validates the answer; 422 with a message if invalid |
| POST | `/api/intake` | Body `{case, text}`: fills fields from a free-text note; returns filled and rejected fields |
| GET | `/api/pin/{pin}` | City / district / state auto-fill (India Post public API; fails gracefully) |
| POST | `/api/case/save` | Save and continue later; returns `case_id` and a private `token` (the token is needed to update) |
| GET | `/api/case/{id}` | Load a saved case; needs the `X-Case-Token` header |
| POST | `/api/recommend` | Run the agent; returns recommendation, comparison, decision trace and citations |
| POST | `/api/recommend/stream` | Same, as server-sent events: `step` for each agent step, then `result` |
| POST | `/api/chat` | Body `{case, result, question, history}`: follow-up question about a result |
| POST | `/api/ingest` | Upload a `.yaml` structured policy or a document in any KB format (`X-Admin-Key`) |
| POST | `/api/kb/ask` | Body `{question, loan_type?, history?}`: answer from the Urban Money KB with source files |
| POST | `/api/kb/sync` | Re-scan the Urban Money folder in the background; `?full=true` re-indexes everything (`X-Admin-Key`) |
| GET | `/api/kb/status` | Folder, sync progress and per-file index status (`X-Admin-Key`) |
| GET | `/api/policies` | Structured programs with stale flags, and uploaded documents (`X-Admin-Key`) |
| DELETE | `/api/policies/doc/{id}` | Remove an uploaded document from the KB (`X-Admin-Key`) |
| GET | `/api/audit` | Recent runs (`X-Admin-Key`) |

`/api/recommend`, `/api/recommend/stream`, `/api/intake`, `/api/chat` and `/api/kb/ask` are rate-limited per client IP
(`RATE_LIMIT_PER_MIN`, default 12).

## Token usage, quotas and billing

Modules: `app/services/usage.py` (ledger, quota, cost, reports), `app/services/billing.py` (plans, subscriptions,
lifecycle, payments, webhooks), `app/services/payments.py` (provider abstraction: Razorpay, and a mock for
development), `app/rag/metering.py` (records every LLM call), `app/api/billing.py` (endpoints).

- **Source of truth.** Every LLM call is recorded in `usage_ledger` with the token counts the provider reported
  (Groq returns them with the response, and in the last chunk of a stream). Database triggers make the ledger
  append-only. A call is marked `estimated` only when the provider returned nothing, e.g. an answer the user stopped.
  For grounded answers the input is also split into system prompt, history, RAG context, question and other
  (proportional to their length; admins only).
- **Quota without races.** Before a request, `usage.reserve()` takes the database write lock (`BEGIN IMMEDIATE`),
  checks rate per minute, concurrent requests, requests per period and tokens (used + still reserved + this
  request's estimate against the limit), and records a reservation. The model calls record actual usage; when
  the request ends the reservation is released. Concurrent requests cannot both spend the same allowance.
- **Billing periods.** Usage belongs to the subscription's period; a new period starts at zero and old rows stay.
- **Plans, prices, thresholds** are data, edited in Admin > Billing & usage (seeded with Free, Starter, Pro and
  Business, and Groq prices for gpt-oss: check them against Groq's current price list). A new model price applies
  from now on; recorded costs never change. Provider cost (USD) is kept apart from what customers pay (INR).
- **Limits per plan:** tokens per period, allowed answer models, requests per minute, concurrent requests, request
  size, answer length, knowledge-base access, attachment size and count, optional overage (accrued as a due charge
  at period end, never taken automatically), trial days.
- **Payments.** A paid plan is activated only by a verified event: a signed webhook (`POST /api/webhooks/payment`),
  or a checkout the server confirmed with the provider's API. Each webhook event id is applied once. With
  `PAYMENT_PROVIDER=razorpay`, create a Razorpay plan for each paid plan, enter its id on the plan, and point the
  Razorpay webhook (subscription.* , payment.failed, refund.*) at `/api/webhooks/payment` with
  `RAZORPAY_WEBHOOK_SECRET`. `mock` (development only) simulates payments with signed test webhooks.
- **Lifecycle:** free → trial → active → past_due (grace days) → expired or canceled → back to free. Applied when a
  subscription is read; chats and usage history are never deleted.
- **Classic page without login:** a shared daily token budget (Admin > Billing & usage > Settings; 0 = log in).
- **Monthly AI budget (hard cap)** (`app/services/spend.py`; Admin > Billing & usage > Settings, default ₹50,000 a
  month, alerts at 70% and 90%): what the app spends on AI providers in a calendar month (India time), whatever made
  the call and whichever provider answered: answers, rewrites and checks, fallback-provider calls, retries the app
  makes, background reading (statement labels, financials, OCR second readings), fact extraction, golden tests. A
  partner's own key does not count. Two locks, both in the database (one budget for every process and server):
  `usage.reserve()` reserves each request's worst-case cost (its tokens at the highest price of the app's models)
  in the same locked transaction as the plan quota, and refuses with `503 ai_budget_reached` when spent + reserved
  + this request would pass the budget; and a callback on every app model refuses any call that does not fit (a
  request may use its own reservation; background calls need room left), before anything reaches the provider and
  without switching to the fallback. It applies whether or not `PLAN_LIMITS_ENABLED` is on. A model with no price
  is charged at the highest price on the list (the overview lists such models). Alerts are recorded once per month,
  logged, shown on the overview and posted to `SPEND_ALERT_WEBHOOK_URL` when set. A call already running at the
  cap is let finish, so a month can end over the budget by what the calls in flight then cost.

### Teams, per-seat AI allowance, profit and invoices

Modules: `app/services/teams.py` (organisations, seats, adjustments), `app/services/invoices.py` (GST invoices,
credit notes, PDF), `app/services/profit.py` (profit report, plan economics, simulation).

- **Teams and seats.** One subscription per organisation, on the owner's account; members use it (`billing.current`
  follows the membership). A user who never joined a team is an organisation of one, created on first use. Roles:
  owner (pays, changes the plan, roles), admin (adds / removes members), member. A plan's `seats` limits the members;
  after a downgrade the extra members keep their history but cannot start AI requests until a seat is free.
- **AI allowance in rupees per seat.** A plan with `ai_allowance_minor` > 0 gives every seat that much *actual* AI
  cost per billing period (otherwise the plan keeps its token limit). The reservation reserves the request's
  worst-case cost (highest configured model price, as the AI budget does) against the seat's allowance + admin
  adjustments, under the same write lock, so concurrent requests, retries, other models or the fallback cannot overrun
  it. Seat totals live in `seat_usage` (millionths of a rupee). Users see a percentage, the remaining share and
  approximately how many answers are left; never rupees, tokens or model names (the API leaves them out). Warnings at
  70% and 90%. A billing error refuses the request.
- **Full cost per call.** Each ledger row stores the cached input tokens (priced at the model's cached rate), the
  USD→INR rate used and the cost in rupees; web searches (Tavily) are ledger rows priced per call (`model_prices.per_call`).
- **Overage** (off until `overage_enabled`): a seat on a plan with `allow_overage` and a cap (`max_overage_minor`)
  may opt in; usage admitted after that is charged at actual AI cost × `overage_multiplier`, capped per seat, as one
  due charge per subscription at period end. An admin sends it to Razorpay (a subscription add-on, GST added) with
  *Collect*: due → collecting → billed, exactly once. A request admitted inside the allowance that ends slightly above
  it is never charged.
- **GST invoices.** Plan prices are before GST. Each captured payment gets one tax invoice (taxable + GST = paid,
  numbered per financial year, e.g. `9P/2026-27/00001`); each refund a credit note (`9P/CN/...`). Revenue reports
  exclude GST. Seller details, GST rate, SAC code: Admin > Billing & usage > Settings. **The tax set-up must be
  reviewed by the business's accountant.**
- **Profit report** (Admin > Billing & usage > Profit): customers paid, GST, payment fees, net revenue, AI cost by
  provider / model / feature, fixed costs (monthly figure, pro-rated), gross and net profit, margin against the
  target (66.7% = profit 2 × cost), break-even, next-month projection, per-plan and per-seat tables, top users and
  requests, overage revenue vs its AI cost, alerts; filters by dates, plan, organisation, provider and model; and a
  30-day simulation per plan at median and full use.
- **Audit log** (`billing_audit`): plan, price and setting changes with before / after, seat changes, allowance
  adjustments with their reason, charge status changes and collections, refunds.

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/usage/current` · `/history` · `/daily?range=7d\|30d\|period` · `/by-model` | The user's own usage (percentages on a ₹-allowance plan) |
| GET | `/api/plans` · `/api/subscription` | Plans on offer; the user's subscription, payments and charges |
| POST | `/api/subscription/checkout` · `/upgrade` · `/trial` · `/verify` · `/downgrade` · `/cancel` | Subscription changes (team owner only) |
| GET · POST · PATCH · DELETE | `/api/team` · `/api/team/members` · `/api/team/members/{id}` | The team; add / change role / remove a member |
| PUT | `/api/team/overage` | The user's own seat opts in or out of paid overage |
| GET | `/api/invoices` · `/api/invoices/{id}/pdf` | Invoices and credit notes (team owner and admins) |
| POST | `/api/webhooks/payment` | Signed payment-provider events |
| GET/POST/PUT | `/api/admin/billing/...` | Overview, users, ledger, plans, prices, payments, settings (admin) |
| GET | `/api/admin/billing/profit` · `/simulate` · `/invoices` · `/audit` · `/orgs` | Profit report, simulation, invoices, audit log, organisations |
| POST | `/api/admin/billing/seats/{user_id}/adjust` · `/charges/{id}/collect` | Seat allowance adjustment (with reason); collect an overage charge |

AI endpoints answer `402` (limit reached, with plan, limit and usage), `429` (rate or concurrency), `413`
(request too large for the plan) or `503` (`ai_budget_reached`: the month's AI budget) with a JSON `detail.code`;
streamed answers end with a `usage` event, or an `error` event with `code: ai_budget_reached` when the budget stops a
call mid-answer.

## Partners' own AI keys (BYOK)

A partner can connect their own Groq, OpenAI, Anthropic or Google Gemini key (and, behind a switch, an
OpenAI-compatible provider such as OpenRouter). Their answers then run on their provider account, billed by that
provider; they use none of the plan's tokens. Hosting, retrieval, embeddings, reranking, OCR and web search stay on
the app. Modules: `app/rag/providers.py` (provider registry), `app/services/byok.py` (key storage),
`app/api/byok.py` (endpoints), `frontend/src/components/ApiKeys.jsx` (user menu > *AI provider keys*).

| Setting | Meaning |
|---|---|
| `BYOK_ENABLED` | `false` (default): nothing changes for anyone. `true`: offered to plans that allow it |
| `BYOK_ENCRYPTION_KEY` | Master key(s) for stored keys, comma-separated: the first encrypts, any decrypts. Required in production when BYOK is on (the app refuses to start without it) |
| `BYOK_OPENAI_COMPATIBLE` | Also offer a custom OpenAI-compatible base URL (https, on an admin-allowed host) |

Generate a master key with `python -m app.services.byok generate-key` and keep it with the other secrets: without
it, stored keys cannot be read (partners would have to add them again).

**Rotating the master key:** put the new key first, keep the old one after it (`BYOK_ENCRYPTION_KEY=NEW,OLD`),
restart, run `python -m app.services.byok rotate` (re-encrypts every stored key under the first), then remove the
old key and restart again.

**Admin switches** (Admin > Billing & usage > Settings): which providers are offered and their model allowlists
(and the allowed hosts for OpenAI-compatible), own-key requests per user per day (0 = no cap), and how images are
read when the partner's provider reads none (the app's vision model, or OCR only). Per plan: *Partners may use
their own API key*. The user detail shows each user's keys by provider, last 4 characters and status.

How it behaves:
- **Keys:** checked with a minimal call before they are kept, stored encrypted (AES-GCM, bound to the user and the
  provider), never sent back to the browser (only provider, last 4, dates, status), never logged (keys are redacted
  from every log record). "This session only" keys stay in memory until logout. Removing a key or the account
  deletes it at once. Adding, testing and removing keys is in the activity log, without the key.
- **Routing:** answers, rewrites, follow-up routing, intake, the claim check and explanations run on the partner's
  provider and chosen models; the plan's model list and output cap do not apply. The golden-test judge, fact
  extraction, policy research, the OCR second reader and the admin test bench always use the app's keys.
- **No silent fallback:** when the partner's provider fails (invalid key, no credit, model not allowed, rate
  limit, outage) the answer says which provider and why, and offers *Retry on my Urban Money plan* only when the
  plan has allowance left. A partner with two keys can let the second answer when the first fails; never the app's.
- **Metering:** own-key requests keep the per-minute rate and concurrency limits and are counted, but reserve no
  tokens. Their calls are in the ledger with `billed_to='user_key'` (and an estimated cost at the provider's
  price) and never count toward the plan, overage or the app's provider cost. Usage & billing shows them apart.
- **Provider notes:** Anthropic has no JSON mode (structured output uses tool calling); Groq models read no images;
  answer quality and speed depend on the provider and model the partner picks.

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/byok` | Providers on offer, the user's keys (no key material) and mode |
| POST | `/api/byok/keys` | Add a key (checked first; rate-limited) |
| POST · PATCH · DELETE | `/api/byok/keys/{provider}` (`/test`) | Test, change models, remove |
| PUT | `/api/byok/prefs` | "Use my key" / "Use Urban Money plan", own failover |

## Privacy and safety

- **Personal data never reaches the LLM, web search or audit log.** Only known, non-personal questionnaire
  fields are sent; see `PERSONAL_KEYS` and `llm_safe_case()` in `app/rag/questionnaire.py`. Name, mobile,
  employer, property, plot and RC owners, co-applicant, tenant, builder, developer, dealer and supplier stay
  in the saved case only.
- Free-text notes: mobile numbers are extracted locally and redacted before the text goes to the LLM. The
  partner is asked to leave names out. Names the LLM returns are discarded.
- Every answer is validated by type: money, PIN, mobile, CIBIL 300–900 or "Not Checked", age, years, counts,
  percentages and options.
- On the text-only path, Banker/RM, mobile, code and verification date are kept only if they appear word for
  word in the retrieved policy text; otherwise they show "Not available in KB".
- Saved cases need an access token. Only its SHA-256 hash is stored, and the resume link carries the token
  in the URL fragment, so it does not reach server logs.
- Admin endpoints use a constant-time key check and refuse the default key when `APP_ENV=production`.
- Uploads are size- and type-checked, stored under their content hash (never the uploaded name), and YAML is
  schema-validated.
- LLM calls have a timeout and a retry. If the explanation call fails, a template explanation is used and
  the decision is unchanged.
- The recommendation is indicative, not a sanction; the UI says so.

**Not yet built:** partner login. The case token stops people from guessing case IDs, but there are no user
accounts. Add SSO or partner login before exposing the app beyond a trusted network.

### Answer monitoring (Admin › Answer quality)

Admins can review partners' questions and AI answers from New Chat and Document Chat
(`app/services/answer_log.py`). It is **off** until an admin switches it on (Settings), and a partner's answers are
recorded only after that partner has acknowledged the current notice.

- Stored: the question and answer with phone numbers, emails, PAN, Aadhaar, GSTIN, IFSC, account numbers and the
  case's personal fields redacted; signals (not found, unchecked figures, confidence, errors, ratings); for
  Document Chat only cited file names, page labels and short redacted excerpts, never the documents.
- Kept for 90 days by default (Settings, 7–365), then deleted. Daily counts without users or text are kept.
  Document Chat logging can be switched off. Deleting an account deletes its records.
- Admin-only (a signed-in admin, never the admin API key). Opening an answer, exporting, reviewing and changing
  settings are written to the activity log.
- AI-graded spot checks are off by default. Switching them on needs an admin's confirmation that redacted text
  goes to the app's AI provider; they use a sample rate and a monthly limit, count toward the AI budget, and never
  include answers made with a partner's own key. Chat data is not used to train models.

**Before launch — Privacy Policy / Terms (placeholder, wording to be reviewed and approved):**
> _TODO: add the approved text stating that partners' questions and AI-generated responses may be stored for a
> limited period and reviewed by authorized 9paisa administrators for quality assurance, troubleshooting and
> support; that Document Chat content may be reviewed when enabled; that access is restricted; the retention
> period; and that the data is not used for unrelated purposes._

Keep the in-app notice (Settings › Partner notice) in line with the Privacy Policy text.

## Docker

```bash
docker build -t loan-copilot .
docker run -p 8000:8000 --env-file .env -v copilot-data:/srv/var loan-copilot
```

The build has two stages: Node builds the React app, then the Python image serves it. The image downloads the
embedding model at build time and runs as a non-root user. SQLite and uploaded
documents live on the `/srv/var` volume. Structured policies are read from `data/policies/` inside the image:
commit them to the repository, or mount the folder (`-v ./data/policies:/srv/data/policies`) so YAML
uploaded at runtime survives a restart.

## Layout

```text
app/api/routes.py           endpoints                     app/rag/questionnaire.py  questions, conditions, types, validation, gate
app/core/config.py          settings                      app/rag/eligibility.py    income per loan type + FOIR estimate
app/core/ratelimit.py       per-IP rate limit             app/rag/policies.py       structured policy schema + loader
app/rag/llm.py              Groq models, retry            app/rag/rules.py          rules engine (checks, status, ranking)
app/rag/state.py            graph state + LLM schemas     app/rag/workflow.py       LangGraph agent + streaming
app/rag/vectorstore.py      embeddings, filtered search   app/rag/intake.py         free-text intake
app/rag/car_intake.py       car loan intake flow + check  app/rag/question_spec.py  the question type
app/rag/chat.py             follow-up questions           app/services/ingestion.py loaders + chunking
app/services/audit.py       audit, saved cases, uploads   data/policies/            structured rules (YAML)
data/sample_kb/             policy text (Markdown)        evals/                    golden cases + runner
templates/ static/          classic UI (/classic)         tests/                    unit, API, routing, golden cases
frontend/src/App.jsx        React shell, partner page     frontend/src/useCase.js   case state + question flow
frontend/src/api.js         API client + SSE stream       frontend/src/components/  Header, CaseSheet, IntakeBox,
                                                                                    QuestionCard, ResultView,
                                                                                    ChatPanel, AdminPage
```

The review findings that led to this version, and their status, are in [bugs.md](bugs.md).

### Structured business data search

Startup knowledge-base sync imports the main `data/Urban_Money_RAG_Data/data/` package and every `batches/*/data/` package. Contacts, codes, payouts, serviceability, employers, eligibility rules, document requirements, policy claims, fact candidates, FAQs, bank parameters, and policy chunks feed SQLite table lookup and keyword retrieval. Reference datasets accept CSV or JSONL (CSV takes precedence); the original specialized code/payout/serviceability imports require CSV. Source metadata supplies provenance.

Searchable records retain their approval status. Pending records are reference evidence, not approved lending rules; the approved policy-fact path still requires admin approval. Imports refresh changed files, remove deleted dataset content, and preserve package search entries across policy-folder syncs. Changes are picked up at the next startup or manual KB sync, not by a live filesystem watcher.

`database/`, `schemas/`, `reports/`, and `scripts/` are operational resources rather than answer evidence. Raw `source_rows.jsonl` staging rows and the Drive originals (`drive_imports/*/originals`, including zip members and OCR'd chat photos) are keyword-searchable through a separate raw evidence index (`RAW_INDEX_DB`, default `var/raw_index.db`, see [app/services/raw_evidence.py](app/services/raw_evidence.py)): each question gets up to three raw hits at half the weight of a normal keyword hit, labelled "Raw source data; not reviewed or approved". Passwords, API keys and PAN numbers are masked; audio is not transcribed. The index is rebuilt at the startup / manual KB sync whenever a raw file changed (about 1.4 million rows; several minutes) and is left out of backups, since it can be rebuilt from the package. No PostgreSQL server or new embeddings are required for this structured-data search.

External delivery intake is configured in `data/Urban_Money_RAG_Data/delivery_sources.json` and runs before every full startup/manual KB sync. Run `python import_data_deliveries.py --sync` to import and index on demand. This uses startup/manual background sync, not a live filesystem watcher. Missing source folders are reported without removing imported data.

Intake checks file SHA-256 hashes and stable record IDs, preferring JSONL over CSV. New business records are published as immutable delta batches with CSV mirrors for specialized lookups. Identical records are skipped; changed records with an existing ID are reported as conflicts for review and do not overwrite existing data. New supported policy documents are content-deduplicated into the configured policy folder, where the existing extraction, chunking, metadata, embedding and vector-sync pipeline handles them. Operational files retain their batch subfolders. Staging rows stay archived and outside shared retrieval. Content-addressed import reports are written under the package's `reports/` folder.

## AI Intelligence (Admin console)

Admins control how answers are presented and how lenders are ordered, without changing code. Rules can change neither
figures, nor who is eligible, nor who can see what. `AI_ENGINE` is `off` by default: `shadow` records each turn, and `on`
applies published rules, orders lenders by eligibility band, checks lender claims and shows partners a verification status.
Rules can be tried on a made-up customer in the Playground, also with the engine off.

The code is in `app/intelligence/`. See [AI_INTELLIGENCE.md](AI_INTELLIGENCE.md) (admin guide) and
[AI_INTELLIGENCE_RELEASE.md](AI_INTELLIGENCE_RELEASE.md) (rollout, rollback and what to watch).

## 21-point loan checklist

`LOAN_CHECKLIST` (`off` by default, `shadow`, `on`) checks a case against the 21 standard lender checkpoints, in code
and with no model call. With `on`, every loan type gets one question flow in checkpoint order ("Do Not Know" on seven
number questions). A Checklist tab beside the chat shows each lender's result per checkpoint, compares lenders and
lists the details still to ask. A checkpoint with no loaded lender rule is never shown as met or failed. Admins
find the gaps in Admin › Data quality › Checklist coverage and fill them with policy facts (CSV template in Policy
facts).

The code is in `app/rag/checklist.py` (results, tab, coverage) and `app/rag/checklist_flow.py` (questions). See
[LOAN_CHECKLIST.md](LOAN_CHECKLIST.md) (guide for partners and the data team, and the release plan).

## Report patterns

`REPORT_PATTERNS` (`off` by default, `shadow`, `on`; `REPORT_PATTERNS_ONLY` limits `on` to admins or named accounts)
makes New Chat's customer-case answer follow an admin-approved report blueprint for its loan family. The blueprints
were learned from the owner's approved example reports, for their structure and depth, never their facts. They work
inside the seven-section layout and add no model call. The guidance holds no figure or lender. The figures come from
the formula code and an admin-editable assumptions table, labelled as assumptions. Code guards catch wording copied
from the examples, lenders the app did not match and uncalculated figures. Admins approve, preview, roll back and edit
assumptions in Admin › AI Intelligence › Report patterns.

The code is in `app/rag/report_patterns.py` (answer path), `app/rag/report_guards.py` (guards),
`app/services/report_blueprints.py` (approval store) and `app/report_patterns/` (blueprints). See
[REPORT_PATTERNS.md](REPORT_PATTERNS.md) (guide, adding examples, evaluation and the release plan). The example PDF and
the private case store stay in the git-ignored `data/` and `var/`.

## Business loan types

`NEW_LOAN_TYPES` (`off` by default, `on`) adds Project Finance, Medical Equipment Loan and MSME Loan (term loan, CC/OD,
CGTMSE screen) to New Chat's loan-type chips. It also gives Machinery Loan new questions for new, used, refinance and
takeover cases. Each intake is the partner's 15 questions, shown under "n of 15" headings. Branch questions are asked
only when they apply, and typed descriptions in English or Hinglish fill what they say. The result adds a figures
table worked out in code. Each figure names its inputs, and missing inputs are never filled in. The intake, figures
and red flags add no model call. No lender has rules for these products yet, so lenders show as Unverified, never as
a match. With `off`, chips, questions and answers are exactly as before.

The code is in `app/rag/business_intake.py` (questions, typed details, routing) and `app/rag/business_figures.py`
(figures, red flags, CGTMSE screen). See [NEW_LOAN_TYPES.md](NEW_LOAN_TYPES.md) (guide, tests, release plan and open
points).

## Bank recommendation and comparison

`BANK_COMPARE` (`off` by default, `on`; works only with `AI_ENGINE=on`) gives every customer case in New Chat:
- a Bank Fit Score from 0 to 100 per lender;
- a ranked comparison table (rate, LTV, FOIR, limits, tenure, fee ...);
- why each lender suits the case or not;
- the missing details, ranked by what they unlock;
- the documents;
- a first lender to approach, with alternatives.

The questionnaire result card shows the same. Scores, ranks and every table value come from code: the rules engine,
lender rules and admin-approved policy facts. Anything else reads "Not in policy data". A lender with no rules loaded
is never scored or called suitable. Payout is never shown or used. No model call is added. With `off`, answers,
records and results are exactly as before.

The code is in `app/intelligence/`: `bank_case.py` (the case, subcategory and lender list), `fit_score.py` (score
and rank), `bank_compare.py` (the table, reasons, missing details, documents) and `bank_recommend.py` (New Chat and
the result card). See [BANK_RECOMMENDATION.md](BANK_RECOMMENDATION.md) (how the score works, data upkeep, tests and
release plan).

## Category-wise New Chat questionnaire

`NEW_QUESTIONNAIRE` (`off` by default, `on`) replaces New Chat's case questionnaire with the partner's category-wise
questions. Each loan category asks:
- the customer's details;
- its PDF sections in order, a branch only when its answer leads there;
- a short "Checking points" section for what the PDF list leaves out.

The headings read "A. Builder purchase · 4 of 7 · Agreement value". Shared keys keep their meaning, so lender rules,
figures, documents and saved chats keep working. With `off`, New Chat is exactly as before. Turn on `NEW_LOAN_TYPES`
before or with it, because the business loans need it.

The code is in `app/rag/category_flow.py` (the engine) and `app/rag/categories.py` (the categories). See
[NEW_QUESTIONNAIRE.md](NEW_QUESTIONNAIRE.md) (guide, tests, release plan and open points).

## Voice

`VOICE_ASSISTANT` (`off` by default, `on`; `VOICE_ASSISTANT_ONLY` limits it to admins or named accounts) lets
partners talk to New Chat, Knowledge Base questions and Document Chat and hear the answers.
- **Same paths as typing:** what is said becomes text and goes through the same routes as typing. The finished,
  figure-checked answer is read aloud.
- **Read-back:** every spoken number is read back and stored only after a yes.
- **Interrupting** stops the answer, on the server too.
- **Providers:** listening is Groq Whisper `whisper-large-v3`. Speaking is Sarvam (`SARVAM_API_KEY`) or the device's own
  voice.
- **Money:** voice minutes per seat are a plan setting. Every voice call counts in the monthly AI budget.
- **Privacy:** audio is never stored.

The code is in `app/services/voice.py`, `app/rag/speech_text.py` and `frontend/src/voice/`. See
[VOICE_ASSISTANT.md](VOICE_ASSISTANT.md) (guide, release plan and open points).

## Hindi and Marathi

`MULTILINGUAL` (`off` by default, `shadow`, `on`; `MULTILINGUAL_ONLY` limits it to admins or named accounts) lets
partners use the app in Hindi or Marathi, in Devanagari or English letters: questions, the questionnaire, answers,
Document Chat, voice, screens and PDF reports.
- **One core:** the knowledge base, rules engine and stored case stay English, so a case gives the same lenders and
  figures in every language.
- **Figures:** a figure the translation changed is never stored.
- **Admin:** Answer quality shows each answer's language and the English the app worked from. Billing & usage shows
  cost per answer language.

See [MULTILINGUAL.md](MULTILINGUAL.md) (settings, catalogue upkeep, evaluation, known limits and the release plan).

## Roles

| Role | Can do | Set by |
|---|---|---|
| `user` | Chat, Document Chat, their own Help & Support conversations | Default |
| `support_manager` | The above, plus the **Support desk** (`#/support-desk`): every user's tickets, replies, internal notes, status, priority, category, assignment, files, response times and instant alerts. No Admin console, no answer sources in their own chats | An admin, in Admin console > Users |
| `admin` | Everything, including the same support inbox in Admin console > Support | An admin |

Only `/api/admin/support/*` accepts a Support Manager (`support_staff` in `app/api/deps.py`); use it nowhere else. Partners
see a Support Manager's replies as "9paisa Support". When someone leaves the support team, their unfinished tickets return
to Unassigned and their instant alerts stop. Team roles in `app/services/teams.py` are a separate thing.

## Editing a sent question

In New Chat a typed question can be edited while only chat follows it (`app/services/question_edit.py`): not an intake
answer, and not a question with intake answers or a recommendation after it, because the case sheet would no longer match
the chat. `POST /api/conversations/{id}/edit` checks everything first, the plan's limits included, then forgets what the
removed messages told the loan case (`loan_cases.rewind`) and saves the shorter chat with a higher `data.rev`, so an older
tab's save is refused (409). The new answer is an ordinary request under a new message id. Support tickets, ratings and
traces of removed answers stay. Document Chat edits its last question with `replace_last`, which rewinds the same way.
