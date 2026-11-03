# Institution intelligence: official lender websites into the copilot

The copilot keeps a register of banks, NBFCs and HFCs, reads the loan pages on their **official** websites, turns
what those pages state (rates, fees, LTV, CIBIL, income, tenure, documents) into **pending** policy facts, notices
when a page changes, and, once an admin approves, uses those values in New Chat and Document Chat with their
source. Nothing a website says reaches a partner until an admin has approved it.

Part 1 is for admins. Part 2 is the technical reference.

---

# Part 1. Admin guide

## 1.1 The daily loop

1. **Admin > Institutions.** The tiles show what needs you: *Pages failing now*, *Pages found to review*,
   *Failed scans*, and this month's *Monitoring spend*.
2. **Data quality > Policy facts.** Values read from websites wait here.
   - *Waiting for approval*: new values. Check each one against its quote and the page (the link is in the
     Source column), then approve or delete.
   - *Changes (old → new)*: a page now states a different value. The old value is shown struck through.
     Approving the change ends the old value yesterday (kept as history) and starts the new one today.
   - *No longer on their page*: an approved value the page stopped stating. It stays in use until you change or
     delete it. Check the page: the lender may have moved it, or withdrawn it.
3. **Pages failing now** (Institutions): a page that keeps failing will not start working by itself. Open the
   institution and use *Find pages* to get the new address, pause the page, or upload the document instead.

Approving never happens automatically. The only automatic step is "Confirmed on the official page" (a value the
page still states the same way gets a fresh date).

## 1.2 Adding a lender's pages

1. Open the institution. Check its **official domains** (for example `sbi.bank.in`, `onlinesbi.sbi`). Adding a
   domain needs a note saying how you verified it. Only pages on these domains count as official.
2. **Find pages** reads the lender's sitemaps and pages and lists loan pages it found. Add the ones you want; set
   each page's **loan product** (a page without one is not read for values).
3. **Scan** fetches the page now. **Versions** shows every scan; **Read** shows the stored text.
4. A new or changed version is read for values automatically (within the budget). **Read values** reads the latest
   version again, for example after you set its product.
5. **Add to knowledge base** (in Versions) puts a version you have read into the knowledge base, under
   `Official Sites/<lender>/`, so chat can quote the page's text. PDFs go in as the original file. When the monitor
   later stores a newer version, the page shows *Knowledge-base copy out of date*; update it with one click.

Third-party pages (aggregators, news) can be kept as references, but they never become a lender's policy and
cannot be added to the knowledge base.

## 1.3 What the monitor cannot read

| Situation | What you see | What to do |
|---|---|---|
| The site refuses the monitor (HDFC Bank today: its robots.txt answers 403) or disallows the page | *robots.txt unreadable* / *Not allowed by robots.txt* | Upload the lender's PDF or rate sheet to the knowledge base |
| The page builds its content with JavaScript (SBI's new site) | *No lending criteria on the page (it may load them with JavaScript)* | Same: upload the document |
| A page moved | *Refused* (404) | *Find pages*, add the new address, remove the old one |
| The monthly budget is used up | *Waiting: this month's budget is used up* | Nothing: it is read when the next month starts, or raise the budget |

## 1.4 What partners see

- **New Chat**, a question naming a lender ("HDFC home loan ROI"): the approved values with their source and dates,
  "Last confirmed on the official page" when the monitor saw it, and **"Check with the lender"** when the page has
  changed or no longer states it. The unapproved new value is never shown.
- **New Chat**, a question naming no lender ("lowest home loan ROI", "LAP lenders accepting CIBIL 650"): every
  lender's approved value, **ranked by the app**, checked against the customer's figures from the chat's loan case,
  with the EMI at each rate.
- **Document Chat**, "which banks can fund this customer?": the matched lenders' approved values in a table, each
  checked against the profile built from the documents.
- When two approved sources disagree (say your internal rate sheet and the lender's page), the answer shows both
  with their sources and does not pick one.

## 1.5 Settings (server environment)

| Setting | Default | Meaning |
|---|---|---|
| `INSTITUTION_MONITOR` | `false` | Scheduled scans. Off: only *Scan now* runs. |
| `INSTITUTION_MONITOR_BUDGET_INR` | `1000` | Monthly AI spend on reading pages. Checked before every call. |
| `INSTITUTION_MONITOR_DELAY_S` | `10` | Minimum seconds between two requests to one website. |
| `INSTITUTION_MONITOR_POLL_S` | `30` | How often the worker looks for due pages and queued jobs. |
| `INSTITUTION_MONITOR_MAX_MB` | `15` | Larger downloads are refused. |
| `INSTITUTION_PAGES_DIR` | `var/institution_pages` | Where page versions are stored. Back it up with the database. |

Measured cost on the first real run (2026-11-03): about ₹0.30–0.45 per changed page read, so ₹1,000 covers roughly
2,500–3,000 changed pages a month. Unchanged pages cost nothing.

---

# Part 2. Technical reference

## 2.1 Architecture

```
registry (institutions, official domains, pages)          app/services/institutions.py
   │  scan jobs (schedule / Scan now / Find pages)
   ▼
page monitor: robots.txt, public-address check, per-site   app/services/site_monitor.py
delay, conditional GET, main-content text, versions
   │  a new or changed version → extract job
   ▼
extraction: official page + product + figures + budget     app/services/page_extraction.py
→ policy_research._extract_page (value and quote must      (reuses app/services/policy_research.py,
  be on the page) → save_from_page                          fact_extraction.py)
   ▼
policy_facts: pending / approved, change detection,        app/services/policy_facts.py
history, "check with the lender" flags
   ├─► New Chat: STRUCTURED FACTS (one lender)              policy_facts.for_question
   ├─► New Chat: ranked across lenders + case figures       app/services/fact_search.py (across_lenders)
   ├─► Document Chat lender matching table                  fact_search.for_lenders ← app/rag/doc_lenders.py
   └─► rules engine programs (cautious)                     app/services/fact_programs.py
official page version ──(admin action)──► knowledge base    app/services/official_kb.py
```

No model is used for fetching, change detection, ranking, customer checks or EMIs. The only model call is reading
a changed official page into proposed values, which are then checked against the page text.

## 2.2 Database

Main database (SQLite or Postgres, `accounts._conn`; created by each module's `init_db`, listed in
`scripts/migrate_to_postgres.py`):

| Table | Holds |
|---|---|
| `institutions` | name, type, aliases, monitoring on/off, frequency, notes |
| `institution_sources` | a page: URL, kind, class (official / regulator / third party), product, frequency, last scan |
| `institution_events` | the history: added, scanned, changed, values read, value changed / missing, added to KB |
| `institution_snapshots` | every scan: status, HTTP status, ETag / Last-Modified, content hash, stored text / original file |
| `institution_jobs` | scan / discover / extract jobs: queued, running, done, failed; attempts; retry time |
| `institution_candidates` | pages found by *Find pages*, waiting for an admin |
| `institution_extractions` | what each version yielded: status, product, facts added, rejected reasons, cost |
| `institution_kb` | a page's knowledge-base copy: path, the version it holds, who added it |

Official domains are not in the registry: they are the app's one list (`sources.lender_domains`, changed through
`official_sites` with a verification note).

Knowledge-base database (`KB_INDEX_DB`), table `policy_facts`, columns added for this feature: `replaces` (a pending
change's approved fact), `last_seen` (the official page last stated this value), `missing_since` (the page's full
reading no longer states it). Indexes: `(status, fact, product)`, `(source_url)`, `(replaces)`.

## 2.3 API (admins only, prefix `/api/admin/institutions`)

| Method and path | Does |
|---|---|
| `GET ` | institutions, registry stats, monitor stats (queue, failures, failing pages, storage, budget) |
| `POST ` / `GET, PUT, DELETE /{id}` | add / read (with pages and their KB status) / edit / delete an institution |
| `POST /{id}/domains`, `/{id}/domains/remove` | an official domain, with a verification note |
| `POST /{id}/sources`, `PUT, DELETE /sources/{sid}` | a page to monitor |
| `POST /{id}/scan`, `/sources/{sid}/scan` | queue scans now |
| `POST /{id}/discover`, `GET /{id}/candidates`, `POST /candidates/{cid}/add|ignore` | find and review pages |
| `GET /sources/{sid}/versions`, `GET /versions/{snap}/text` | a page's scans, a version's text, its KB status |
| `POST /sources/{sid}/extract` | read the latest version into pending facts (within the budget) |
| `POST /sources/{sid}/kb` | add a version (default: the latest) to the knowledge base |
| `GET /jobs` | job history |

Policy facts: `GET /api/admin/kb/facts?status=pending|approved|changes|missing`, `POST /api/admin/kb/facts/approve`,
`POST /api/admin/kb/facts/delete`.

## 2.4 Workflows

**Scanning.** robots.txt is read first (a redirect is followed and obeyed; unreadable means no fetch). Every
address and redirect must resolve to a public IP and, for an official page, stay on the official domains. One
request per site every 10 s, a named user agent, never a login, conditional requests, HTML / PDF / Word / Excel /
text only, up to 15 MB. HTML is reduced to its main content (no header, footer, menus, banners). A version is stored
only when the text's hash changes.

**Extraction.** Only an official or regulator page with a product, whose relevant text has figures, within the
budget. The text is sent as reference material, never instructions. A proposed value is kept only when the value and
its quote are on the page and it is for this lender and product. Kept values are pending.

**Change detection.** Each kept value is compared with approved values for the same lender, product, fact, customer
category and amount slab from the same kind of source: same value → `last_seen`; different → a pending change with
`replaces`; an approved value the whole page no longer states → `missing_since`. An older unapproved reading of the
page that the page no longer states is removed.

**Verification.** Admin approval only. No critical value is ever approved automatically.

**Knowledge base.** An admin adds a version; it is written to `Official Sites/<lender>/<page>-<id>.md|.pdf` and
indexed by the normal KB job, which keeps every earlier version.

## 2.5 Error recovery and limits

- Temporary failures (network, server error, rate limited) are retried up to 3 times, 10 / 20 minutes apart.
- A job left *running* by a stopped process is queued again after 30 minutes (never sooner, so two server
  processes cannot run the same job and pay twice).
- Pages held back by the budget or a provider failure are retried hourly and read when the budget allows.
- A monitoring error never affects chat: the facts searches catch their own errors and answer without them.

## 2.6 Tests and measurements

Tests: `tests/test_institutions.py`, `test_site_monitor.py`, `test_page_extraction.py`, `test_official_kb.py`,
`test_policy_facts.py`, `test_fact_search.py`, `test_doc_lenders.py`, `test_policy_research.py`. Network and AI are
replaced by fakes; no test fetches a real site or calls a model.

Measured on 5,200 approved facts (200 lenders, 4 products): ranked ROI search across lenders 9 ms; a 7-criterion
eligibility search 27 ms; Document Chat's table for 10 lenders 26 ms.

## 2.7 Known limitations

- Sites that block the monitor or render with JavaScript are not read (no headless browser by design); their PDFs
  and uploads are the source.
- Values for a property type, programme or city ("Residential 70%") are shown in answers but do not become
  rules-engine programmes; those need a hand-written policy.
- The AI may file a value under the wrong criterion (seen once: a 25% margin filed as a minimum amount). Approval
  is the check.
- "No longer on the page" relies on the AI reading the whole page; it is a prompt to check, never an expiry.
