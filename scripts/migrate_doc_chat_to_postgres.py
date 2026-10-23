"""Copy Document Chat's records from the SQLite file (DOC_CHAT_DB) into Postgres (DOC_CHAT_DATABASE_URL).

Run once, with the app stopped (or DOC_CHAT_WORKER uploads paused), before switching DOC_CHAT_DATABASE_URL on:

    python scripts/migrate_doc_chat_to_postgres.py --to postgresql://app:pw@localhost:5432/urban_money
    python scripts/migrate_doc_chat_to_postgres.py --to ... --from var/doc_chat.db --dry-run

The files themselves stay where they are (DOC_CHAT_DIR): only the records move. The Postgres tables must be empty
(the script refuses otherwise, so running it twice cannot duplicate anything); ids are copied as they are and the
id sequences moved past them. Each table's row count is checked after the copy."""
import argparse
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.core.config import get_settings  # noqa: E402
from app.services import doc_chat_store as store, sqldb  # noqa: E402

TABLES = ["doc_sessions", "doc_files", "doc_session_files", "doc_messages", "doc_events", "doc_settings",
          "formula_approvals"]
SERIAL = ["doc_messages", "doc_events"]          # id INTEGER PRIMARY KEY AUTOINCREMENT -> BIGSERIAL
BATCH = 1000


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--from", dest="src", default=str(get_settings().doc_chat_db), help="the SQLite file")
    ap.add_argument("--to", dest="dst", default=get_settings().doc_chat_database_url, help="the Postgres URL")
    ap.add_argument("--dry-run", action="store_true", help="count what would be copied, copy nothing")
    a = ap.parse_args()
    if not sqldb.is_postgres(a.dst):
        sys.exit("--to (or DOC_CHAT_DATABASE_URL) must be a postgresql:// URL")
    if not Path(a.src).is_file():
        sys.exit(f"No SQLite file at {a.src}")

    src = sqlite3.connect(f"file:{a.src}?mode=ro", uri=True)
    src.row_factory = sqlite3.Row
    counts = {t: src.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in TABLES}
    for t in TABLES:
        print(f"{t:20} {counts[t]:>9,} rows")
    if a.dry_run:
        return 0

    dst = sqldb.connect_postgres(a.dst, store._SCHEMA)       # creates the tables
    try:
        busy = [t for t in TABLES if dst.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]]
        if busy:
            sys.exit(f"Postgres already has records in {', '.join(busy)}: nothing copied")
        for t in TABLES:
            cur = src.execute(f"SELECT * FROM {t}")
            cols = [d[0] for d in cur.description]
            sql = f"INSERT INTO {t}({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})"
            while rows := cur.fetchmany(BATCH):
                dst.executemany(sql, [tuple(r) for r in rows])
        for t in SERIAL:
            dst.execute(f"SELECT setval(pg_get_serial_sequence('{t}', 'id'), COALESCE((SELECT MAX(id) FROM {t}), 0) + 1, "
                        "false)")
        copied = {t: dst.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in TABLES}
        wrong = {t: (counts[t], copied[t]) for t in TABLES if counts[t] != copied[t]}
        if wrong:
            sys.exit(f"Row counts differ (sqlite, postgres): {wrong}; nothing copied")
        dst.commit()                                          # all tables or none
    finally:
        dst.close()
        sqldb.close_pools()
    print("Copied. Now set DOC_CHAT_DATABASE_URL in .env and restart the app and workers.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
