"""SYSTEM (end-to-end) TESTS - whole-application behaviour through the HTTP API."""
import io
import sqlite3

import pytest

from app import search_index
from helpers import db_conn, login, new_resource, search


@pytest.mark.req("FR-01", "FR-02", "FR-07", "FR-10", "FR-11", "FR-13")
def test_student_journey_register_search_borrow_return(app, lib):
    new_resource(lib, title="Introduction to Algorithms", author="Cormen", keywords="sorting graphs", copies=2)

    student = app.test_client()
    reg = student.post("/api/auth/register", json={"username": "newbie", "full_name": "New Student", "password": "pass1234"})
    assert reg.status_code == 201 and reg.get_json()["role"] == "member"
    assert student.get("/api/auth/me").get_json()["user"]["username"] == "newbie"

    hit = search(student, "algor")
    assert hit["total"] == 1 and hit["items"][0]["available"]

    loan = student.post("/api/resources/%d/borrow" % hit["items"][0]["id"])
    assert loan.status_code == 201
    mine = student.get("/api/loans/mine").get_json()["items"]
    assert [l["status"] for l in mine] == ["active"]

    assert student.post("/api/loans/%d/return" % loan.get_json()["id"]).status_code == 200
    assert student.get("/api/loans/mine").get_json()["items"][0]["status"] == "returned"


@pytest.mark.req("FR-01")
def test_registration_duplicate_and_invalid(app):
    c = app.test_client()
    body = {"username": "dupe", "full_name": "D", "password": "secret1"}
    assert c.post("/api/auth/register", json=body).status_code == 201
    assert app.test_client().post("/api/auth/register", json={**body, "username": "DUPE"}).status_code == 409  # case-insensitive
    bad = app.test_client().post("/api/auth/register", json={"username": "x", "full_name": "", "password": "1"})
    assert bad.status_code == 422 and {"username", "full_name", "password"} <= set(bad.get_json()["details"])


@pytest.mark.req("FR-02")
def test_role_based_access_control(app, lib, alice):
    anon = app.test_client()
    assert anon.get("/api/loans/mine").status_code == 401
    assert anon.post("/api/resources/1/borrow").status_code == 401
    assert anon.post("/api/resources", json={"title": "x", "author": "y"}).status_code == 401
    for method, url in [("post", "/api/resources"), ("get", "/api/loans"), ("get", "/api/analytics"),
                        ("get", "/api/admin/consistency"), ("post", "/api/admin/reindex"), ("post", "/api/admin/sync")]:
        assert getattr(alice, method)(url, json={}).status_code == 403, url
    r = new_resource(lib)
    assert alice.put("/api/resources/%d" % r["id"], json={"title": "x", "author": "y"}).status_code == 403
    assert alice.delete("/api/resources/%d" % r["id"]).status_code == 403
    assert anon.get("/api/resources").status_code == 200   # browsing the catalog is public


@pytest.mark.req("FR-02")
def test_login_logout_and_wrong_credentials(app):
    c = app.test_client()
    assert c.post("/api/auth/login", json={"username": "alice", "password": "wrong"}).status_code == 401
    assert c.post("/api/auth/login", json={"username": "ghost", "password": "secret1"}).status_code == 401
    assert c.post("/api/auth/login", json={"username": "alice", "password": "secret1"}).status_code == 200
    assert c.get("/api/auth/me").get_json()["user"]["username"] == "alice"
    c.post("/api/auth/logout")
    assert c.get("/api/auth/me").get_json()["user"] is None


@pytest.mark.req("NFR-03")
def test_login_is_throttled_after_repeated_failures(app):
    c = app.test_client()
    codes = [c.post("/api/auth/login", json={"username": "alice", "password": "bad"}).status_code for _ in range(6)]
    assert codes == [401, 401, 401, 401, 401, 429]


@pytest.mark.req("NFR-03")
def test_passwords_are_hashed_and_session_cookie_is_httponly(app):
    conn = db_conn(app)
    stored = conn.execute("SELECT password_hash FROM users WHERE username='alice'").fetchone()[0]
    conn.close()
    assert "secret1" not in stored and stored.startswith(("scrypt:", "pbkdf2:"))
    res = app.test_client().post("/api/auth/login", json={"username": "alice", "password": "secret1"})
    cookie = res.headers.get("Set-Cookie", "")
    assert "HttpOnly" in cookie and "SameSite=Lax" in cookie


@pytest.mark.req("NFR-03", "FR-07")
@pytest.mark.parametrize("q", ["' OR 1=1 --", "'; DROP TABLE resources; --", '"', "%", "*", "title:x NEAR y"])
def test_injection_style_queries_are_harmless(lib, app, q):
    new_resource(lib, title="Safe Book")
    assert lib.get("/api/resources", query_string={"q": q}).status_code == 200
    conn = db_conn(app)
    assert conn.execute("SELECT COUNT(*) FROM resources").fetchone()[0] == 1     # table still there
    conn.close()


@pytest.mark.req("FR-08", "FR-07")
def test_filters_by_type_and_availability(lib, alice):
    new_resource(lib, title="Neural Networks Thesis", type="thesis")
    book = new_resource(lib, title="Neural Networks Book", type="book")
    alice.post("/api/resources/%d/borrow" % book["id"])
    assert search(lib, "neural")["total"] == 2
    assert [i["type"] for i in search(lib, "neural", type="thesis")["items"]] == ["thesis"]
    assert [i["title"] for i in search(lib, "neural", available="1")["items"]] == ["Neural Networks Thesis"]
    assert search(lib, "", type="book")["total"] == 1       # browse without text query


@pytest.mark.req("FR-07")
def test_pagination_and_page_bounds(lib):
    for i in range(12):
        new_resource(lib, title="Pagination Item %02d" % i)
    p1 = lib.get("/api/resources", query_string={"q": "pagination", "per_page": 5, "page": 1}).get_json()
    p3 = lib.get("/api/resources", query_string={"q": "pagination", "per_page": 5, "page": 3}).get_json()
    assert (p1["total"], p1["pages"], len(p1["items"]), len(p3["items"])) == (12, 3, 5, 2)
    far = lib.get("/api/resources", query_string={"q": "pagination", "per_page": 5, "page": 99}).get_json()
    assert far["items"] == [] and far["total"] == 12
    junk = lib.get("/api/resources", query_string={"page": "abc", "per_page": "-3"})
    assert junk.status_code == 200


@pytest.mark.req("FR-09")
def test_resource_details_show_live_availability(lib, alice):
    r = new_resource(lib, copies=2)
    alice.post("/api/resources/%d/borrow" % r["id"])
    got = lib.get("/api/resources/%d" % r["id"]).get_json()
    assert (got["copies_total"], got["copies_available"], got["available"]) == (2, 1, True)
    assert lib.get("/api/resources/424242").status_code == 404


@pytest.mark.req("FR-03")
def test_create_validation_errors_return_422_with_details(lib):
    res = lib.post("/api/resources", json={"title": "", "author": "A", "year": 3000, "copies": 0})
    assert res.status_code == 422 and {"title", "year", "copies"} <= set(res.get_json()["details"])


@pytest.mark.req("FR-05")
def test_cannot_remove_resource_on_loan_until_returned(lib, alice):
    r = new_resource(lib)
    loan_id = alice.post("/api/resources/%d/borrow" % r["id"]).get_json()["id"]
    assert lib.delete("/api/resources/%d" % r["id"]).status_code == 409
    alice.post("/api/loans/%d/return" % loan_id)
    assert lib.delete("/api/resources/%d" % r["id"]).status_code == 200


@pytest.mark.req("FR-06", "FR-17")
def test_csv_import_adds_skips_duplicates_and_reports_bad_rows(lib):
    new_resource(lib, title="Existing Book", author="Someone")
    csv_text = (
        "title,author,type,isbn,year,department,keywords,description,copies\n"
        "Imported Compilers,Aho,book,9780321486813,2006,CSE,parsing,,2\n"
        "Existing Book,Someone,book,,,,,,1\n"                 # duplicate
        ",NoTitle,book,,,,,,1\n"                               # invalid: title missing
        "Bad Year,Writer,book,,3000,,,,1\n"                    # invalid: year
        "Imported Networks,Tanenbaum,book,,2011,CSE,tcp,,1\n"
    )
    res = lib.post("/api/resources/import", data={"file": (io.BytesIO(csv_text.encode()), "cat.csv")},
                   content_type="multipart/form-data")
    body = res.get_json()
    assert res.status_code == 200
    assert (body["imported"], body["skipped_duplicates"], len(body["errors"])) == (2, 1, 2)
    assert sorted(e["row"] for e in body["errors"]) == [4, 5]
    assert search(lib, "compilers")["total"] == 1 and search(lib, "networks")["total"] == 1   # indexed
    assert lib.post("/api/resources/import", json={"csv": "nothing,here\n1,2\n"}).status_code == 422
    assert lib.post("/api/resources/import", json={"csv": ""}).status_code == 400


@pytest.mark.req("FR-16")
def test_analytics_reports_searches_zero_results_and_borrowing(lib, alice):
    r = new_resource(lib, title="Popular Title")
    for _ in range(3):
        search(alice, "popular")
    search(alice, "unobtainium")
    alice.post("/api/resources/%d/borrow" % r["id"])
    a = lib.get("/api/analytics").get_json()
    assert a["top_searches"][0] == {"query": "popular", "count": 3}
    assert a["zero_result_searches"] == [{"query": "unobtainium", "count": 1}]
    assert a["most_borrowed"][0]["title"] == "Popular Title"
    t = a["totals"]
    assert (t["resources"], t["active_loans"], t["searches"]) == (1, 1, 4)


@pytest.mark.req("NFR-02", "FR-07")
def test_search_degrades_gracefully_when_index_fails(lib, monkeypatch):
    new_resource(lib, title="Fallback Friendly Title", description="findable text")
    def broken(*_a, **_k):
        raise sqlite3.OperationalError("database is locked")
    monkeypatch.setattr(search_index, "search", broken)
    data = search(lib, "fallback title")
    assert data["mode"] == "degraded" and data["total"] == 1
    assert lib.get("/api/health").get_json()["database"] == "ok"


@pytest.mark.req("NFR-02")
def test_health_endpoint_and_error_format(app, lib):
    h = app.test_client().get("/api/health")
    assert h.status_code == 200 and h.get_json()["search_index"] == "ok"
    missing = app.test_client().get("/api/nope")
    assert missing.status_code == 404 and missing.get_json() == {"error": "Not found."}
    bad = lib.post("/api/resources", data="not json", content_type="application/json")
    assert bad.status_code == 422          # treated as empty body -> validation error, not a crash


@pytest.mark.req("NFR-04")
def test_frontend_is_served_with_viewport_and_accessibility_basics(app):
    page = app.test_client().get("/").get_data(as_text=True)
    assert 'name="viewport"' in page and 'lang="en"' in page and 'aria-live="polite"' in page
    assert app.test_client().get("/static/app.js").status_code == 200
    assert app.test_client().get("/static/style.css").status_code == 200
