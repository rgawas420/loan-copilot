"""One connection layer for SQLite (one server) or Postgres (several), with SQLite's interface.

Code written for sqlite3 keeps working unchanged on Postgres: execute(sql, params) with "?" placeholders, rows read
by column name or position (row["id"], row[0], dict(row), row.keys()), cursor.rowcount / fetchone / fetchall /
iteration, commit / rollback, "with conn:" (commit, or roll back on an error), executescript, and close() (which
returns a Postgres connection to its pool). What differs is handled here:
  - placeholders: "?" becomes "%s" (and a literal "%" is escaped); LIKE becomes ILIKE (SQLite's LIKE ignores case);
  - schema: INTEGER PRIMARY KEY AUTOINCREMENT -> BIGSERIAL PRIMARY KEY, INTEGER -> BIGINT, REAL -> DOUBLE PRECISION
    (Postgres's REAL is single precision: a timestamp would lose its seconds); ADD COLUMN -> ADD COLUMN IF NOT EXISTS;
    executescript and DDL run under an advisory lock, so several processes starting together do not collide;
  - PRAGMA table_info(t) answers from information_schema (rows with "name"); every other PRAGMA does nothing;
  - BEGIN IMMEDIATE (SQLite's write lock before the first read) becomes BEGIN plus one database-wide advisory lock,
    so check-then-write transactions still run one at a time across every process;
  - Python bool and datetime parameters are stored as SQLite stores them (1 / 0, ISO text);
  - SUM() and other numeric results come back as int / float, not Decimal (they go into JSON);
  - connections come from a pool (DB_POOL_SIZE per process), not one new connection per call.
Write SQL both understand: no lastrowid (use INSERT ... RETURNING id), no INSERT OR IGNORE / REPLACE (use ON CONFLICT),
no SUM(boolean) (use CASE), no two-argument MAX / MIN (use CASE), no sqlite_master (use table_exists)."""
import hashlib
import re
import sqlite3
import threading
from contextlib import closing
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Dict, Optional

POOL_TIMEOUT_S = 30
WRITE_LOCK = 0x5157_4C49_5445        # pg_advisory_xact_lock key of BEGIN IMMEDIATE
SCHEMA_LOCK = 0x5343_4845_4D41       # ... of schema changes


def is_postgres(url: Optional[str]) -> bool:
    return bool(url) and url.strip().lower().startswith(("postgres://", "postgresql://"))


def table_exists(c, name: str) -> bool:
    """Whether the table exists, on either database."""
    if isinstance(c, PgConnection):
        return c.execute("SELECT to_regclass(?) IS NOT NULL", (name,)).fetchone()[0]
    return c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is not None


# ------------------------------------------------------------------ SQLite
def connect_sqlite(path: Path, schema: str, ready: set, lock: threading.Lock) -> sqlite3.Connection:
    """A connection to the SQLite file, the schema created on first use (ready: the paths already set up)."""
    if str(path) not in ready:
        with lock:
            path.parent.mkdir(parents=True, exist_ok=True)
            with closing(sqlite3.connect(path)) as c:
                c.execute("PRAGMA journal_mode=WAL")
                c.executescript(schema)
                c.commit()
            ready.add(str(path))
    c = sqlite3.connect(path, timeout=15)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA busy_timeout=15000")
    return c


# ------------------------------------------------------------------ Postgres
class Row:
    """A row like sqlite3.Row: read by column name or position, iterated and unpacked as its values, dict(row)."""
    __slots__ = ("_names", "_values", "_index")

    def __init__(self, names, index, values):
        self._names, self._index, self._values = names, index, values

    def __getitem__(self, key):
        return self._values[key if isinstance(key, (int, slice)) else self._index[key]]

    def keys(self):
        return list(self._names)

    def __iter__(self):
        return iter(self._values)

    def __len__(self):
        return len(self._values)

    def __eq__(self, other):
        return isinstance(other, Row) and self._names == other._names and self._values == other._values

    def __repr__(self):
        return f"Row({dict(zip(self._names, self._values))!r})"


def _plain(v):
    if isinstance(v, Decimal):
        return int(v) if v == v.to_integral_value() else float(v)
    return v


def _row_factory(cursor):
    names = tuple(d.name for d in cursor.description or [])
    index = {n: i for i, n in enumerate(names)}
    return lambda values: Row(names, index, tuple(map(_plain, values)))


_LIKE = re.compile(r"\bLIKE\b", re.I)
_ADD_COLUMN = re.compile(r"\bADD\s+COLUMN\s+(?!IF\s+NOT\s+EXISTS)", re.I)
_TABLE_INFO = re.compile(r"\s*PRAGMA\s+table_info\(\s*[\"']?(\w+)[\"']?\s*\)\s*;?\s*$", re.I)


def pg_sql(sql: str, with_params: bool = True) -> str:
    """SQLite's SQL in Postgres's terms. Without parameters psycopg sends the text as it is: "%" stays single."""
    sql = _LIKE.sub("ILIKE", sql)
    return sql.replace("%", "%%").replace("?", "%s") if with_params else sql


def pg_schema(schema: str) -> str:
    return _ADD_COLUMN.sub("ADD COLUMN IF NOT EXISTS ",
                           schema.replace("INTEGER PRIMARY KEY AUTOINCREMENT", "BIGSERIAL PRIMARY KEY")
                           .replace("INTEGER", "BIGINT").replace(" REAL", " DOUBLE PRECISION").replace(" BLOB", " BYTEA"))


class _Cursor:
    def __init__(self, cur=None):
        self._cur = cur

    @property
    def rowcount(self) -> int:
        return self._cur.rowcount if self._cur else -1

    @property
    def description(self):
        return self._cur.description if self._cur else None

    @property
    def lastrowid(self):
        raise NotImplementedError("Postgres has no lastrowid: use INSERT ... RETURNING id")

    def fetchone(self):
        return self._cur.fetchone() if self._cur and self._cur.description else None

    def fetchall(self):
        return self._cur.fetchall() if self._cur and self._cur.description else []

    def fetchmany(self, size: int = 1):
        return self._cur.fetchmany(size) if self._cur and self._cur.description else []

    def __iter__(self):
        return iter(self.fetchall())


class PgConnection:
    """A pooled Postgres connection with sqlite3.Connection's methods. autocommit=True is sqlite3's
    isolation_level=None (each statement on its own unless BEGIN ... COMMIT). close() rolls back what was not
    committed and returns it to the pool."""

    def __init__(self, pool, autocommit: bool = False):
        self._pool = pool
        self._c = pool.getconn(timeout=POOL_TIMEOUT_S)
        self._c.autocommit = autocommit

    def _run(self, sql: str, params=None):
        cur = self._c.cursor()
        cur.execute(sql, params)
        return _Cursor(cur)

    def execute(self, sql: str, params=()):
        head = sql.lstrip()[:16].upper()
        if head.startswith("PRAGMA"):
            m = _TABLE_INFO.match(sql)
            if not m:
                return _Cursor()                      # journal mode, busy timeout, foreign keys...: SQLite's own
            # SQLite's columns: cid, name, type, notnull, dflt_value, pk (dflt_value as SQL text, e.g. 'plan')
            return self._run(
                "SELECT c.ordinal_position - 1 AS cid, c.column_name AS name, upper(c.data_type) AS type, "
                "CASE WHEN c.is_nullable = 'NO' THEN 1 ELSE 0 END AS notnull, "
                "regexp_replace(c.column_default, '::[a-z ]+$', '') AS dflt_value, "
                "CASE WHEN EXISTS (SELECT 1 FROM information_schema.key_column_usage k JOIN "
                "information_schema.table_constraints t ON t.constraint_name = k.constraint_name "
                "AND t.table_schema = k.table_schema WHERE t.constraint_type = 'PRIMARY KEY' "
                "AND k.table_schema = c.table_schema AND k.table_name = c.table_name "
                "AND k.column_name = c.column_name) THEN 1 ELSE 0 END AS pk "
                "FROM information_schema.columns c WHERE c.table_schema = current_schema() AND c.table_name = %s "
                "ORDER BY c.ordinal_position", (m.group(1).lower(),))
        if head.startswith("BEGIN"):
            self._run("BEGIN")
            if "IMMEDIATE" in sql.upper() or "EXCLUSIVE" in sql.upper():
                self._run("SELECT pg_advisory_xact_lock(%s)", (WRITE_LOCK,))
            return _Cursor()
        if head.startswith(("CREATE", "ALTER", "DROP")):
            if not self._c.autocommit or self._c.info.transaction_status:   # in a transaction already
                self._run("SELECT pg_advisory_xact_lock(%s)", (SCHEMA_LOCK,))
            return self._run(pg_schema(sql))
        params = tuple(params or ())
        return self._run(pg_sql(sql, bool(params)), params or None)

    def executemany(self, sql: str, seq):
        cur = self._c.cursor()
        cur.executemany(pg_sql(sql), [tuple(p) for p in seq])
        return _Cursor(cur)

    def executescript(self, script: str):
        """Like sqlite3's: what was pending is committed first, then the script runs (one transaction here, under
        the schema lock)."""
        if self._c.info.transaction_status:
            self._c.commit()
        auto = self._c.autocommit
        self._c.autocommit = False
        try:
            self._run("SELECT pg_advisory_xact_lock(%s)", (SCHEMA_LOCK,))
            self._run(pg_schema(script))                  # several statements, no parameters
            self._c.commit()
        except BaseException:
            self._c.rollback()
            raise
        finally:
            self._c.autocommit = auto
        return _Cursor()

    def commit(self):
        self._c.commit()

    def rollback(self):
        self._c.rollback()

    def __enter__(self):
        return self

    def __exit__(self, kind, *_):
        if kind is None:
            self._c.commit()
        else:
            self._c.rollback()
        return False

    def close(self):
        if self._c is None:
            return
        try:
            if self._c.info.transaction_status:
                self._c.rollback()
            self._c.autocommit = False
        finally:
            self._pool.putconn(self._c)
            self._c = None


def _configure(conn):
    """Parameters stored as SQLite stores them: bool as 1 / 0, datetime and date as ISO text."""
    from psycopg.adapt import Dumper

    class BoolAsInt(Dumper):
        oid = conn.adapters.types["int8"].oid

        def dump(self, obj):
            return b"1" if obj else b"0"

    class IsoText(Dumper):
        oid = conn.adapters.types["text"].oid

        def dump(self, obj):
            return (obj.isoformat(" ") if isinstance(obj, datetime) else obj.isoformat()).encode()

    conn.adapters.register_dumper(bool, BoolAsInt)
    conn.adapters.register_dumper(datetime, IsoText)
    conn.adapters.register_dumper(date, IsoText)


_pools: Dict[str, object] = {}
_schemas: set = set()                     # (url, schema hash) created in this process
_pools_lock = threading.Lock()


def _pool(url: str, pool_size: int):
    pool = _pools.get(url)
    if pool is None:
        with _pools_lock:
            pool = _pools.get(url)
            if pool is None:
                from psycopg_pool import ConnectionPool
                pool = ConnectionPool(url, min_size=1, max_size=max(2, pool_size), timeout=POOL_TIMEOUT_S,
                                      kwargs={"row_factory": _row_factory}, configure=_configure, open=True,
                                      name="app-db")
                _pools[url] = pool
    return pool


def connect_postgres(url: str, schema: str = "", pool_size: int = 20, autocommit: bool = False) -> PgConnection:
    """A connection from this process's pool for url; schema (if any) created the first time, once per process."""
    pool = _pool(url, pool_size)
    key = (url, hashlib.sha1(schema.encode()).hexdigest())
    if schema and key not in _schemas:
        with _pools_lock:
            if key not in _schemas:
                with closing(PgConnection(pool)) as c:
                    c.executescript(schema)
                _schemas.add(key)
    return PgConnection(pool, autocommit=autocommit)


def close_pools():
    """Close every pool (tests; a process shutting down)."""
    with _pools_lock:
        for p in _pools.values():
            p.close()
        _pools.clear()
        _schemas.clear()
