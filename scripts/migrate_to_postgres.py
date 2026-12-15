"""Copy the SQLite records into Postgres, once, before switching to it.

    main       AUDIT_DB (accounts, sessions, chats, billing, usage, audit, feedback, ads, RAG traces) -> DATABASE_URL
    doc_chat   DOC_CHAT_DB (Document Chat sessions, files, messages, events)                     -> DOC_CHAT_DATABASE_URL

Run with the app and workers stopped, before setting the URLs in .env:

    python scripts/migrate_to_postgres.py --dry-run                     # count what would be copied
    python scripts/migrate_to_postgres.py                               # both databases (each whose URL is set)
    python scripts/migrate_to_postgres.py --only main --main-url postgresql://app:pw@localhost:5432/urban_money

The tables are created exactly as the app creates them at startup; the default rows startup adds (plans, model
prices) are replaced by the copied ones. Postgres must hold no records yet (the script refuses otherwise, so running
it twice cannot duplicate anything). Each database is copied in one transaction (all tables or none), parents before
the tables that refer to them, ids kept as they are and the id counters moved past them; each table's row count is
checked before committing. The SQLite files are only read. Search indexes and caches (kb_index.db, raw_index.db,
places cache, chat_history.db) stay SQLite on each server and are not copied."""
import argparse
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.core.config import get_settings  # noqa: E402
from app.services import sqldb  # noqa: E402

BATCH = 1000


def create_main_schema(url: str):
    """The main database's tables, by the same code the app runs at startup (app/main.py)."""
    from app.services import (accounts, ads, answer_log, audit, billing, byok, commercial, doc_checklist, feedback,
                              institutions, invoices, loan_cases, rag_debug, site_monitor, page_extraction, official_kb, recommendations, spend, support, teams, usage)
    from app.services import multilingual, question_templates, report_assumptions, report_blueprints
    from app.intelligence import rule_store
    s = get_settings()
    s.database_url = url
    for module in (audit, accounts, billing, teams, invoices, commercial, doc_checklist, usage, spend, rag_debug,
                   feedback, ads, recommendations, loan_cases, institutions, site_monitor, page_extraction, official_kb, support, answer_log, byok,
                   rule_store, report_blueprints, report_assumptions, multilingual):
        module.init_db()
    question_templates.init_db(seed=False)       # the tables only: the copy brings the stored templates over
    from app.services import case_documents
    case_documents.init_db()
    from app.services import chat_settings
    chat_settings.init_db()                      # Admin > New Chat settings
    from app.services import voice_prefs
    voice_prefs.init_db()                        # each account's voice settings
    from app.services import voice_history
    voice_history.init_db()                      # which chats were held by voice
    from app.services import voice_admin
    voice_admin.init_db()                        # Admin > Voice settings and the voice audit
    from app.services import knowledge
    knowledge.init_db(seed=False)                # Tools > Knowledge Series: the copy brings the lessons over
    from app.services import lender_lists, screening
    lender_lists.init_db()                       # lenders' company lists
    screening.init_db()                          # lender screening rules and lists
    from app.services import cibil_check, tool_settings
    cibil_check.init_db()                        # Tools > CIBIL Check pulls (personal data encrypted at rest)
    tool_settings.init_db()                      # Admin > Tools switches and who sees each tool
    from app.services import banker_applications
    banker_applications.init_db()                # Banking Partner applications and their decisions
    from app.services import partner_review
    partner_review.init_db()                     # Channel Partner applicants' details and the review history
    from app.services import otp_auth
    otp_auth.init_db()                           # OTP sign-up proofs (OTP_AUTH)
    from app.services import verification
    verification.init_db()                       # verification codes (hashed) and their send limits
    from app.services import banker_portal
    banker_portal.init_db()                      # approved bankers' policy updates
    from app.services import learn_articles, seo_admin, traffic
    seo_admin.init_db()                          # Admin > SEO edits to the public Marketplace pages
    learn_articles.init_db()                     # Admin > Learn articles
    traffic.init_db()                            # Admin > Traffic page views and settings
    from app.services import enquiries, leads
    enquiries.init_db()                          # Loan Health enquiries
    leads.init_db()                              # Leads CRM
    from app.services import knowledge_gaps
    knowledge_gaps.init_db()                     # knowledge gap records and their hits


def create_doc_chat_schema(url: str):
    from app.services import doc_chat_store
    sqldb.connect_postgres(url, doc_chat_store._SCHEMA).close()


def sqlite_tables(src: sqlite3.Connection):
    return [r[0] for r in src.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' "
                                      "ORDER BY name")]


def pg_tables(c) -> list:
    return [r[0] for r in c.execute("SELECT table_name FROM information_schema.tables WHERE table_schema = "
                                    "current_schema() AND table_type = 'BASE TABLE' ORDER BY table_name")]


def parents_first(c, tables: list) -> list:
    """Tables ordered so that a table comes after every table its foreign keys refer to."""
    deps = {t: set() for t in tables}
    for child, parent in c.execute("SELECT conrelid::regclass::text, confrelid::regclass::text FROM pg_constraint "
                                   "WHERE contype = 'f'"):
        if child in deps and parent in deps and parent != child:
            deps[child].add(parent)
    out, done = [], set()
    while len(out) < len(tables):
        ready = [t for t in tables if t not in done and deps[t] <= done]
        if not ready:
            raise SystemExit(f"Circular foreign keys among {sorted(set(tables) - done)}")
        out += ready
        done |= set(ready)
    return out


def _number_columns(src: sqlite3.Connection, t: str) -> dict:
    """{column: int or float} for the columns declared INTEGER / REAL (SQLite stores any value in them; Postgres
    does not)."""
    out = {}
    for _, col, decl, *_ in src.execute(f'PRAGMA table_info("{t}")'):
        d = (decl or "").upper()
        if "INT" in d:
            out[col] = int
        elif "REAL" in d or "DOUB" in d or "FLOA" in d:
            out[col] = float
    return out


def not_numbers(src: sqlite3.Connection, tables: list) -> dict:
    """{(table, column): (count, example)} of text values in number columns that are not numbers."""
    found = {}
    for t in tables:
        for col, kind in _number_columns(src, t).items():
            for (v,) in src.execute(f'SELECT "{col}" FROM "{t}" WHERE typeof("{col}") = \'text\''):
                if _as_number(v, kind) is None:
                    n, ex = found.get((t, col), (0, v))
                    found[(t, col)] = (n + 1, ex)
    return found


def _as_number(v, kind):
    try:
        return kind(v)
    except (TypeError, ValueError):
        return None


def _empty(url: str):
    """Back to an empty database after a failed copy (create() committed startup's default rows)."""
    with closing(sqldb.connect_postgres(url)) as c:
        tables = pg_tables(c)
        if tables:
            c.execute("TRUNCATE " + ", ".join(f'"{t}"' for t in tables) + " RESTART IDENTITY CASCADE")
            c.commit()


def copy(name: str, src_path: Path, url: str, create, dry_run: bool) -> bool:
    print(f"\n== {name}: {src_path} -> Postgres")
    if not src_path.is_file():
        print(f"No SQLite file at {src_path}: nothing to copy")
        return True
    src = sqlite3.connect(f"file:{src_path}?mode=ro", uri=True)
    tables = sqlite_tables(src)
    counts = {t: src.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0] for t in tables}
    for t in tables:
        print(f"  {t:28} {counts[t]:>10,} rows")
    bad = not_numbers(src, tables)
    for (t, col), (n, ex) in bad.items():
        print(f"  {t}.{col}: {n} value(s) that are not numbers (e.g. {ex!r}) will be copied as empty (NULL)")
    if dry_run:
        return True

    with closing(sqldb.connect_postgres(url)) as c:
        have = pg_tables(c)
        busy = [t for t in have if c.execute(f'SELECT EXISTS (SELECT 1 FROM "{t}")').fetchone()[0]]
    if busy:
        print(f"Postgres already has records in {', '.join(busy)}: nothing copied. Copy into an empty database, "
              "before the app is started with the URL set.")
        return False
    try:
        create(url)
        copied, order = _copy_tables(src, tables, counts, url)
    except BaseException:
        _empty(url)
        raise
    print(f"Copied {sum(copied.values()):,} rows in {len(order)} tables.")
    return True


def _copy_tables(src: sqlite3.Connection, tables: list, counts: dict, url: str):
    c = sqldb.connect_postgres(url)
    try:
        target = set(pg_tables(c))
        missing = [t for t in tables if t not in target]
        if missing:
            print(f"These SQLite tables have no Postgres table (not created by the app): {', '.join(missing)}: skipped")
        order = parents_first(c, [t for t in tables if t in target])
        c.execute("SELECT pg_advisory_xact_lock(?)", (sqldb.SCHEMA_LOCK,))
        c.execute("TRUNCATE " + ", ".join(f'"{t}"' for t in order) + " RESTART IDENTITY")   # startup's default rows
        for t in order:
            cur = src.execute(f'SELECT * FROM "{t}"')
            cols = [d[0] for d in cur.description]
            kinds = _number_columns(src, t)
            fix = [(i, kinds[col]) for i, col in enumerate(cols) if col in kinds]

            def clean(r):
                r = list(r)
                for i, kind in fix:
                    if isinstance(r[i], str):
                        r[i] = _as_number(r[i], kind)          # "12" -> 12; "probe" -> NULL (reported above)
                return tuple(r)

            sql = f'INSERT INTO "{t}"({", ".join(cols)}) VALUES ({", ".join("?" * len(cols))})'
            try:
                while rows := cur.fetchmany(BATCH):
                    c.executemany(sql, [clean(r) for r in rows])
            except Exception as e:
                raise SystemExit(f"Copying {t} failed: {e}\nNothing was copied.")
            if "id" in cols and c.execute("SELECT pg_get_serial_sequence(?, 'id')", (t,)).fetchone()[0]:
                c.execute(f"SELECT setval(pg_get_serial_sequence('{t}', 'id'), "
                          f'COALESCE((SELECT MAX(id) FROM "{t}"), 0) + 1, false)')
        copied = {t: c.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0] for t in order}
        wrong = {t: (counts[t], copied[t]) for t in order if counts[t] != copied[t]}
        if wrong:
            raise SystemExit(f"Row counts differ (sqlite, postgres): {wrong}\nNothing was copied.")
        c.commit()
    finally:
        c.close()
    return copied, order


def main() -> int:
    s = get_settings()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--only", choices=["main", "doc_chat"])
    ap.add_argument("--main-from", default=str(s.audit_db))
    ap.add_argument("--main-url", default=s.database_url)
    ap.add_argument("--doc-chat-from", default=str(s.doc_chat_db))
    ap.add_argument("--doc-chat-url", default=s.doc_chat_database_url)
    ap.add_argument("--dry-run", action="store_true", help="count what would be copied, copy nothing")
    a = ap.parse_args()
    jobs = [("main", Path(a.main_from), a.main_url, create_main_schema),
            ("doc_chat", Path(a.doc_chat_from), a.doc_chat_url, create_doc_chat_schema)]
    ok = True
    for name, src, url, create in jobs:
        if a.only and a.only != name:
            continue
        if not sqldb.is_postgres(url):
            print(f"\n== {name}: no Postgres URL (--{name.replace('_', '-')}-url or .env): skipped")
            continue
        ok = copy(name, src, url, create, a.dry_run) and ok
    sqldb.close_pools()
    if ok and not a.dry_run:
        print("\nDone. Now set DATABASE_URL / DOC_CHAT_DATABASE_URL in .env and start the app and workers.")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
