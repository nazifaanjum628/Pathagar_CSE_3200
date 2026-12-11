"""Background scheduler: marks overdue loans and retries pending search-index updates."""
import logging
import threading

from . import search_index, sync
from .db import connect
from .services import mark_overdue

log = logging.getLogger("library.scheduler")


def tick(db_path, search_path, now=None):
    """One scheduler run. Safe to call directly (tests do)."""
    result = {"overdue_marked": 0, "synced": 0, "sync_error": None}
    conn = connect(db_path)
    try:
        result["overdue_marked"] = mark_overdue(conn, now)
        try:
            sconn = search_index.open_search_db(search_path)
            try:
                result["synced"] = sync.process_outbox(conn, sconn)
            finally:
                sconn.close()
        except Exception as exc:  # search DB down: outbox keeps the work for the next tick
            result["sync_error"] = str(exc)
            log.warning("Scheduler could not sync search index: %s", exc)
    finally:
        conn.close()
    return result


class Scheduler(threading.Thread):
    def __init__(self, db_path, search_path, interval):
        super().__init__(name="library-scheduler", daemon=True)
        self.db_path, self.search_path, self.interval = db_path, search_path, interval
        self._stop_event = threading.Event()

    def run(self):
        while not self._stop_event.wait(self.interval):
            try:
                tick(self.db_path, self.search_path)
            except Exception:  # never let the thread die
                log.exception("Scheduler tick failed")

    def stop(self):
        self._stop_event.set()


def start(app):
    scheduler = Scheduler(
        app.config["DB_PATH"], app.config["SEARCH_DB_PATH"],
        app.config["SCHEDULER_INTERVAL_SECONDS"],
    )
    scheduler.start()
    return scheduler
