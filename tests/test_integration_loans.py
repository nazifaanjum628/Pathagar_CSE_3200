"""INTEGRATION TESTS - borrow / return / renew / overdue rules against the real database."""
from datetime import timedelta

import pytest

from app import scheduler
from app import services as svc
from helpers import add_user, db_conn, login, new_resource


def invariant_ok(app):
    """copies_available must always equal copies_total - open loans, and never be negative."""
    conn = db_conn(app)
    try:
        for r in conn.execute("SELECT id, copies_total, copies_available FROM resources WHERE deleted = 0"):
            open_loans = conn.execute(
                "SELECT COUNT(*) FROM loans WHERE resource_id = ? AND status != 'returned'", (r["id"],)
            ).fetchone()[0]
            if r["copies_available"] != r["copies_total"] - open_loans or r["copies_available"] < 0:
                return False
        return True
    finally:
        conn.close()


def available(client, rid):
    return client.get("/api/resources/%d" % rid).get_json()["copies_available"]


@pytest.mark.req("FR-10", "FR-09")
def test_borrow_decrements_availability_and_sets_due_date(lib, alice, app):
    r = new_resource(lib, copies=3)
    res = alice.post("/api/resources/%d/borrow" % r["id"])
    assert res.status_code == 201
    loan = res.get_json()
    assert loan["status"] == "active" and loan["username"] == "alice"
    delta = svc.parse_iso(loan["due_at"]) - svc.parse_iso(loan["borrowed_at"])
    assert delta == timedelta(days=14)
    assert available(alice, r["id"]) == 2
    assert invariant_ok(app)


@pytest.mark.req("FR-10")
def test_cannot_borrow_when_no_copies_left_last_copy_goes_to_first_only(lib, alice, bob, app):
    r = new_resource(lib, copies=1)
    assert alice.post("/api/resources/%d/borrow" % r["id"]).status_code == 201
    second = bob.post("/api/resources/%d/borrow" % r["id"])
    assert second.status_code == 409 and "available" in second.get_json()["error"]
    assert available(bob, r["id"]) == 0
    assert invariant_ok(app)


@pytest.mark.req("FR-10")
def test_cannot_borrow_same_resource_twice(lib, alice):
    r = new_resource(lib, copies=2)
    assert alice.post("/api/resources/%d/borrow" % r["id"]).status_code == 201
    again = alice.post("/api/resources/%d/borrow" % r["id"])
    assert again.status_code == 409 and "already" in again.get_json()["error"]


@pytest.mark.req("FR-10")
@pytest.mark.parametrize("count,expected_status", [(1, 201), (2, 201), (3, 201)])
def test_loan_limit_boundary_up_to_three_allowed(lib, alice, count, expected_status):
    ids = [new_resource(lib, title="Book %d" % i)["id"] for i in range(count)]
    statuses = [alice.post("/api/resources/%d/borrow" % i).status_code for i in ids]
    assert statuses[-1] == expected_status


@pytest.mark.req("FR-10")
def test_loan_limit_boundary_fourth_rejected(lib, alice, app):
    ids = [new_resource(lib, title="Book %d" % i)["id"] for i in range(4)]
    codes = [alice.post("/api/resources/%d/borrow" % i).status_code for i in ids]
    assert codes == [201, 201, 201, 409]
    assert "limit" in alice.post("/api/resources/%d/borrow" % ids[3]).get_json()["error"].lower()
    assert invariant_ok(app)


@pytest.mark.req("FR-10")
def test_borrow_unknown_or_removed_resource_is_404(lib, alice):
    assert alice.post("/api/resources/9999/borrow").status_code == 404
    r = new_resource(lib)
    lib.delete("/api/resources/%d" % r["id"])
    assert alice.post("/api/resources/%d/borrow" % r["id"]).status_code == 404


@pytest.mark.req("FR-11")
def test_return_restores_availability_and_blocks_double_return(lib, alice, app):
    r = new_resource(lib, copies=1)
    loan_id = alice.post("/api/resources/%d/borrow" % r["id"]).get_json()["id"]
    res = alice.post("/api/loans/%d/return" % loan_id)
    assert res.status_code == 200 and res.get_json()["status"] == "returned"
    assert available(alice, r["id"]) == 1
    assert alice.post("/api/loans/%d/return" % loan_id).status_code == 409
    assert available(alice, r["id"]) == 1          # not incremented twice
    assert invariant_ok(app)


@pytest.mark.req("FR-11", "FR-02")
def test_only_owner_or_librarian_can_return(lib, alice, bob):
    r = new_resource(lib)
    loan_id = alice.post("/api/resources/%d/borrow" % r["id"]).get_json()["id"]
    assert bob.post("/api/loans/%d/return" % loan_id).status_code == 403
    assert lib.post("/api/loans/%d/return" % loan_id).status_code == 200


@pytest.mark.req("FR-12")
def test_renew_once_extends_due_date_second_renewal_rejected(lib, alice):
    r = new_resource(lib)
    loan = alice.post("/api/resources/%d/borrow" % r["id"]).get_json()
    renewed = alice.post("/api/loans/%d/renew" % loan["id"])
    assert renewed.status_code == 200
    gained = svc.parse_iso(renewed.get_json()["due_at"]) - svc.parse_iso(loan["due_at"])
    assert gained == timedelta(days=14)
    second = alice.post("/api/loans/%d/renew" % loan["id"])
    assert second.status_code == 409 and "limit" in second.get_json()["error"].lower()


@pytest.mark.req("FR-12")
def test_cannot_renew_someone_elses_or_returned_loan(lib, alice, bob):
    r = new_resource(lib)
    loan_id = alice.post("/api/resources/%d/borrow" % r["id"]).get_json()["id"]
    assert bob.post("/api/loans/%d/renew" % loan_id).status_code == 403
    alice.post("/api/loans/%d/return" % loan_id)
    assert alice.post("/api/loans/%d/renew" % loan_id).status_code == 409


@pytest.mark.req("FR-15", "FR-10", "FR-12")
def test_overdue_detection_blocks_new_borrowing_and_renewal_until_returned(lib, alice, app):
    old = new_resource(lib, title="Old Loan")
    fresh = new_resource(lib, title="Fresh Book")
    conn = db_conn(app)
    uid = conn.execute("SELECT id FROM users WHERE username='alice'").fetchone()["id"]
    loan_id = svc.borrow(conn, uid, old["id"], 14, 3, now=svc.utcnow() - timedelta(days=20))
    conn.close()

    result = scheduler.tick(app.config["DB_PATH"], app.config["SEARCH_DB_PATH"])
    assert result["overdue_marked"] == 1
    mine = alice.get("/api/loans/mine").get_json()["items"]
    assert mine[0]["status"] == "overdue"

    blocked = alice.post("/api/resources/%d/borrow" % fresh["id"])
    assert blocked.status_code == 409 and "overdue" in blocked.get_json()["error"]
    assert alice.post("/api/loans/%d/renew" % loan_id).status_code == 409

    assert alice.post("/api/loans/%d/return" % loan_id).status_code == 200
    assert alice.post("/api/resources/%d/borrow" % fresh["id"]).status_code == 201


@pytest.mark.req("FR-15")
def test_loan_due_exactly_now_is_not_yet_overdue_but_one_second_later_is(app):
    conn = db_conn(app)
    uid = conn.execute("SELECT id FROM users WHERE username='alice'").fetchone()["id"]
    from helpers import login
    lib = login(app, "librarian")
    r = new_resource(lib)
    now = svc.utcnow().replace(microsecond=0)
    svc.borrow(conn, uid, r["id"], 14, 3, now=now)
    due = now + timedelta(days=14)
    assert svc.mark_overdue(conn, due) == 0                         # boundary: due == now
    assert svc.mark_overdue(conn, due + timedelta(seconds=1)) == 1  # one second late
    conn.close()


@pytest.mark.req("FR-13")
def test_my_loans_lists_only_own_loans(lib, alice, bob):
    a, b = new_resource(lib, title="For Alice"), new_resource(lib, title="For Bob")
    alice.post("/api/resources/%d/borrow" % a["id"])
    bob.post("/api/resources/%d/borrow" % b["id"])
    titles = [l["title"] for l in alice.get("/api/loans/mine").get_json()["items"]]
    assert titles == ["For Alice"]


@pytest.mark.req("FR-14", "FR-10", "FR-02")
def test_librarian_can_issue_to_member_but_member_cannot_issue_to_others(lib, alice):
    r = new_resource(lib, copies=2)
    res = lib.post("/api/resources/%d/borrow" % r["id"], json={"username": "bob"})
    assert res.status_code == 201 and res.get_json()["username"] == "bob"
    assert alice.post("/api/resources/%d/borrow" % r["id"], json={"username": "bob"}).status_code == 403
    assert lib.post("/api/resources/%d/borrow" % r["id"], json={"username": "nobody"}).status_code == 404


@pytest.mark.req("FR-14")
def test_librarian_loan_list_and_status_filter(lib, alice, bob):
    r1, r2 = new_resource(lib, title="L1"), new_resource(lib, title="L2")
    l1 = alice.post("/api/resources/%d/borrow" % r1["id"]).get_json()["id"]
    bob.post("/api/resources/%d/borrow" % r2["id"])
    alice.post("/api/loans/%d/return" % l1)
    assert len(lib.get("/api/loans").get_json()["items"]) == 2
    assert [l["title"] for l in lib.get("/api/loans?status=returned").get_json()["items"]] == ["L1"]
    assert [l["title"] for l in lib.get("/api/loans?status=active").get_json()["items"]] == ["L2"]


@pytest.mark.req("NFR-06")
def test_availability_invariant_holds_over_a_mixed_sequence(lib, alice, bob, app):
    a = new_resource(lib, title="A", copies=2)
    b = new_resource(lib, title="B", copies=1)
    l1 = alice.post("/api/resources/%d/borrow" % a["id"]).get_json()["id"]
    bob.post("/api/resources/%d/borrow" % a["id"])
    alice.post("/api/resources/%d/borrow" % b["id"])
    bob.post("/api/resources/%d/borrow" % b["id"])          # rejected
    alice.post("/api/loans/%d/return" % l1)
    alice.post("/api/loans/%d/return" % l1)                  # rejected
    assert invariant_ok(app)


@pytest.mark.req("NFR-06", "FR-04")
def test_cannot_reduce_copies_below_number_on_loan(lib, alice, bob):
    r = new_resource(lib, copies=3)
    alice.post("/api/resources/%d/borrow" % r["id"])
    bob.post("/api/resources/%d/borrow" % r["id"])
    body = {"title": r["title"], "author": r["author"]}
    assert lib.put("/api/resources/%d" % r["id"], json={**body, "copies": 1}).status_code == 409
    ok = lib.put("/api/resources/%d" % r["id"], json={**body, "copies": 2})
    assert ok.status_code == 200 and ok.get_json()["copies_available"] == 0
    grown = lib.put("/api/resources/%d" % r["id"], json={**body, "copies": 5})
    assert grown.get_json()["copies_available"] == 3
