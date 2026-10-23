"""The SQLite-to-Postgres layer (app/services/sqldb.py) and the copy script. The whole suite runs on Postgres with
TEST_POSTGRES_URL; these run everywhere."""
import importlib.util
import sqlite3
from contextlib import closing
from pathlib import Path

import app.main  # noqa: F401  (startup creates the app's tables in the test audit.db)
from app.core.config import get_settings
from app.services import sqldb


def test_sql_translation():
    assert sqldb.pg_sql("SELECT * FROM t WHERE a=? AND b LIKE 'x%'") == "SELECT * FROM t WHERE a=%s AND b ILIKE 'x%%'"
    assert sqldb.pg_sql("UPDATE t SET n=1 WHERE note LIKE 'seed: %'", with_params=False) == \
        "UPDATE t SET n=1 WHERE note ILIKE 'seed: %'"                      # sent as it is: "%" stays single
    schema = sqldb.pg_schema("CREATE TABLE t(id INTEGER PRIMARY KEY AUTOINCREMENT, n INTEGER, at REAL, b BLOB);"
                             "ALTER TABLE t ADD COLUMN x TEXT")
    assert "id BIGSERIAL PRIMARY KEY" in schema and "n BIGINT" in schema and "at DOUBLE PRECISION" in schema
    assert "b BYTEA" in schema and "ADD COLUMN IF NOT EXISTS x TEXT" in schema
    assert sqldb.is_postgres("postgresql://a@b/c") and not sqldb.is_postgres("") and not sqldb.is_postgres("x.db")


def test_rows_behave_like_sqlite_rows():
    r = sqldb.Row(("id", "name"), {"id": 0, "name": 1}, (7, "a"))
    assert r["name"] == "a" and r[0] == 7 and tuple(r) == (7, "a") and dict(zip(r.keys(), r)) == {"id": 7, "name": "a"}
    assert dict(r) == {"id": 7, "name": "a"} and len(r) == 2
    i, n = r
    assert (i, n) == (7, "a")
    s = sqlite3.connect(":memory:")
    s.row_factory = sqlite3.Row
    assert sqldb.table_exists(s, "t") is False
    s.execute("CREATE TABLE t(x)")
    assert sqldb.table_exists(s, "t") is True


def test_the_copy_script_creates_every_table_the_app_creates(tmp_path, monkeypatch):
    """A table added to the app later must be added to scripts/migrate_to_postgres.py too, or it is not copied."""
    spec = importlib.util.spec_from_file_location("migrate", Path(__file__).resolve().parents[1] / "scripts" /
                                                  "migrate_to_postgres.py")
    migrate = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migrate)
    s = get_settings()
    if sqldb.is_postgres(s.database_url):
        return                                           # the suite on Postgres: the app's tables are not in a file
    with closing(sqlite3.connect(s.audit_db)) as c:
        app_tables = set(migrate.sqlite_tables(c))
    assert {"users", "usage_ledger", "subscriptions", "rag_traces"} <= app_tables
    monkeypatch.setattr(s, "audit_db", tmp_path / "fresh.db")
    monkeypatch.setattr(s, "database_url", "")
    monkeypatch.setattr(migrate, "get_settings", lambda: s)
    migrate.create_main_schema("")                       # SQLite here: the same init code the copy runs on Postgres
    with closing(sqlite3.connect(tmp_path / "fresh.db")) as c:
        script_tables = set(migrate.sqlite_tables(c))
    assert app_tables <= script_tables, f"not created by the copy script: {app_tables - script_tables}"
