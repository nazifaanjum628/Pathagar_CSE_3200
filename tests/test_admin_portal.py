"""Admin portal: genres, cover images, member management, Bangla search, upgrade of old databases."""
import io
import os
import sqlite3

import pytest
from werkzeug.security import generate_password_hash

from app import create_app
from app import search_index as si
from helpers import db_conn, login, new_resource, search

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
JPG = b"\xff\xd8\xff\xe0" + b"\x00" * 64
WEBP = b"RIFF\x00\x00\x00\x00WEBP" + b"\x00" * 32


def make_genre(client, name="Bangla Literature", name_bn="বাংলা সাহিত্য", **extra):
    res = client.post("/api/genres", json={"name": name, "name_bn": name_bn, **extra})
    assert res.status_code == 201, res.get_json()
    return res.get_json()


# ---- genres -----------------------------------------------------------------

@pytest.mark.req("FR-19")
def test_genre_crud_and_validation(lib):
    g = make_genre(lib)
    assert g["name"] == "Bangla Literature" and g["count"] == 0 and 0 <= g["hue"] <= 359
    assert lib.post("/api/genres", json={"name": "bangla literature"}).status_code == 409   # case-insensitive
    bad = lib.post("/api/genres", json={"name": "x", "hue": 999})
    assert bad.status_code == 422 and {"name", "hue"} <= set(bad.get_json()["details"])
    up = lib.put("/api/genres/%d" % g["id"], json={"name": "Bangla Books", "name_bn": "বই", "hue": 10})
    assert up.status_code == 200 and up.get_json()["name"] == "Bangla Books" and up.get_json()["hue"] == 10
    assert lib.put("/api/genres/999", json={"name": "Nope"}).status_code == 404
    assert lib.delete("/api/genres/%d" % g["id"]).status_code == 200
    assert lib.get("/api/genres").get_json()["items"] == []


@pytest.mark.req("FR-19", "FR-02")
def test_genres_are_public_to_read_but_librarian_only_to_change(app, lib, alice):
    g = make_genre(lib)
    assert app.test_client().get("/api/genres").status_code == 200
    assert app.test_client().post("/api/genres", json={"name": "Anything"}).status_code == 401
    assert alice.post("/api/genres", json={"name": "Anything"}).status_code == 403
    assert alice.put("/api/genres/%d" % g["id"], json={"name": "Hacked"}).status_code == 403
    assert alice.delete("/api/genres/%d" % g["id"]).status_code == 403
    assert alice.post("/api/genres/%d/move" % g["id"], json={"direction": "up"}).status_code == 403


@pytest.mark.req("FR-19")
def test_genre_order_can_be_changed(lib):
    a, b, c = (make_genre(lib, n, "") for n in ("Alpha", "Beta", "Gamma"))
    names = lambda items: [g["name"] for g in items]  # noqa: E731
    assert names(lib.get("/api/genres").get_json()["items"]) == ["Alpha", "Beta", "Gamma"]
    res = lib.post("/api/genres/%d/move" % c["id"], json={"direction": "up"})
    assert names(res.get_json()["items"]) == ["Alpha", "Gamma", "Beta"]
    res = lib.post("/api/genres/%d/move" % a["id"], json={"direction": "up"})  # already first: no change
    assert names(res.get_json()["items"]) == ["Alpha", "Gamma", "Beta"]
    assert lib.post("/api/genres/%d/move" % a["id"], json={"direction": "sideways"}).status_code == 422


@pytest.mark.req("FR-19", "FR-08")
def test_resource_genre_assignment_and_filter(app, lib):
    lit, sci = make_genre(lib), make_genre(lib, "Science", "বিজ্ঞান")
    r1 = new_resource(lib, title="Pather Panchali", genre_id=lit["id"])
    new_resource(lib, title="Physics Basics", genre_id=sci["id"])
    new_resource(lib, title="Loose Book")
    assert r1["genre"] == "Bangla Literature" and r1["genre_bn"] == "বাংলা সাহিত্য"

    page = lib.get("/api/resources", query_string={"genre": lit["id"]}).get_json()
    assert [i["title"] for i in page["items"]] == ["Pather Panchali"]
    both = search(lib, "pather", genre=sci["id"])           # text query AND genre filter
    assert both["total"] == 0
    assert search(lib, "pather", genre=lit["id"])["total"] == 1
    counts = {g["name"]: g["count"] for g in lib.get("/api/genres").get_json()["items"]}
    assert counts == {"Bangla Literature": 1, "Science": 1}

    bad = lib.post("/api/resources", json={"title": "T", "author": "A", "genre_id": 12345})
    assert bad.status_code == 422 and "genre_id" in bad.get_json()["details"]
    bad = lib.post("/api/resources", json={"title": "T", "author": "A", "genre_id": "abc"})
    assert bad.status_code == 422


@pytest.mark.req("FR-19", "FR-17")
def test_genre_name_is_searchable_and_follows_rename_and_delete(app, lib):
    g = make_genre(lib, "Poetry", "কবিতা")
    new_resource(lib, title="Collected Works", genre_id=g["id"])
    assert search(lib, "poetry")["total"] == 1 and search(lib, "কবিতা")["total"] == 1

    lib.put("/api/genres/%d" % g["id"], json={"name": "Lyrics", "name_bn": "পদ্য"})
    assert search(lib, "poetry")["total"] == 0 and search(lib, "lyrics")["total"] == 1
    assert search(lib, "পদ্য")["total"] == 1

    res = lib.delete("/api/genres/%d" % g["id"])
    assert res.get_json()["books_uncategorised"] == 1
    assert search(lib, "lyrics")["total"] == 0
    book = search(lib, "collected")["items"][0]
    assert book["genre_id"] is None and book["genre"] == ""                  # book itself survives


@pytest.mark.req("FR-19", "FR-17")
def test_index_stays_consistent_after_genre_changes(app, lib):
    g = make_genre(lib)
    for i in range(3):
        new_resource(lib, title="Book %d" % i, genre_id=g["id"])
    lib.put("/api/genres/%d" % g["id"], json={"name": "Renamed"})
    lib.delete("/api/genres/%d" % g["id"])
    assert lib.get("/api/admin/consistency").get_json()["consistent"] is True


@pytest.mark.req("FR-19", "FR-06")
def test_csv_import_maps_genre_by_name(lib):
    make_genre(lib)
    csv_text = ("title,author,genre\nGitanjali,Tagore,Bangla Literature\nDevdas,Sarat,বাংলা সাহিত্য\n"
                "Mystery Book,Nobody,No Such Genre\nPlain,Someone,\n")
    res = lib.post("/api/resources/import", json={"csv": csv_text}).get_json()
    assert res["imported"] == 3 and len(res["errors"]) == 1 and "genre" in res["errors"][0]["errors"]
    assert search(lib, "gitanjali")["items"][0]["genre"] == "Bangla Literature"
    assert search(lib, "devdas")["items"][0]["genre"] == "Bangla Literature"


# ---- covers -----------------------------------------------------------------

def upload(client, rid, data, name="cover.png"):
    return client.post("/api/resources/%d/cover" % rid, data={"file": (io.BytesIO(data), name)},
                       content_type="multipart/form-data")


@pytest.mark.req("FR-20")
@pytest.mark.parametrize("blob,ext", [(PNG, "png"), (JPG, "jpg"), (WEBP, "webp")])
def test_cover_upload_is_served_and_replaced(app, lib, blob, ext):
    r = new_resource(lib)
    res = upload(lib, r["id"], blob, "x." + ext)
    assert res.status_code == 200
    url = res.get_json()["cover"]
    assert url.startswith("/uploads/covers/") and url.endswith("." + ext)
    served = app.test_client().get(url)
    assert served.status_code == 200 and served.data == blob
    assert served.headers["X-Content-Type-Options"] == "nosniff"
    assert search(lib, "sample")["items"][0]["cover"] == url

    again = upload(lib, r["id"], PNG).get_json()["cover"]                  # replacing deletes the old file
    assert app.test_client().get(url).status_code == 404 or again == url
    assert lib.delete("/api/resources/%d/cover" % r["id"]).status_code == 200
    assert lib.get("/api/resources/%d" % r["id"]).get_json()["cover"] == ""


@pytest.mark.req("FR-20", "NFR-03")
def test_cover_upload_rejects_unsafe_or_oversized_files(lib):
    r = new_resource(lib)
    svg = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'
    assert upload(lib, r["id"], svg, "evil.png").status_code == 422          # extension is ignored, content is checked
    assert upload(lib, r["id"], b"GIF89a....", "a.gif").status_code == 422
    assert upload(lib, r["id"], PNG + b"\x00" * (1024 * 1024), "big.png").status_code == 413
    assert lib.post("/api/resources/%d/cover" % r["id"]).status_code == 400  # no file at all
    assert upload(lib, 9999, PNG).status_code == 404


@pytest.mark.req("FR-20", "FR-02")
def test_cover_upload_is_librarian_only(app, lib, alice):
    r = new_resource(lib)
    assert upload(alice, r["id"], PNG).status_code == 403
    assert upload(app.test_client(), r["id"], PNG).status_code == 401
    assert alice.delete("/api/resources/%d/cover" % r["id"]).status_code == 403


@pytest.mark.req("FR-20")
def test_editing_a_resource_keeps_its_cover(lib):
    r = new_resource(lib)
    url = upload(lib, r["id"], PNG).get_json()["cover"]
    res = lib.put("/api/resources/%d" % r["id"], json={"title": "Renamed", "author": "A", "copies": 1})
    assert res.get_json()["cover"] == url


@pytest.mark.req("FR-20")
def test_uploaded_cover_path_cannot_escape_folder(app):
    c = app.test_client()
    assert c.get("/uploads/covers/../../library.db").status_code == 404
    assert c.get("/uploads/covers/%2e%2e/library.db").status_code == 404


# ---- member management ------------------------------------------------------

@pytest.mark.req("FR-21", "FR-02")
def test_member_admin_is_librarian_only(app, alice):
    assert alice.get("/api/admin/members").status_code == 403
    assert alice.post("/api/admin/members", json={}).status_code == 403
    assert alice.put("/api/admin/members/1", json={}).status_code == 403
    assert app.test_client().get("/api/admin/members").status_code == 401


@pytest.mark.req("FR-21")
def test_librarian_creates_lists_and_edits_members(app, lib):
    res = lib.post("/api/admin/members", json={"username": "carol", "full_name": "Carol", "password": "pass1234"})
    assert res.status_code == 201 and res.get_json()["role"] == "member" and res.get_json()["active"] is True
    assert login(app, "carol", "pass1234")                                  # can log in with the password set by the admin
    assert lib.post("/api/admin/members", json={"username": "CAROL", "full_name": "x", "password": "pass1234"}).status_code == 409
    bad = lib.post("/api/admin/members", json={"username": "x", "full_name": "", "password": "1"})
    assert bad.status_code == 422 and {"username", "full_name", "password"} <= set(bad.get_json()["details"])

    listing = lib.get("/api/admin/members", query_string={"q": "carol"}).get_json()
    assert listing["total"] == 1 and listing["items"][0]["username"] == "carol"
    assert lib.get("/api/admin/members", query_string={"role": "librarian"}).get_json()["total"] == 1

    uid = res.get_json()["id"]
    up = lib.put("/api/admin/members/%d" % uid, json={"full_name": "Carol Z", "role": "librarian", "password": "newpass99"})
    assert up.status_code == 200 and up.get_json()["role"] == "librarian"
    assert login(app, "carol", "newpass99")                                 # password reset works
    assert lib.put("/api/admin/members/9999", json={"full_name": "x"}).status_code == 404


@pytest.mark.req("FR-21")
def test_disabled_member_cannot_log_in_or_use_existing_session(app, lib, alice):
    uid = db_conn(app).execute("SELECT id FROM users WHERE username='alice'").fetchone()["id"]
    assert alice.get("/api/loans/mine").status_code == 200
    assert lib.put("/api/admin/members/%d" % uid, json={"active": False}).status_code == 200
    assert alice.get("/api/loans/mine").status_code == 401                  # live session is cut off
    res = app.test_client().post("/api/auth/login", json={"username": "alice", "password": "secret1"})
    assert res.status_code == 403 and "disabled" in res.get_json()["error"]
    lib.put("/api/admin/members/%d" % uid, json={"active": True})
    assert login(app, "alice")


@pytest.mark.req("FR-21")
def test_cannot_lock_the_library_out_of_admin(app, lib):
    me = db_conn(app).execute("SELECT id FROM users WHERE username='librarian'").fetchone()["id"]
    assert lib.put("/api/admin/members/%d" % me, json={"role": "member"}).status_code == 409
    assert lib.put("/api/admin/members/%d" % me, json={"active": False}).status_code == 409
    # a second librarian may be demoted by the first, but never the last one
    other = lib.post("/api/admin/members", json={"username": "lib2", "full_name": "L2", "password": "pass1234", "role": "librarian"}).get_json()
    assert lib.put("/api/admin/members/%d" % other["id"], json={"role": "member"}).status_code == 200
    # and a member with books out cannot be disabled
    alice_id = db_conn(app).execute("SELECT id FROM users WHERE username='alice'").fetchone()["id"]
    r = new_resource(lib)
    lib.post("/api/resources/%d/borrow" % r["id"], json={"username": "alice"})
    res = lib.put("/api/admin/members/%d" % alice_id, json={"active": False})
    assert res.status_code == 409 and "on loan" in res.get_json()["error"]


@pytest.mark.req("FR-21")
def test_cannot_issue_a_book_to_a_disabled_member(app, lib):
    uid = db_conn(app).execute("SELECT id FROM users WHERE username='bob'").fetchone()["id"]
    lib.put("/api/admin/members/%d" % uid, json={"active": False})
    r = new_resource(lib)
    assert lib.post("/api/resources/%d/borrow" % r["id"], json={"username": "bob"}).status_code == 409


# ---- Bangla text ------------------------------------------------------------

@pytest.mark.req("FR-22", "FR-07")
def test_bangla_words_are_searchable_by_prefix(lib):
    new_resource(lib, title="Pather Panchali", keywords="পথের পাঁচালী bangla novel")
    for q in ("পথের", "পাঁচালী", "পাঁচ", "pather"):
        assert search(lib, q)["total"] == 1, q
    assert search(lib, "গীতাঞ্জলি")["total"] == 0


@pytest.mark.req("FR-22")
def test_bangla_query_tokens_keep_vowel_signs():
    assert si.build_match("পথের পাঁচালী") == '"পথের"* AND "পাঁচালী"*'


# ---- upgrading a database made by the previous version ----------------------

OLD_SCHEMA = """
CREATE TABLE users (id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT NOT NULL UNIQUE COLLATE NOCASE,
  full_name TEXT NOT NULL, password_hash TEXT NOT NULL, role TEXT NOT NULL CHECK (role IN ('member','librarian')), created_at TEXT NOT NULL);
CREATE TABLE resources (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, author TEXT NOT NULL,
  rtype TEXT NOT NULL, isbn TEXT, year INTEGER, department TEXT NOT NULL DEFAULT '', keywords TEXT NOT NULL DEFAULT '',
  description TEXT NOT NULL DEFAULT '', copies_total INTEGER NOT NULL, copies_available INTEGER NOT NULL,
  deleted INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE loans (id INTEGER PRIMARY KEY AUTOINCREMENT, resource_id INTEGER NOT NULL, user_id INTEGER NOT NULL,
  borrowed_at TEXT NOT NULL, due_at TEXT NOT NULL, returned_at TEXT, renewals INTEGER NOT NULL DEFAULT 0, status TEXT NOT NULL);
CREATE TABLE outbox (id INTEGER PRIMARY KEY AUTOINCREMENT, resource_id INTEGER NOT NULL, op TEXT NOT NULL,
  created_at TEXT NOT NULL, processed_at TEXT);
CREATE TABLE search_log (id INTEGER PRIMARY KEY AUTOINCREMENT, query TEXT NOT NULL, results INTEGER NOT NULL,
  ms REAL NOT NULL, mode TEXT NOT NULL, created_at TEXT NOT NULL);
"""
OLD_FTS = """CREATE VIRTUAL TABLE resources_fts USING fts5(title, author, keywords, description, department, rtype,
  resource_id UNINDEXED, updated_at UNINDEXED, tokenize='porter unicode61 remove_diacritics 2');"""


@pytest.mark.req("FR-19", "FR-20", "FR-21", "NFR-05")
def test_old_database_is_upgraded_in_place_without_losing_data(tmp_path):
    db_path, idx_path = str(tmp_path / "library.db"), str(tmp_path / "search.db")
    old = sqlite3.connect(db_path)
    old.executescript(OLD_SCHEMA)
    old.execute("INSERT INTO users (username, full_name, password_hash, role, created_at) VALUES ('librarian','L',?, 'librarian','t')",
                (generate_password_hash("secret1"),))
    old.execute("INSERT INTO resources (title, author, rtype, copies_total, copies_available, created_at, updated_at) "
                "VALUES ('Old Book','Old Author','book',2,1,'t','t')")
    old.execute("INSERT INTO loans (resource_id, user_id, borrowed_at, due_at, status) VALUES (1,1,'2026-01-01T00:00:00+00:00','2099-01-01T00:00:00+00:00','active')")
    old.commit(); old.close()
    idx = sqlite3.connect(idx_path)
    idx.execute(OLD_FTS)
    idx.execute("INSERT INTO resources_fts (title, author, keywords, description, department, rtype, resource_id, updated_at) "
                "VALUES ('Old Book','Old Author','','','','book','1','t')")
    idx.commit(); idx.close()

    app = create_app({"TESTING": True, "SCHEDULER_ENABLED": False, "SECRET_KEY": "k", "DB_PATH": db_path, "SEARCH_DB_PATH": idx_path})
    client = login(app, "librarian")
    hit = search(client, "old")
    assert hit["total"] == 1 and hit["items"][0]["genre_id"] is None and hit["items"][0]["cover"] == ""
    assert client.get("/api/loans").get_json()["items"][0]["status"] == "active"           # loan survived
    assert client.get("/api/admin/consistency").get_json()["consistent"] is True            # old-format index was rebuilt
    g = make_genre(client)
    assert client.put("/api/admin/members/1", json={"full_name": "Renamed"}).get_json()["active"] is True
    assert g["id"] == 1
    create_app({"TESTING": True, "SCHEDULER_ENABLED": False, "SECRET_KEY": "k", "DB_PATH": db_path, "SEARCH_DB_PATH": idx_path})  # second start is a no-op


@pytest.mark.req("FR-19", "FR-20")
def test_seed_adds_genres_and_covers_and_is_repeatable(tmp_path, monkeypatch):
    monkeypatch.setattr("app.config.Config.DB_PATH", str(tmp_path / "library.db"))
    monkeypatch.setattr("app.config.Config.SEARCH_DB_PATH", str(tmp_path / "search.db"))
    import seed
    from demo_data import GENRES, RESOURCES
    seed.seed()
    seed.seed()                                                              # running twice must not duplicate anything
    conn = sqlite3.connect(str(tmp_path / "library.db"))
    assert conn.execute("SELECT COUNT(*) FROM genres").fetchone()[0] == len(GENRES)
    assert conn.execute("SELECT COUNT(*) FROM resources").fetchone()[0] == len(RESOURCES)
    assert conn.execute("SELECT COUNT(*) FROM resources WHERE genre_id IS NULL OR cover = ''").fetchone()[0] == 0
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    for (url,) in conn.execute("SELECT cover FROM resources"):
        assert os.path.exists(os.path.join(root, "app", url.lstrip("/"))), url   # every demo cover file exists
