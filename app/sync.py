"""Sync/index service: keeps the search database consistent with the relational one.

Pattern: transactional outbox.
  1. A catalog change and its outbox row are written in ONE relational transaction.
  2. process_outbox() drains pending rows into the search index afterwards.
  3. If the search DB is down, rows simply stay pending and are retried later
     (by the scheduler), so no update is ever lost.
  4. reconcile() detects drift; reindex() rebuilds the index from scratch.
"""
import logging

from . import search_index
from .db import tx
from .services import iso, utcnow

log = logging.getLogger("library.sync")


# A resource row plus its genre name(s) as one searchable text column.
ROW_SQL = (
    "SELECT r.*, TRIM(COALESCE(g.name, '') || ' ' || COALESCE(g.name_bn, '')) AS genre "
    "FROM resources r LEFT JOIN genres g ON g.id = r.genre_id "
)


def enqueue(conn, resource_id, op):
    """Record a catalog change. Call inside the same transaction as the change."""
    conn.execute(
        "INSERT INTO outbox (resource_id, op, created_at) VALUES (?, ?, ?)",
        (resource_id, op, iso(utcnow())),
    )


def process_outbox(conn, sconn, batch=1000):
    """Apply pending outbox rows to the search index. Returns number processed."""
    pending = conn.execute(
        "SELECT id, resource_id, op FROM outbox WHERE processed_at IS NULL ORDER BY id LIMIT ?",
        (batch,),
    ).fetchall()
    if not pending:
        return 0

    done_ids = []
    sconn.execute("BEGIN IMMEDIATE")
    try:
        for item in pending:
            row = conn.execute(ROW_SQL + "WHERE r.id = ?", (item["resource_id"],)).fetchone()
            if item["op"] == "delete" or row is None or row["deleted"]:
                search_index.delete(sconn, item["resource_id"])
            else:
                search_index.upsert(sconn, row)
            done_ids.append(item["id"])
        sconn.execute("COMMIT")
    except BaseException:
        sconn.execute("ROLLBACK")
        raise

    now = iso(utcnow())
    with tx(conn):
        conn.executemany(
            "UPDATE outbox SET processed_at = ? WHERE id = ?", [(now, i) for i in done_ids]
        )
    return len(done_ids)


def reconcile(conn, sconn):
    """Compare the two databases and report any differences."""
    db_rows = {
        r["id"]: r["updated_at"]
        for r in conn.execute("SELECT id, updated_at FROM resources WHERE deleted = 0")
    }
    idx_rows = {
        int(r["resource_id"]): r["updated_at"]
        for r in sconn.execute("SELECT resource_id, updated_at FROM resources_fts")
    }
    missing = sorted(set(db_rows) - set(idx_rows))
    orphans = sorted(set(idx_rows) - set(db_rows))
    stale = sorted(i for i in set(db_rows) & set(idx_rows) if db_rows[i] != idx_rows[i])
    pending = conn.execute("SELECT COUNT(*) FROM outbox WHERE processed_at IS NULL").fetchone()[0]
    return {
        "db_count": len(db_rows),
        "index_count": len(idx_rows),
        "missing_in_index": missing,
        "orphans_in_index": orphans,
        "stale_in_index": stale,
        "pending_outbox": pending,
        "consistent": not (missing or orphans or stale),
    }


def reindex(conn, sconn):
    """Rebuild the whole search index from the relational database."""
    rows = conn.execute(ROW_SQL + "WHERE r.deleted = 0").fetchall()
    sconn.execute("BEGIN IMMEDIATE")
    try:
        search_index.clear(sconn)
        for row in rows:
            search_index.upsert(sconn, row)
        sconn.execute("COMMIT")
    except BaseException:
        sconn.execute("ROLLBACK")
        raise
    now = iso(utcnow())
    with tx(conn):
        conn.execute("UPDATE outbox SET processed_at = ? WHERE processed_at IS NULL", (now,))
    return len(rows)
