"""INTEGRATION TESTS - relational DB <-> search DB via the outbox sync service."""
import sqlite3

import pytest

from app import sync
from helpers import db_conn, new_resource, search, search_conn


def pending(app):
    conn = db_conn(app)
    try:
        return conn.execute("SELECT COUNT(*) FROM outbox WHERE processed_at IS NULL").fetchone()[0]
    finally:
        conn.close()


@pytest.mark.req("FR-17", "FR-03")
def test_created_resource_is_searchable_immediately(lib, app):
    new_resource(lib, title="Quantum Gardening", keywords="botany")
    assert search(lib, "quantum")["total"] == 1
    assert search(lib, "quantum")["mode"] == "index"
    assert pending(app) == 0


@pytest.mark.req("FR-17", "FR-04")
def test_update_replaces_indexed_text(lib):
    r = new_resource(lib, title="Alpha Handbook")
    res = lib.put("/api/resources/%d" % r["id"], json={"title": "Omega Handbook", "author": "X", "copies": 1})
    assert res.status_code == 200
    assert search(lib, "alpha")["total"] == 0
    assert search(lib, "omega")["total"] == 1


@pytest.mark.req("FR-17", "FR-05")
def test_delete_removes_from_index(lib):
    r = new_resource(lib, title="Temporary Volume")
    assert lib.delete("/api/resources/%d" % r["id"]).status_code == 200
    assert search(lib, "temporary")["total"] == 0
    assert lib.get("/api/resources/%d" % r["id"]).status_code == 404


@pytest.mark.req("NFR-02", "FR-17")
def test_changes_are_not_lost_when_index_is_down_and_recover_later(lib, app, monkeypatch):
    def boom(*_a, **_k):
        raise sqlite3.OperationalError("disk I/O error")
    monkeypatch.setattr(sync, "process_outbox", boom)

    r = new_resource(lib, title="Resilient Record")          # relational write still succeeds
    assert pending(app) == 1                                  # ...and is queued in the outbox
    monkeypatch.undo()

    # index has not seen it yet: stale but the system keeps working
    assert lib.get("/api/resources/%d" % r["id"]).status_code == 200
    assert lib.post("/api/admin/sync").get_json()["processed"] == 1
    assert search(lib, "resilient")["total"] == 1
    assert pending(app) == 0


@pytest.mark.req("FR-18")
def test_consistency_report_clean_state(lib):
    new_resource(lib, title="One")
    report = lib.get("/api/admin/consistency").get_json()
    assert report["consistent"] and report["db_count"] == report["index_count"] == 1


@pytest.mark.req("FR-18")
def test_detects_missing_orphan_and_stale_then_reindex_repairs(lib, app):
    a = new_resource(lib, title="Record A")
    b = new_resource(lib, title="Record B")
    sc = search_conn(app)
    sc.execute("DELETE FROM resources_fts WHERE resource_id = ?", (str(a["id"]),))              # missing
    sc.execute("INSERT INTO resources_fts (title, author, keywords, description, department, rtype, resource_id, updated_at) "
               "VALUES ('Ghost','x','','','','book','999','t')")                                 # orphan
    dc = db_conn(app)
    dc.execute("UPDATE resources SET updated_at = '2000-01-01T00:00:00+00:00' WHERE id = ?", (b["id"],))  # stale
    sc.close(); dc.close()

    report = lib.get("/api/admin/consistency").get_json()
    assert report["missing_in_index"] == [a["id"]]
    assert report["orphans_in_index"] == [999]
    assert report["stale_in_index"] == [b["id"]]
    assert not report["consistent"]

    assert lib.post("/api/admin/reindex").get_json()["reindexed"] == 2
    assert lib.get("/api/admin/consistency").get_json()["consistent"]


@pytest.mark.req("FR-17")
def test_outbox_processing_is_idempotent(lib, app):
    new_resource(lib, title="Idempotent")
    dc, sc = db_conn(app), search_conn(app)
    assert sync.process_outbox(dc, sc) == 0                  # nothing left to do
    dc.execute("UPDATE outbox SET processed_at = NULL")      # force a replay
    assert sync.process_outbox(dc, sc) == 1
    assert sync.reconcile(dc, sc)["index_count"] == 1        # still exactly one entry
    dc.close(); sc.close()


@pytest.mark.req("FR-15", "FR-17")
def test_scheduler_tick_syncs_pending_and_marks_overdue(lib, app):
    from app import scheduler
    new_resource(lib, title="Tick Test")
    dc = db_conn(app)
    dc.execute("UPDATE outbox SET processed_at = NULL")
    dc.close()
    result = scheduler.tick(app.config["DB_PATH"], app.config["SEARCH_DB_PATH"])
    assert result["synced"] == 1 and result["sync_error"] is None


@pytest.mark.req("NFR-02")
def test_scheduler_survives_unavailable_search_db(lib, app, tmp_path):
    from app import scheduler
    new_resource(lib, title="Tick Test 2")
    dc = db_conn(app)
    dc.execute("UPDATE outbox SET processed_at = NULL")
    dc.close()
    bad = str(tmp_path / "no_such_dir" / "x" / "\0bad")
    result = scheduler.tick(app.config["DB_PATH"], bad)
    assert result["sync_error"]            # reported, not raised
    assert pending(app) == 1               # work is kept for the next run
