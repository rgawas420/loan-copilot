# Document Chat

Users chat with their own documents (PDF, Word, Excel, CSV, text, JSON, images), separately from the knowledge base. Each chat has its own files and history. Answers come only from that chat's files and cite them as `[D1]` with file and page. The knowledge base is never searched here, and Document Chat never reads, changes or deletes the knowledge base.

```text
upload ──> checked (type by content, size) ──> var/doc_chat/tmp/<user>/<chat>/<file>/
       ──> read on this server (text; OCR only for pages without text) ──> chunks (+ embeddings for big files)
question ──> this chat's files: sent whole when they fit, else searched ──> passages ──> model ──> answer with [D#] citations
cleanup (every 15 min) ──> expired chats and removed files deleted from disk and recorded in doc_events
```

| Code | Role |
|---|---|
| `app/services/doc_chat_store.py` | Chats, files, lifecycle, cleanup, settings, metrics (`var/doc_chat.db`) |
| `app/services/doc_chat_process.py` | Reading a file: extract, chunk, index; memory/CPU measurement |
| `app/rag/doc_chat_search.py` | Finding the passages for one question |
| `app/rag/doc_chat_answer.py` | Answering: follow-ups, spreadsheet counts, citations, figure check, reuse |
| `app/api/doc_chat.py` | `/api/doc-chat/*` (users) and `/api/doc-chat/admin/*` (admins) |
| `frontend/src/components/DocumentChat.jsx`, `DocChatAdmin.jsx` | The screen and the admin section |
| `scripts/benchmark_document_chat.py` | The benchmark below |

## 1. What is kept, and for how long

| Kind | Where | Deleted |
|---|---|---|
| **Temporary** (default) | `var/doc_chat/tmp/<user>/<chat>/` | `DOC_CHAT_RETENTION_HOURS` (24 h) after the chat's last activity, or at once when the user deletes the chat. The original upload is deleted as soon as its text is out; only text, chunks and index stay. |
| **Saved** (the user pins 📌 a file) | `var/doc_chat/retained/<user>/` | Only when its owner deletes it. Counts against `DOC_CHAT_RETAINED_QUOTA_MB` per user. The original is kept so the file can be read again when the extractor changes. |
| Chat history | `doc_messages` in `var/doc_chat.db` | With the chat (answers quote the documents). |
| Events | `doc_events` | After 90 days. Ids, sizes and timings only, never file names or text. |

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
| Document text sent per question (characters) | `DOC_CHAT_CONTEXT_CHARS` | 100000 | About 25k tokens, roughly 40–100 pages. A chat whose files fit is sent **whole** (no search), the way ChatGPT or Claude read a file; larger files are searched for the best passages up to this size. See §6. |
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
2. Nothing to migrate. Document Chat has its own database (`storage/doc_chat.db`) and folder (`storage/doc_chat/`), both created on first use. No existing table changes.
3. Check it:
   - `GET /api/health` is OK.
   - Sign in, open **Document Chat** in the sidebar, upload a PDF and ask a question; the answer should cite `[D1]` with a page.
   - Admin console → Document Chat shows the upload in Metrics.
   - Delete the chat; the Cleanup log shows "Chat files deleted".

**Roll back**

1. **Switch it off:** Admin console → Document Chat → untick "Document Chat is on" (immediate), or set `DOC_CHAT_ENABLED=false` and restart. Users stop seeing it. Nothing else changes.
2. **Remove its data** (optional, after step 1): stop the app, then delete `storage/doc_chat/` and `storage/doc_chat.db`. This deletes users' saved documents too, so tell them first. Usage ledger rows for "Document Chat" stay, because that ledger is append-only.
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

## 7. Known limits

- **Wording (files larger than the per-question size only):** keyword-only search can't find a passage that shares no words with the question ("close the loan early" vs "foreclosure"); the reranker only reorders what the search found. Embeddings are meant to cover this.
- **Search speed:** about 1 s per question on big files, mostly the reranker on CPU.
- **Scanned PDFs** are read with OCR page by page, which is much slower than text PDFs (counted in "OCR pages").
- **One process:** reading runs on one worker thread in the app process (`--workers 1`), so many large uploads at once queue up.
