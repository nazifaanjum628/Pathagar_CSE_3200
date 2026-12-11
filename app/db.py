"""Relational database (SQLite): schema, connections and a transaction helper.

This database is the single source of truth for all transactional data.
The search database (see search_index.py) is derived from it.
"""
import os
import sqlite3
from contextlib import contextmanager

from flask import current_app, g

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    username      TEXT NOT NULL UNIQUE COLLATE NOCASE,
    full_name     TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    role          TEXT NOT NULL CHECK (role IN ('member', 'librarian')),
    created_at    TEXT NOT NULL,
    active        INTEGER NOT NULL DEFAULT 1
);

-- Genres shown as the sideways-scrolling strip on the search page.
CREATE TABLE IF NOT EXISTS genres (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    name       TEXT NOT NULL UNIQUE COLLATE NOCASE,
    name_bn    TEXT NOT NULL DEFAULT '',
    hue        INTEGER NOT NULL DEFAULT 160 CHECK (hue BETWEEN 0 AND 359),
    sort_order INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS resources (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    title            TEXT NOT NULL,
    author           TEXT NOT NULL,
    rtype            TEXT NOT NULL CHECK (rtype IN ('book', 'thesis', 'journal', 'report')),
    isbn             TEXT,
    year             INTEGER,
    department       TEXT NOT NULL DEFAULT '',
    keywords         TEXT NOT NULL DEFAULT '',
    description      TEXT NOT NULL DEFAULT '',
    copies_total     INTEGER NOT NULL CHECK (copies_total BETWEEN 1 AND 100),
    copies_available INTEGER NOT NULL CHECK (copies_available >= 0),
    genre_id         INTEGER REFERENCES genres(id) ON DELETE SET NULL,
    cover            TEXT NOT NULL DEFAULT '',
    deleted          INTEGER NOT NULL DEFAULT 0,
    created_at       TEXT NOT NULL,
    updated_at       TEXT NOT NULL,
    CHECK (copies_available <= copies_total)
);
CREATE INDEX IF NOT EXISTS idx_resources_deleted ON resources(deleted);

CREATE TABLE IF NOT EXISTS loans (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    resource_id INTEGER NOT NULL REFERENCES resources(id),
    user_id     INTEGER NOT NULL REFERENCES users(id),
    borrowed_at TEXT NOT NULL,
    due_at      TEXT NOT NULL,
    returned_at TEXT,
    renewals    INTEGER NOT NULL DEFAULT 0,
    status      TEXT NOT NULL CHECK (status IN ('active', 'overdue', 'returned'))
);
CREATE INDEX IF NOT EXISTS idx_loans_user ON loans(user_id, status);
CREATE INDEX IF NOT EXISTS idx_loans_resource ON loans(resource_id, status);

-- Transactional outbox: every catalog change writes a row here in the SAME
-- transaction as the change. The sync service drains it into the search index.
CREATE TABLE IF NOT EXISTS outbox (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    resource_id  INTEGER NOT NULL,
    op           TEXT NOT NULL CHECK (op IN ('upsert', 'delete')),
    created_at   TEXT NOT NULL,
    processed_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_outbox_pending ON outbox(processed_at);

CREATE TABLE IF NOT EXISTS search_log (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    query      TEXT NOT NULL,
    results    INTEGER NOT NULL,
    ms         REAL NOT NULL,
    mode       TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""


def connect(path):
    """Open a SQLite connection in autocommit mode (transactions are explicit, see tx())."""
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    conn = sqlite3.connect(path, timeout=15, isolation_level=None, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    return conn


@contextmanager
def tx(conn):
    """Run a block inside BEGIN IMMEDIATE ... COMMIT; roll back on any exception.

    BEGIN IMMEDIATE takes the write lock up front, so two people borrowing the
    last copy at the same moment are serialised instead of both succeeding.
    """
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    else:
        conn.execute("COMMIT")


def _columns(conn, table):
    return {r["name"] for r in conn.execute("PRAGMA table_info(%s)" % table)}


def migrate(conn):
    """Bring a database created by an older version up to the current schema.

    Safe to run on every start: each step only acts when something is missing,
    and no existing row is ever changed or removed.
    """
    if "genre_id" not in _columns(conn, "resources"):
        conn.execute("ALTER TABLE resources ADD COLUMN genre_id INTEGER REFERENCES genres(id) ON DELETE SET NULL")
    if "cover" not in _columns(conn, "resources"):
        conn.execute("ALTER TABLE resources ADD COLUMN cover TEXT NOT NULL DEFAULT ''")
    if "active" not in _columns(conn, "users"):
        conn.execute("ALTER TABLE users ADD COLUMN active INTEGER NOT NULL DEFAULT 1")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_resources_genre ON resources(genre_id)")


def init_db(path):
    conn = connect(path)
    try:
        conn.executescript(SCHEMA)
        migrate(conn)
    finally:
        conn.close()


# ---- Flask per-request connections ---------------------------------------

def get_db():
    if "db" not in g:
        g.db = connect(current_app.config["DB_PATH"])
    return g.db


def get_search_db():
    if "search_db" not in g:
        from . import search_index
        g.search_db = search_index.open_search_db(current_app.config["SEARCH_DB_PATH"])
    return g.search_db


def close_connections(_exc=None):
    for key in ("db", "search_db"):
        conn = g.pop(key, None)
        if conn is not None:
            try:
                conn.close()
            except Exception:  # pragma: no cover - best effort
                pass
