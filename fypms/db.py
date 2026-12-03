"""SQLite access layer.

* one connection per request (stored on flask.g) and always closed in teardown;
* PRAGMA foreign_keys=ON, busy_timeout and WAL journal on every connection;
* autocommit mode + explicit `transaction()` blocks (BEGIN IMMEDIATE ... COMMIT / ROLLBACK),
  so a failed request can never leave half-written data;
* all queries use bound parameters (no string-built SQL with user data).
"""
import os
import sqlite3
from contextlib import contextmanager

from flask import current_app, g

SCHEMA_FILE = os.path.join(os.path.dirname(__file__), "schema.sql")


def connect(path: str) -> sqlite3.Connection:
    """Open a configured connection to the SQLite file at *path*."""
    if path != ":memory:":
        folder = os.path.dirname(os.path.abspath(path))
        os.makedirs(folder, exist_ok=True)
    conn = sqlite3.connect(path, timeout=10, isolation_level=None)   # autocommit; we manage transactions
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 5000")
    if path != ":memory:":
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA synchronous = NORMAL")
    return conn


def get_db() -> sqlite3.Connection:
    """Return the request-scoped connection, opening it on first use."""
    if "db" not in g:
        g.db = connect(current_app.config["DATABASE"])
    return g.db


def close_db(_exc=None) -> None:
    db = g.pop("db", None)
    if db is not None:
        db.close()


@contextmanager
def transaction(db: sqlite3.Connection = None):
    """Run a block atomically: COMMIT on success, ROLLBACK on any exception."""
    db = db or get_db()
    db.execute("BEGIN IMMEDIATE")
    try:
        yield db
    except BaseException:
        db.execute("ROLLBACK")
        raise
    else:
        db.execute("COMMIT")


def init_db(path: str) -> None:
    """Create all tables/indexes (idempotent)."""
    conn = connect(path)
    try:
        with open(SCHEMA_FILE, encoding="utf-8") as fh:
            conn.executescript(fh.read())
    finally:
        conn.close()


def init_app(app) -> None:
    app.teardown_appcontext(close_db)
    init_db(app.config["DATABASE"])


def one(db, sql, params=()):
    return db.execute(sql, params).fetchone()


def all_rows(db, sql, params=()):
    return db.execute(sql, params).fetchall()
