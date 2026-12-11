"""Create demo data:  python seed.py [--reset] [--with-loans]

Safe to re-run on an existing database: it only ADDS missing genres/books and fills in
the genre and cover of demo books that have none. Nothing else is changed.

Demo accounts (CHANGE OR DELETE THESE before any real deployment):
    librarian / lib12345      (role: librarian)
    student1  / stud12345     (role: member)
    faculty1  / fac12345      (role: member)
"""
import argparse
import os
import sys
from datetime import timedelta

from werkzeug.security import generate_password_hash

from app import create_app
from app import db, search_index, sync
from app.config import Config
from app.services import borrow, iso, utcnow
from demo_data import GENRES, RESOURCES, cover_url

USERS = [
    ("librarian", "Central Librarian", "lib12345", "librarian"),
    ("student1", "Demo Student", "stud12345", "member"),
    ("faculty1", "Demo Faculty Member", "fac12345", "member"),
]

def seed_catalogue(conn, now):
    """Add missing genres and demo books; fill genre/cover on existing demo books that lack them."""
    for pos, (name, name_bn, hue) in enumerate(GENRES, start=1):
        if not conn.execute("SELECT 1 FROM genres WHERE name = ?", (name,)).fetchone():
            conn.execute(
                "INSERT INTO genres (name, name_bn, hue, sort_order, created_at) VALUES (?,?,?,?,?)",
                (name, name_bn, hue, pos, now),
            )
    gid = {r["name"]: r["id"] for r in conn.execute("SELECT id, name FROM genres")}
    for t, a, ty, isbn, yr, dept, kw, desc, copies, genre, _bn in RESOURCES:
        row = conn.execute(
            "SELECT id, genre_id, cover FROM resources WHERE title = ? AND author = ? AND deleted = 0", (t, a)
        ).fetchone()
        if row is None:
            cur = conn.execute(
                "INSERT INTO resources (title, author, rtype, isbn, year, department, keywords, description, "
                "copies_total, copies_available, genre_id, cover, created_at, updated_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (t, a, ty, isbn, yr, dept, kw, desc, copies, copies, gid[genre], cover_url(t), now, now),
            )
            sync.enqueue(conn, cur.lastrowid, "upsert")
        elif row["genre_id"] is None or not row["cover"]:
            conn.execute(
                "UPDATE resources SET genre_id = COALESCE(genre_id, ?), cover = CASE WHEN cover = '' THEN ? ELSE cover END, "
                "updated_at = ? WHERE id = ?",
                (gid[genre], cover_url(t), now, row["id"]),
            )
            sync.enqueue(conn, row["id"], "upsert")


def seed(reset=False, with_loans=False):
    if reset:
        for path in (Config.DB_PATH, Config.SEARCH_DB_PATH):
            for suffix in ("", "-wal", "-shm"):
                if os.path.exists(path + suffix):
                    os.remove(path + suffix)

    app = create_app({"SCHEDULER_ENABLED": False})
    conn = db.connect(app.config["DB_PATH"])
    sconn = search_index.open_search_db(app.config["SEARCH_DB_PATH"])
    now = iso(utcnow())
    try:
        for username, full_name, password, role in USERS:
            if not conn.execute("SELECT 1 FROM users WHERE username = ?", (username,)).fetchone():
                conn.execute(
                    "INSERT INTO users (username, full_name, password_hash, role, created_at) VALUES (?,?,?,?,?)",
                    (username, full_name, generate_password_hash(password), role, now),
                )
        seed_catalogue(conn, now)
        sync.process_outbox(conn, sconn)

        if with_loans and conn.execute("SELECT COUNT(*) FROM loans").fetchone()[0] == 0:
            student = conn.execute("SELECT id FROM users WHERE username='student1'").fetchone()["id"]
            faculty = conn.execute("SELECT id FROM users WHERE username='faculty1'").fetchone()["id"]
            ids = [r["id"] for r in conn.execute("SELECT id FROM resources ORDER BY id LIMIT 3")]
            borrow(conn, student, ids[0], 14, 3)
            borrow(conn, student, ids[1], 14, 3)
            # A back-dated loan so the overdue view has something to show:
            borrow(conn, faculty, ids[2], 14, 3, now=utcnow() - timedelta(days=20))
        report = sync.reconcile(conn, sconn)
        print("Seeded: %d resources, index consistent=%s" % (report["db_count"], report["consistent"]))
    finally:
        conn.close()
        sconn.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--reset", action="store_true", help="delete existing databases first")
    parser.add_argument("--with-loans", action="store_true", help="add sample loans (incl. one overdue)")
    args = parser.parse_args()
    seed(args.reset, args.with_loans)
    print("Demo logins: librarian/lib12345, student1/stud12345, faculty1/fac12345")
    sys.exit(0)
