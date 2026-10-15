# Policy data and official research: release notes and runbook

Branch `policy-data-phase0` (status as of 2026-10-15). Covers what changed, what must happen before lender
matching works, how to deploy, and how to roll back.

## 1. Why: what the audit found

| Area | Found | Effect |
|---|---|---|
| Lender rules | No `data/policies/*.yaml` rule files; `approved_facts.yaml` never generated | 0 lender programs: every lender shows "Unverified - rules not loaded"; lenders are ranked by RM availability only |
| Policy facts | 361 approved, **all payouts** (July 2026 slab book) | 0 CIBIL / FOIR / LTV / ROI / income values for any of 885 lender x loan-type pairs |
| Fact extraction | Built but never run | 102 rate sheets / eligibility notes never read |
| Lender policy folder | `data/policies/All_Bank_Product_Policy` (21 lenders, 63 BRE / gating / product files) not in the knowledge base | Richest criteria source unused |
| Web research | Public-info questions only (websites, IFSC, repo rate), search snippets only | Never used for policy gaps |
| Provider | `.env` comment says GPT-5 answers; `LLM_PROVIDER=groq` | GPT-5 scored 39/41 on prompt grounded-v12; Groq 120b never run on it |

## 2. What changed

| Change | Where |
|---|---|
| Policy facts record source URL, source type (internal / regulator / lender official / public), publication date, loan-amount slab and approval time; each shows VERIFIED, PARTIALLY_VERIFIED, EXPIRED or UNVERIFIED | `app/services/policy_facts.py`; columns added at startup by `knowledge_base._migrate` |
| A regulator's ceiling, a public-only value and a one-slab value never become lender rules | `app/services/fact_programs.py` |
| Gap report: per lender and loan type, each criterion verified / partial / pending / expired / missing | `app/services/policy_gaps.py`, Admin > Data quality > Lender rules (CSV download), `policy_gap_report.py` |
| Extraction: sheet labels ("ROI", "PF") no longer kept as conditions; loan-amount bands read; "30 years." no longer rejected | `app/services/fact_extraction.py` |
| Official-site research for missing criteria into PENDING facts | `app/services/policy_research.py`, "Research site" in Lender rules, `research_policy_facts.py` |
| Golden runs record the vector store actually used (was "pinecone" whenever a key was set) | `app/services/rag_debug.py` |
| Lender policy documents no longer shipped in the upload / Docker image | `deploy/upload.sh`, `.dockerignore` |
| Saving the local vector index encodes it row by row (it ran out of memory on a 7.7 GB PC) | `app/rag/localvectors.py` |
| Pincode and company lists go to the keyword index only, whatever their size | `app/services/knowledge_base.py` |
| Tests: an official fact fills a gap once approved; internal and official values that differ are both shown and neither becomes a rule; two users answered at once get only their own answer | `tests/` |

Missing values stay unknown: never read as zero, a default or a rejection. Nothing extracted or researched is used
until an admin approves it.

## 3. Before lender matching works (data, not code)

1. **Index the lender policies on the server.** The server's knowledge base is `kb/`, not `data/`. Upload the 21
   lender folders to `kb/01 - Lender Policies/` (Admin > Knowledge base, or `scp`), then let the startup sync
   index them.
2. **Extract**: `docker compose exec app python extract_policy_facts.py` (resumes where it stopped; a Groq daily
   limit stops it cleanly; run again the next day).
3. **Research official sites**: `docker compose exec app python research_policy_facts.py --gaps 10`, or "Research
   site" per lender in Admin > Data quality > Lender rules.
4. **Approve**: the credit team checks each pending fact against its quote and source (image or web page) in
   Admin > Data quality > Policy facts. Fix lender-name duplicates first in Name aliases (e.g. "ARKA FINCAP
   Limited" / "ARKA fincap").
5. **Check**: `python policy_gap_report.py`. A lender gets a rule only with an approved minimum CIBIL plus two
   more criteria (FOIR, LTV, income, amount, age) that apply to all its customers or to each profile.

Status on the development machine: 273 pending facts for 35 lenders from 46 of 102 documents (Groq daily limit),
0 approved criteria, 0 lender programs.

## 4. Deploy

```bash
# from the dev PC (Git Bash); the release gate runs the golden tests unless skipped
SKIP_GATE=1 ./deploy/upload.sh root@SERVER_IP     # these changes do not alter how answers are written
ssh root@SERVER_IP 'cd /opt/urban-money && docker compose up -d --build'
```

On start the `policy_facts` table gains its new columns (no rows change) and `approved_facts.yaml` is rebuilt
from approved facts. Check: Admin > Data quality > Lender rules shows the criteria table.

## 5. Roll back

| What | How |
|---|---|
| Code | Deploy the previous commit (`git checkout 5b245ad`, upload, rebuild). The added columns are ignored by the old code: its queries name their columns. |
| Pending facts from extraction / research | Admin > Data quality > Policy facts > select > Delete, or `DELETE FROM policy_facts WHERE status='pending' AND by IN ('system (sheet extraction)', 'system (official web research)')` |
| An approved fact that was wrong | Delete it in Policy facts; lender rules rebuild at once |
| Lender policy documents | Remove them from `kb/01 - Lender Policies/`; the next sync removes them from the index |

## 6. Still open

- **Provider choice (Phase 2)**: one Groq 120b golden run on grounded-v12, judged by GPT-5, compared with GPT-5's
  run 18. Run 18 used Pinecone and an older knowledge base; if the scores are close, rerun GPT-5 on today's.
- **Chat answers from the lender's own website for knowledge-base gaps** (`OFFICIAL_WEB_FALLBACK`, built, **off**):
  only for a lender-policy question with no evidence, a lender with a known official domain, and no Urban Money
  data asked for; marked "not yet confirmed by Urban Money". Turn it on after a golden run with it on shows no
  regression.
- **Pincode lists already indexed as vectors** (28 files, 31k of the index's vectors): new and changed pincode /
  company lists now go to the keyword index only; the existing ones move there only when re-indexed. Measure
  retrieval on the golden set before forcing that.
- **Do not run two syncs at once**: the app syncs at startup (`KB_SYNC_ON_STARTUP`); running
  `sync_urban_money.py` while the app runs makes them contend for the database ("database is locked").
