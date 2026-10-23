"""One connection layer for SQLite (one server) or Postgres (several), with SQLite's interface.

Code written for sqlite3 keeps working unchanged on Postgres: execute(sql, params) with "?" placeholders, rows read
by column name or position (row["id"], row[0], dict(row)), cursor.rowcount / fetchone / fetchall / iteration,
commit, and close() (which returns a Postgres connection to its pool). What differs is handled here:
  - placeholders: "?" becomes "%s" (and a literal "%" is escaped);
  - schema: INTEGER PRIMARY KEY AUTOINCREMENT -> BIGSERIAL PRIMARY KEY, INTEGER -> BIGINT, REAL -> DOUBLE PRECISION
    (Postgres's REAL is single precision: a timestamp would lose its seconds);
  - SUM() and other numeric results come back as int / float, not Decimal (they go into JSON);
  - connections come from a pool (DB_POOL_SIZE per process), not one new connection per call;
  - the schema is created once under an advisory lock (several processes start together).
Write SQL both understand: no lastrowid (use INSERT ... RETURNING id), no SUM(boolean) (use CASE), no PRAGMA
(sqlite only, done in connect_sqlite)."""
import hashlib
import sqlite3
import threading
from contextlib import closing
from decimal import Decimal
from pathlib import Path
from typing import Dict, Optional

POOL_TIMEOUT_S = 30


def is_postgres(url: Optional[str]) -> bool:
    return bool(url) and url.strip().lower().startswith(("postgres://", "postgresql://"))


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


def pg_sql(sql: str) -> str:
    return sql.replace("%", "%%").replace("?", "%s")


def pg_schema(schema: str) -> str:
    return (schema.replace("INTEGER PRIMARY KEY AUTOINCREMENT", "BIGSERIAL PRIMARY KEY")
            .replace("INTEGER", "BIGINT").replace(" REAL", " DOUBLE PRECISION"))


class _Cursor:
    def __init__(self, cur):
        self._cur = cur

    @property
    def rowcount(self) -> int:
        return self._cur.rowcount

    def fetchone(self):
        return self._cur.fetchone()

    def fetchall(self):
        return self._cur.fetchall()

    def __iter__(self):
        return iter(self._cur.fetchall() if self._cur.description else [])


class PgConnection:
    """A pooled Postgres connection with sqlite3.Connection's methods. close() rolls back what was not committed
    and returns it to the pool."""

    def __init__(self, pool):
        self._pool = pool
        self._c = pool.getconn(timeout=POOL_TIMEOUT_S)

    def execute(self, sql: str, params=()):
        cur = self._c.cursor()
        cur.execute(pg_sql(sql), tuple(params) or None)
        return _Cursor(cur)

    def executemany(self, sql: str, seq):
        cur = self._c.cursor()
        cur.executemany(pg_sql(sql), [tuple(p) for p in seq])
        return _Cursor(cur)

    def commit(self):
        self._c.commit()

    def rollback(self):
        self._c.rollback()

    def close(self):
        if self._c is None:
            return
        try:
            self._c.rollback()
        finally:
            self._pool.putconn(self._c)
            self._c = None


_pools: Dict[str, object] = {}
_pools_lock = threading.Lock()


def connect_postgres(url: str, schema: str, pool_size: int = 20) -> PgConnection:
    """A connection from this process's pool for url; the schema created the first time (once per process)."""
    pool = _pools.get(url)
    if pool is None:
        with _pools_lock:
            pool = _pools.get(url)
            if pool is None:
                from psycopg_pool import ConnectionPool
                pool = ConnectionPool(url, min_size=1, max_size=max(2, pool_size), timeout=POOL_TIMEOUT_S,
                                      kwargs={"row_factory": _row_factory}, open=True, name="app-db")
                c = PgConnection(pool)
                try:
                    key = int(hashlib.sha1(schema.encode()).hexdigest()[:15], 16)
                    c.execute("SELECT pg_advisory_xact_lock(?)", (key,))
                    c._c.execute(pg_schema(schema))      # several statements, no parameters
                    c.commit()
                finally:
                    c.close()
                _pools[url] = pool
    return PgConnection(pool)


def close_pools():
    """Close every pool (tests; a process shutting down)."""
    with _pools_lock:
        for p in _pools.values():
            p.close()
        _pools.clear()
