"""Search database: a SQLite FTS5 full-text index in its own file.

It holds only *searchable metadata* (title, author, keywords, ...). Live data
such as copies available always comes from the relational database, so the
index can be dropped and rebuilt at any time without losing information.
"""
import re

from .db import connect

_FTS_COLUMNS = """
    title, author, keywords, description, department, rtype, genre,
    resource_id UNINDEXED,
    updated_at  UNINDEXED,
"""
# The 'categories' option keeps Bengali vowel signs (combining marks) inside a
# word, so Bangla titles and genre names are searchable. Older SQLite builds
# without it fall back to the plain tokenizer.
_TOKENIZERS = (
    "porter unicode61 remove_diacritics 2 categories 'L* N* Co Mn Mc'",
    "porter unicode61 remove_diacritics 2",
)

# bm25 column weights: title matters most, then author, keywords, genre ...
BM25_WEIGHTS = "10.0, 6.0, 4.0, 1.0, 1.0, 1.0, 3.0, 0.0, 0.0"

# Letters, digits, underscore plus the Bengali block (vowel signs are not \w).
WORD_RE = re.compile(r"[\w\u0980-\u09FF\u200c\u200d]+", re.UNICODE)


def _create_table(conn):
    last = None
    for tok in _TOKENIZERS:
        try:
            conn.execute(
                "CREATE VIRTUAL TABLE IF NOT EXISTS resources_fts USING fts5(%s tokenize = \"%s\")"
                % (_FTS_COLUMNS, tok.replace('"', ""))
            )
            return
        except Exception as exc:  # sqlite3.OperationalError: unknown option
            last = exc
    raise last


def _has_genre_column(conn):
    return any(r["name"] == "genre" for r in conn.execute("PRAGMA table_info(resources_fts)"))


def open_search_db(path):
    conn = connect(path)
    _create_table(conn)
    return conn


def init_search_db(path):
    """Create the index if needed. Returns True if an old-format index was
    discarded, in which case the caller must rebuild it (sync.reindex)."""
    conn = connect(path)
    try:
        _create_table(conn)
        if not _has_genre_column(conn):
            conn.execute("DROP TABLE resources_fts")
            _create_table(conn)
            return True
        return False
    finally:
        conn.close()


def build_match(query):
    """Turn free user text into a safe FTS5 MATCH expression, or None.

    Every word becomes a quoted prefix term, all combined with AND, so
    "oper sys" finds "Operating Systems" and FTS operators typed by the user
    (", *, NEAR, OR, -) can never cause a syntax error or change the query.
    """
    tokens = WORD_RE.findall(query or "")[:10]
    if not tokens:
        return None
    return " AND ".join('"%s"*' % t.replace('"', "") for t in tokens)


def _genre_text(row):
    """English + Bangla genre name, so either spelling finds the book."""
    try:
        return (row["genre"] or "").strip()
    except (KeyError, IndexError):
        return ""


def upsert(sconn, row):
    sconn.execute("DELETE FROM resources_fts WHERE resource_id = ?", (str(row["id"]),))
    sconn.execute(
        "INSERT INTO resources_fts "
        "(title, author, keywords, description, department, rtype, genre, resource_id, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (row["title"], row["author"], row["keywords"], row["description"],
         row["department"], row["rtype"], _genre_text(row), str(row["id"]), row["updated_at"]),
    )


def delete(sconn, resource_id):
    sconn.execute("DELETE FROM resources_fts WHERE resource_id = ?", (str(resource_id),))


def search(sconn, query, limit=1000):
    """Return resource ids ranked by relevance (best first)."""
    match = build_match(query)
    if match is None:
        return []
    rows = sconn.execute(
        "SELECT resource_id FROM resources_fts WHERE resources_fts MATCH ? "
        "ORDER BY bm25(resources_fts, %s) LIMIT ?" % BM25_WEIGHTS,
        (match, limit),
    ).fetchall()
    return [int(r["resource_id"]) for r in rows]


def clear(sconn):
    sconn.execute("DELETE FROM resources_fts")
