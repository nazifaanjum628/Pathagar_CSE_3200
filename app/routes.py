"""REST API (JSON). All endpoints live under /api."""
import logging
import os
import re
import secrets
import sqlite3
import time
from functools import wraps

from flask import Blueprint, current_app, g, jsonify, request, session
from werkzeug.security import check_password_hash, generate_password_hash

from . import search_index, sync
from .db import get_db, get_search_db, tx
from .errors import AppError
from . import services as svc

bp = Blueprint("api", __name__, url_prefix="/api")
log = logging.getLogger("library.api")

_failed_logins = {}  # username(lower) -> [timestamps]


def reset_login_throttle():
    _failed_logins.clear()


# ---- helpers ---------------------------------------------------------------

def json_body():
    data = request.get_json(silent=True)
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise AppError("Request body must be a JSON object.", 400)
    return data


def current_user():
    uid = session.get("uid")
    if not uid:
        return None
    return get_db().execute(
        "SELECT id, username, full_name, role FROM users WHERE id = ? AND active = 1", (uid,)
    ).fetchone()


def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        user = current_user()
        if user is None:
            raise AppError("Please log in.", 401)
        g.user = user
        return fn(*args, **kwargs)
    return wrapper


def librarian_required(fn):
    @wraps(fn)
    @login_required
    def wrapper(*args, **kwargs):
        if g.user["role"] != "librarian":
            raise AppError("Librarian access required.", 403)
        return fn(*args, **kwargs)
    return wrapper


def user_dict(u):
    return {"id": u["id"], "username": u["username"], "full_name": u["full_name"], "role": u["role"]}


RES_SQL = (
    "SELECT r.*, g.name AS genre, g.name_bn AS genre_bn, g.hue AS genre_hue "
    "FROM resources r LEFT JOIN genres g ON g.id = r.genre_id "
)


def resource_dict(r):
    return {
        "genre_id": r["genre_id"], "genre": r["genre"] or "", "genre_bn": r["genre_bn"] or "",
        "genre_hue": r["genre_hue"], "cover": r["cover"] or "",
        "id": r["id"], "title": r["title"], "author": r["author"], "type": r["rtype"],
        "isbn": r["isbn"] or "", "year": r["year"], "department": r["department"],
        "keywords": r["keywords"], "description": r["description"],
        "copies_total": r["copies_total"], "copies_available": r["copies_available"],
        "available": r["copies_available"] > 0,
    }


def loan_dict(r):
    return {
        "id": r["id"], "resource_id": r["resource_id"], "title": r["title"],
        "user_id": r["user_id"], "username": r["username"], "full_name": r["full_name"],
        "borrowed_at": r["borrowed_at"], "due_at": r["due_at"], "returned_at": r["returned_at"],
        "renewals": r["renewals"], "status": r["status"], "cover": r["cover"] or "",
    }


LOAN_SELECT = (
    "SELECT l.*, r.title AS title, r.cover AS cover, u.username AS username, u.full_name AS full_name "
    "FROM loans l JOIN resources r ON r.id = l.resource_id JOIN users u ON u.id = l.user_id "
)


def sync_now():
    """Best-effort immediate sync. If the search DB is unavailable the outbox keeps the change."""
    try:
        sync.process_outbox(get_db(), get_search_db())
    except sqlite3.Error as exc:
        log.warning("Search index unavailable, change left in outbox: %s", exc)


def get_int_arg(name, default, low, high):
    try:
        value = int(request.args.get(name, default))
    except (TypeError, ValueError):
        return default
    return max(low, min(high, value))


# ---- errors ----------------------------------------------------------------

@bp.app_errorhandler(AppError)
def handle_app_error(err):
    body = {"error": err.message}
    if err.details:
        body["details"] = err.details
    return jsonify(body), err.status


@bp.app_errorhandler(404)
def handle_404(_err):
    return jsonify({"error": "Not found."}), 404


@bp.app_errorhandler(405)
def handle_405(_err):
    return jsonify({"error": "Method not allowed."}), 405


@bp.app_errorhandler(413)
def handle_413(_err):
    return jsonify({"error": "Upload too large (max 2 MB)."}), 413


@bp.app_errorhandler(Exception)
def handle_unexpected(err):
    from werkzeug.exceptions import HTTPException
    if isinstance(err, HTTPException):
        return jsonify({"error": err.description}), err.code
    log.exception("Unhandled error")
    return jsonify({"error": "Internal server error."}), 500


# ---- auth ------------------------------------------------------------------

@bp.post("/auth/register")
def register():
    data = svc.validate_registration(json_body())
    conn = get_db()
    try:
        with tx(conn):
            cur = conn.execute(
                "INSERT INTO users (username, full_name, password_hash, role, created_at) "
                "VALUES (?, ?, ?, 'member', ?)",
                (data["username"], data["full_name"], generate_password_hash(data["password"]),
                 svc.iso(svc.utcnow())),
            )
    except sqlite3.IntegrityError:
        raise AppError("That username is already taken.", 409)
    session.clear()
    session["uid"] = cur.lastrowid
    return jsonify(user_dict(current_user())), 201


@bp.post("/auth/login")
def login():
    data = json_body()
    username = str(data.get("username") or "").strip()
    password = str(data.get("password") or "")
    key = username.lower()
    now = time.time()
    window = current_app.config["LOGIN_WINDOW_SECONDS"]
    attempts = [t for t in _failed_logins.get(key, []) if now - t < window]
    _failed_logins[key] = attempts
    if len(attempts) >= current_app.config["LOGIN_MAX_FAILURES"]:
        raise AppError("Too many failed attempts. Try again in a few minutes.", 429)

    row = get_db().execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
    if row is None or not check_password_hash(row["password_hash"], password):
        _failed_logins[key].append(now)
        raise AppError("Invalid username or password.", 401)
    if not row["active"]:
        raise AppError("This account has been disabled. Please contact the librarian.", 403)
    _failed_logins.pop(key, None)
    session.clear()
    session["uid"] = row["id"]
    return jsonify(user_dict(row))


@bp.post("/auth/logout")
def logout():
    session.clear()
    return jsonify({"ok": True})


@bp.get("/auth/me")
def me():
    user = current_user()
    return jsonify({"user": user_dict(user) if user else None})


def check_genre(conn, genre_id):
    if genre_id is not None and conn.execute("SELECT 1 FROM genres WHERE id = ?", (genre_id,)).fetchone() is None:
        raise AppError("Validation failed.", 422, {"genre_id": "That genre does not exist."})


# ---- resources: search & read ---------------------------------------------

def _like_search(conn, query, limit=1000):
    """Fallback used when the search database is unavailable (degraded mode)."""
    tokens = re.findall(r"\w+", query or "", flags=re.UNICODE)[:10]
    if not tokens:
        return []
    clause = " AND ".join(
        "(title LIKE ? OR author LIKE ? OR keywords LIKE ? OR description LIKE ?)" for _ in tokens
    )
    params = [("%" + t + "%") for t in tokens for _ in range(4)]
    rows = conn.execute(
        "SELECT id FROM resources WHERE deleted = 0 AND " + clause + " ORDER BY title LIMIT ?",
        params + [limit],
    ).fetchall()
    return [r["id"] for r in rows]


@bp.get("/resources")
def list_resources():
    conn = get_db()
    q = (request.args.get("q") or "").strip()[:200]
    rtype = (request.args.get("type") or "").strip().lower()
    only_available = request.args.get("available") in ("1", "true")
    genre = get_int_arg("genre", 0, 0, 10**9)
    page = get_int_arg("page", 1, 1, 100000)
    per_page = get_int_arg("per_page", 10, 1, 50)

    started = time.perf_counter()
    mode = "database"
    ids = None
    if q:
        try:
            ids = search_index.search(get_search_db(), q)
            mode = "index"
        except sqlite3.Error as exc:
            log.warning("Search index failed, using fallback: %s", exc)
            ids = _like_search(conn, q)
            mode = "degraded"

    conditions, params = ["r.deleted = 0"], []
    if rtype:
        conditions.append("r.rtype = ?")
        params.append(rtype)
    if only_available:
        conditions.append("r.copies_available > 0")
    if genre:
        conditions.append("r.genre_id = ?")
        params.append(genre)

    if ids is not None:
        if not ids:
            rows = []
        else:
            marks = ",".join("?" * len(ids))
            found = conn.execute(
                RES_SQL + "WHERE r.id IN (%s) AND %s" % (marks, " AND ".join(conditions)),
                ids + params,
            ).fetchall()
            by_id = {r["id"]: r for r in found}
            rows = [by_id[i] for i in ids if i in by_id]  # keep relevance order
        total = len(rows)
        rows = rows[(page - 1) * per_page: page * per_page]
    else:
        where = " AND ".join(conditions)
        total = conn.execute("SELECT COUNT(*) FROM resources r WHERE " + where, params).fetchone()[0]
        rows = conn.execute(
            RES_SQL + "WHERE " + where + " ORDER BY r.title COLLATE NOCASE LIMIT ? OFFSET ?",
            params + [per_page, (page - 1) * per_page],
        ).fetchall()

    elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
    if q:
        with tx(conn):
            conn.execute(
                "INSERT INTO search_log (query, results, ms, mode, created_at) VALUES (?, ?, ?, ?, ?)",
                (q, total, elapsed_ms, mode, svc.iso(svc.utcnow())),
            )
    return jsonify({
        "items": [resource_dict(r) for r in rows], "total": total, "page": page,
        "per_page": per_page, "pages": max(1, -(-total // per_page)),
        "mode": mode, "elapsed_ms": elapsed_ms,
    })


@bp.get("/resources/<int:rid>")
def get_resource(rid):
    row = get_db().execute(RES_SQL + "WHERE r.id = ? AND r.deleted = 0", (rid,)).fetchone()
    if row is None:
        raise AppError("Resource not found.", 404)
    return jsonify(resource_dict(row))


# ---- resources: librarian management --------------------------------------

@bp.post("/resources")
@librarian_required
def create_resource():
    clean = svc.validate_resource(json_body())
    conn = get_db()
    now = svc.iso(svc.utcnow())
    with tx(conn):
        check_genre(conn, clean["genre_id"])
        cur = conn.execute(
            "INSERT INTO resources (title, author, rtype, isbn, year, department, keywords, description, "
            "copies_total, copies_available, genre_id, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (clean["title"], clean["author"], clean["rtype"], clean["isbn"], clean["year"],
             clean["department"], clean["keywords"], clean["description"],
             clean["copies"], clean["copies"], clean["genre_id"], now, now),
        )
        sync.enqueue(conn, cur.lastrowid, "upsert")
    sync_now()
    row = conn.execute(RES_SQL + "WHERE r.id = ?", (cur.lastrowid,)).fetchone()
    return jsonify(resource_dict(row)), 201


@bp.put("/resources/<int:rid>")
@librarian_required
def update_resource(rid):
    clean = svc.validate_resource(json_body())
    conn = get_db()
    with tx(conn):
        check_genre(conn, clean["genre_id"])
        row = conn.execute("SELECT * FROM resources WHERE id = ? AND deleted = 0", (rid,)).fetchone()
        if row is None:
            raise AppError("Resource not found.", 404)
        on_loan = conn.execute(
            "SELECT COUNT(*) FROM loans WHERE resource_id = ? AND status != 'returned'", (rid,)
        ).fetchone()[0]
        available = clean["copies"] - on_loan
        if available < 0:
            raise AppError(
                "Cannot set copies to %d: %d copies are currently on loan." % (clean["copies"], on_loan), 409
            )
        conn.execute(
            "UPDATE resources SET title=?, author=?, rtype=?, isbn=?, year=?, department=?, keywords=?, "
            "description=?, copies_total=?, copies_available=?, genre_id=?, updated_at=? WHERE id=?",
            (clean["title"], clean["author"], clean["rtype"], clean["isbn"], clean["year"],
             clean["department"], clean["keywords"], clean["description"],
             clean["copies"], available, clean["genre_id"], svc.iso(svc.utcnow()), rid),
        )
        sync.enqueue(conn, rid, "upsert")
    sync_now()
    return jsonify(resource_dict(conn.execute(RES_SQL + "WHERE r.id = ?", (rid,)).fetchone()))


@bp.delete("/resources/<int:rid>")
@librarian_required
def delete_resource(rid):
    conn = get_db()
    with tx(conn):
        row = conn.execute("SELECT id FROM resources WHERE id = ? AND deleted = 0", (rid,)).fetchone()
        if row is None:
            raise AppError("Resource not found.", 404)
        on_loan = conn.execute(
            "SELECT COUNT(*) FROM loans WHERE resource_id = ? AND status != 'returned'", (rid,)
        ).fetchone()[0]
        if on_loan:
            raise AppError("Cannot remove: %d copies are currently on loan." % on_loan, 409)
        conn.execute(
            "UPDATE resources SET deleted = 1, updated_at = ? WHERE id = ?",
            (svc.iso(svc.utcnow()), rid),
        )
        sync.enqueue(conn, rid, "delete")
    sync_now()
    return jsonify({"ok": True})


@bp.post("/resources/import")
@librarian_required
def import_resources():
    if "file" in request.files:
        text = request.files["file"].read().decode("utf-8-sig", errors="replace")
    else:
        text = str(json_body().get("csv") or "")
    if not text.strip():
        raise AppError("No CSV content provided.", 400)

    conn = get_db()
    existing = {
        (r["title"].lower(), r["author"].lower())
        for r in conn.execute("SELECT title, author FROM resources WHERE deleted = 0")
    }
    imported, skipped, errors = 0, 0, []
    now = svc.iso(svc.utcnow())
    genres_by_name = {}
    for g_row in conn.execute("SELECT id, name, name_bn FROM genres"):
        genres_by_name[g_row["name"].lower()] = g_row["id"]
        if g_row["name_bn"]:
            genres_by_name[g_row["name_bn"].lower()] = g_row["id"]
    with tx(conn):
        for number, row in svc.parse_csv(text):
            genre_name = (row.pop("genre", "") or "").strip()
            if genre_name:
                if genre_name.lower() not in genres_by_name:
                    errors.append({"row": number, "errors": {"genre": "Unknown genre '%s'. Add it under Genres first." % genre_name}})
                    continue
                row["genre_id"] = genres_by_name[genre_name.lower()]
            try:
                clean = svc.validate_resource(row)
            except AppError as err:
                errors.append({"row": number, "errors": err.details})
                continue
            key = (clean["title"].lower(), clean["author"].lower())
            if key in existing:
                skipped += 1
                continue
            existing.add(key)
            cur = conn.execute(
                "INSERT INTO resources (title, author, rtype, isbn, year, department, keywords, description, "
                "copies_total, copies_available, genre_id, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (clean["title"], clean["author"], clean["rtype"], clean["isbn"], clean["year"],
                 clean["department"], clean["keywords"], clean["description"],
                 clean["copies"], clean["copies"], clean["genre_id"], now, now),
            )
            sync.enqueue(conn, cur.lastrowid, "upsert")
            imported += 1
    sync_now()
    return jsonify({"imported": imported, "skipped_duplicates": skipped, "errors": errors})


# ---- loans -----------------------------------------------------------------

@bp.post("/resources/<int:rid>/borrow")
@login_required
def borrow(rid):
    conn = get_db()
    borrower_id = g.user["id"]
    username = str(json_body().get("username") or "").strip()
    if username and g.user["role"] == "librarian":
        row = conn.execute("SELECT id, active FROM users WHERE username = ?", (username,)).fetchone()
        if row is None:
            raise AppError("No member with that username.", 404)
        if not row["active"]:
            raise AppError("That member's account is disabled.", 409)
        borrower_id = row["id"]
    elif username and username.lower() != g.user["username"].lower():
        raise AppError("Only a librarian can issue items to another member.", 403)

    loan_id = svc.borrow(
        conn, borrower_id, rid,
        current_app.config["LOAN_DAYS"], current_app.config["MAX_ACTIVE_LOANS"],
    )
    row = conn.execute(LOAN_SELECT + "WHERE l.id = ?", (loan_id,)).fetchone()
    return jsonify(loan_dict(row)), 201


@bp.post("/loans/<int:loan_id>/return")
@login_required
def return_loan(loan_id):
    svc.return_loan(get_db(), loan_id, g.user)
    row = get_db().execute(LOAN_SELECT + "WHERE l.id = ?", (loan_id,)).fetchone()
    return jsonify(loan_dict(row))


@bp.post("/loans/<int:loan_id>/renew")
@login_required
def renew_loan(loan_id):
    svc.renew_loan(
        get_db(), loan_id, g.user,
        current_app.config["LOAN_DAYS"], current_app.config["MAX_RENEWALS"],
    )
    row = get_db().execute(LOAN_SELECT + "WHERE l.id = ?", (loan_id,)).fetchone()
    return jsonify(loan_dict(row))


@bp.get("/loans/mine")
@login_required
def my_loans():
    conn = get_db()
    svc.mark_overdue(conn)
    rows = conn.execute(
        LOAN_SELECT + "WHERE l.user_id = ? ORDER BY (l.status = 'returned'), l.due_at", (g.user["id"],)
    ).fetchall()
    return jsonify({"items": [loan_dict(r) for r in rows]})


@bp.get("/loans")
@librarian_required
def all_loans():
    conn = get_db()
    svc.mark_overdue(conn)
    status = (request.args.get("status") or "").strip()
    sql, params = LOAN_SELECT, []
    if status in ("active", "overdue", "returned"):
        sql += "WHERE l.status = ? "
        params.append(status)
    sql += "ORDER BY (l.status = 'returned'), l.due_at LIMIT 500"
    return jsonify({"items": [loan_dict(r) for r in conn.execute(sql, params).fetchall()]})


# ---- covers ----------------------------------------------------------------

def _cover_dir():
    return os.path.join(current_app.config["UPLOAD_DIR"], "covers")


def _drop_uploaded_cover(url):
    """Delete a previously uploaded cover file (bundled demo covers are never touched)."""
    prefix = "/uploads/covers/"
    if url and url.startswith(prefix):
        path = os.path.join(_cover_dir(), os.path.basename(url))
        try:
            os.remove(path)
        except OSError:
            pass


@bp.post("/resources/<int:rid>/cover")
@librarian_required
def upload_cover(rid):
    conn = get_db()
    row = conn.execute("SELECT cover FROM resources WHERE id = ? AND deleted = 0", (rid,)).fetchone()
    if row is None:
        raise AppError("Resource not found.", 404)
    upload = request.files.get("file")
    if upload is None:
        raise AppError("Choose an image file.", 400)
    blob = upload.read(svc.COVER_MAX_BYTES + 1)
    if len(blob) > svc.COVER_MAX_BYTES:
        raise AppError("Cover image must be 1 MB or smaller.", 413)
    ext = svc.sniff_image(blob)
    if ext is None:
        raise AppError("Cover must be a PNG, JPEG or WebP image.", 422)
    os.makedirs(_cover_dir(), exist_ok=True)
    name = "r%d-%s.%s" % (rid, secrets.token_hex(6), ext)
    with open(os.path.join(_cover_dir(), name), "wb") as fh:
        fh.write(blob)
    url = "/uploads/covers/" + name
    with tx(conn):
        conn.execute("UPDATE resources SET cover = ? WHERE id = ?", (url, rid))
    _drop_uploaded_cover(row["cover"])
    return jsonify(resource_dict(conn.execute(RES_SQL + "WHERE r.id = ?", (rid,)).fetchone()))


@bp.delete("/resources/<int:rid>/cover")
@librarian_required
def remove_cover(rid):
    conn = get_db()
    row = conn.execute("SELECT cover FROM resources WHERE id = ? AND deleted = 0", (rid,)).fetchone()
    if row is None:
        raise AppError("Resource not found.", 404)
    with tx(conn):
        conn.execute("UPDATE resources SET cover = '' WHERE id = ?", (rid,))
    _drop_uploaded_cover(row["cover"])
    return jsonify({"ok": True})


# ---- genres ----------------------------------------------------------------

GENRE_HUES = [158, 205, 24, 342, 262, 38, 182, 8, 95, 300]


def genre_dict(r):
    return {"id": r["id"], "name": r["name"], "name_bn": r["name_bn"], "hue": r["hue"],
            "sort_order": r["sort_order"], "count": r["count"]}


GENRE_SQL = (
    "SELECT g.*, (SELECT COUNT(*) FROM resources r WHERE r.genre_id = g.id AND r.deleted = 0) AS count "
    "FROM genres g "
)


def _touch_genre_resources(conn, genre_id):
    """Genre text is part of the search index: re-queue every book in the genre."""
    now = svc.iso(svc.utcnow())
    ids = [r["id"] for r in conn.execute("SELECT id FROM resources WHERE genre_id = ? AND deleted = 0", (genre_id,))]
    for rid in ids:
        conn.execute("UPDATE resources SET updated_at = ? WHERE id = ?", (now, rid))
        sync.enqueue(conn, rid, "upsert")
    return len(ids)


@bp.get("/genres")
def list_genres():
    rows = get_db().execute(GENRE_SQL + "ORDER BY g.sort_order, g.name COLLATE NOCASE").fetchall()
    return jsonify({"items": [genre_dict(r) for r in rows]})


@bp.post("/genres")
@librarian_required
def create_genre():
    clean = svc.validate_genre(json_body())
    conn = get_db()
    try:
        with tx(conn):
            n = conn.execute("SELECT COUNT(*), COALESCE(MAX(sort_order), 0) FROM genres").fetchone()
            hue = clean["hue"] if clean["hue"] is not None else GENRE_HUES[n[0] % len(GENRE_HUES)]
            cur = conn.execute(
                "INSERT INTO genres (name, name_bn, hue, sort_order, created_at) VALUES (?,?,?,?,?)",
                (clean["name"], clean["name_bn"], hue, n[1] + 1, svc.iso(svc.utcnow())),
            )
    except sqlite3.IntegrityError:
        raise AppError("A genre with that name already exists.", 409)
    return jsonify(genre_dict(conn.execute(GENRE_SQL + "WHERE g.id = ?", (cur.lastrowid,)).fetchone())), 201


@bp.put("/genres/<int:gid>")
@librarian_required
def update_genre(gid):
    clean = svc.validate_genre(json_body())
    conn = get_db()
    try:
        with tx(conn):
            row = conn.execute("SELECT * FROM genres WHERE id = ?", (gid,)).fetchone()
            if row is None:
                raise AppError("Genre not found.", 404)
            hue = clean["hue"] if clean["hue"] is not None else row["hue"]
            conn.execute("UPDATE genres SET name = ?, name_bn = ?, hue = ? WHERE id = ?",
                         (clean["name"], clean["name_bn"], hue, gid))
            _touch_genre_resources(conn, gid)
    except sqlite3.IntegrityError:
        raise AppError("A genre with that name already exists.", 409)
    sync_now()
    return jsonify(genre_dict(conn.execute(GENRE_SQL + "WHERE g.id = ?", (gid,)).fetchone()))


@bp.post("/genres/<int:gid>/move")
@librarian_required
def move_genre(gid):
    direction = str(json_body().get("direction") or "")
    if direction not in ("up", "down"):
        raise AppError("direction must be 'up' or 'down'.", 422)
    conn = get_db()
    with tx(conn):
        rows = conn.execute("SELECT id FROM genres ORDER BY sort_order, name COLLATE NOCASE").fetchall()
        order = [r["id"] for r in rows]
        if gid not in order:
            raise AppError("Genre not found.", 404)
        i = order.index(gid)
        j = i - 1 if direction == "up" else i + 1
        if 0 <= j < len(order):
            order[i], order[j] = order[j], order[i]
        for pos, g in enumerate(order, start=1):  # renumber so ties can never reappear
            conn.execute("UPDATE genres SET sort_order = ? WHERE id = ?", (pos, g))
    rows = conn.execute(GENRE_SQL + "ORDER BY g.sort_order, g.name COLLATE NOCASE").fetchall()
    return jsonify({"items": [genre_dict(r) for r in rows]})


@bp.delete("/genres/<int:gid>")
@librarian_required
def delete_genre(gid):
    conn = get_db()
    with tx(conn):
        if conn.execute("SELECT 1 FROM genres WHERE id = ?", (gid,)).fetchone() is None:
            raise AppError("Genre not found.", 404)
        affected = _touch_genre_resources(conn, gid)
        conn.execute("DELETE FROM genres WHERE id = ?", (gid,))  # books keep existing, genre becomes empty
    sync_now()
    return jsonify({"ok": True, "books_uncategorised": affected})


# ---- admin: members --------------------------------------------------------

def member_dict(r):
    return {"id": r["id"], "username": r["username"], "full_name": r["full_name"], "role": r["role"],
            "active": bool(r["active"]), "created_at": r["created_at"],
            "active_loans": r["active_loans"], "overdue_loans": r["overdue_loans"]}


MEMBER_SQL = (
    "SELECT u.*, "
    "(SELECT COUNT(*) FROM loans l WHERE l.user_id = u.id AND l.status IN ('active','overdue')) AS active_loans, "
    "(SELECT COUNT(*) FROM loans l WHERE l.user_id = u.id AND l.status = 'overdue') AS overdue_loans "
    "FROM users u "
)


@bp.get("/admin/members")
@librarian_required
def list_members():
    conn = get_db()
    svc.mark_overdue(conn)
    q = (request.args.get("q") or "").strip()[:80]
    role = (request.args.get("role") or "").strip()
    page = get_int_arg("page", 1, 1, 100000)
    per_page = get_int_arg("per_page", 10, 1, 50)
    where, params = ["1=1"], []
    if q:
        where.append("(u.username LIKE ? OR u.full_name LIKE ?)")
        params += ["%" + q + "%"] * 2
    if role in ("member", "librarian"):
        where.append("u.role = ?")
        params.append(role)
    clause = " AND ".join(where)
    total = conn.execute("SELECT COUNT(*) FROM users u WHERE " + clause, params).fetchone()[0]
    rows = conn.execute(
        MEMBER_SQL + "WHERE " + clause + " ORDER BY u.role DESC, u.full_name COLLATE NOCASE LIMIT ? OFFSET ?",
        params + [per_page, (page - 1) * per_page],
    ).fetchall()
    return jsonify({"items": [member_dict(r) for r in rows], "total": total, "page": page,
                    "per_page": per_page, "pages": max(1, -(-total // per_page))})


@bp.post("/admin/members")
@librarian_required
def create_member():
    clean = svc.validate_member(json_body(), creating=True)
    conn = get_db()
    try:
        with tx(conn):
            cur = conn.execute(
                "INSERT INTO users (username, full_name, password_hash, role, created_at) VALUES (?,?,?,?,?)",
                (clean["username"], clean["full_name"], generate_password_hash(clean["password"]),
                 clean["role"], svc.iso(svc.utcnow())),
            )
    except sqlite3.IntegrityError:
        raise AppError("That username is already taken.", 409)
    return jsonify(member_dict(conn.execute(MEMBER_SQL + "WHERE u.id = ?", (cur.lastrowid,)).fetchone())), 201


@bp.put("/admin/members/<int:uid>")
@librarian_required
def update_member(uid):
    clean = svc.validate_member(json_body(), creating=False)
    conn = get_db()
    with tx(conn):
        row = conn.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()
        if row is None:
            raise AppError("Member not found.", 404)
        new_role = clean.get("role", row["role"])
        new_active = clean.get("active", row["active"])
        losing_staff = row["role"] == "librarian" and row["active"] and (new_role != "librarian" or not new_active)
        if losing_staff:
            if uid == g.user["id"]:
                raise AppError("You cannot demote or disable your own account.", 409)
            others = conn.execute(
                "SELECT COUNT(*) FROM users WHERE role = 'librarian' AND active = 1 AND id != ?", (uid,)
            ).fetchone()[0]
            if others == 0:
                raise AppError("At least one active librarian is required.", 409)
        if not new_active and row["active"]:
            open_loans = conn.execute(
                "SELECT COUNT(*) FROM loans WHERE user_id = ? AND status != 'returned'", (uid,)
            ).fetchone()[0]
            if open_loans:
                raise AppError("Cannot disable: this member still has %d item(s) on loan." % open_loans, 409)
        fields = {"full_name": clean.get("full_name", row["full_name"]), "role": new_role, "active": new_active}
        sets, vals = ["full_name = ?", "role = ?", "active = ?"], [fields["full_name"], new_role, new_active]
        if clean.get("password"):
            sets.append("password_hash = ?")
            vals.append(generate_password_hash(clean["password"]))
        if "username" in clean and clean["username"].lower() != row["username"].lower():
            sets.append("username = ?")
            vals.append(clean["username"])
        try:
            conn.execute("UPDATE users SET " + ", ".join(sets) + " WHERE id = ?", vals + [uid])
        except sqlite3.IntegrityError:
            raise AppError("That username is already taken.", 409)
    return jsonify(member_dict(conn.execute(MEMBER_SQL + "WHERE u.id = ?", (uid,)).fetchone()))


# ---- analytics & admin -----------------------------------------------------

@bp.get("/analytics")
@librarian_required
def analytics():
    conn = get_db()
    svc.mark_overdue(conn)
    one = lambda sql, p=(): conn.execute(sql, p).fetchone()[0]  # noqa: E731
    totals = {
        "resources": one("SELECT COUNT(*) FROM resources WHERE deleted = 0"),
        "copies": one("SELECT COALESCE(SUM(copies_total), 0) FROM resources WHERE deleted = 0"),
        "available_copies": one("SELECT COALESCE(SUM(copies_available), 0) FROM resources WHERE deleted = 0"),
        "members": one("SELECT COUNT(*) FROM users WHERE role = 'member'"),
        "active_loans": one("SELECT COUNT(*) FROM loans WHERE status = 'active'"),
        "overdue_loans": one("SELECT COUNT(*) FROM loans WHERE status = 'overdue'"),
        "searches": one("SELECT COUNT(*) FROM search_log"),
        "avg_search_ms": round(one("SELECT COALESCE(AVG(ms), 0) FROM search_log"), 2),
    }
    rows = lambda sql: [dict(r) for r in conn.execute(sql).fetchall()]  # noqa: E731
    return jsonify({
        "totals": totals,
        "top_searches": rows(
            "SELECT LOWER(query) AS query, COUNT(*) AS count FROM search_log "
            "GROUP BY LOWER(query) ORDER BY count DESC, query LIMIT 10"),
        "zero_result_searches": rows(
            "SELECT LOWER(query) AS query, COUNT(*) AS count FROM search_log WHERE results = 0 "
            "GROUP BY LOWER(query) ORDER BY count DESC, query LIMIT 10"),
        "most_borrowed": rows(
            "SELECT r.id, r.title, COUNT(*) AS loans FROM loans l JOIN resources r ON r.id = l.resource_id "
            "GROUP BY r.id ORDER BY loans DESC, r.title LIMIT 10"),
        "by_genre": rows(
            "SELECT COALESCE(g.name, 'No genre') AS genre, COUNT(*) AS count FROM resources r "
            "LEFT JOIN genres g ON g.id = r.genre_id WHERE r.deleted = 0 "
            "GROUP BY g.id ORDER BY count DESC, genre LIMIT 12"),
        "by_type": rows(
            "SELECT rtype AS type, COUNT(*) AS count FROM resources WHERE deleted = 0 "
            "GROUP BY rtype ORDER BY count DESC"),
    })


@bp.get("/admin/consistency")
@librarian_required
def consistency():
    try:
        report = sync.reconcile(get_db(), get_search_db())
    except sqlite3.Error as exc:
        raise AppError("Search database unavailable: %s" % exc, 503)
    return jsonify(report)


@bp.post("/admin/sync")
@librarian_required
def run_sync():
    try:
        count = sync.process_outbox(get_db(), get_search_db())
    except sqlite3.Error as exc:
        raise AppError("Search database unavailable: %s" % exc, 503)
    return jsonify({"processed": count})


@bp.post("/admin/reindex")
@librarian_required
def reindex():
    try:
        count = sync.reindex(get_db(), get_search_db())
    except sqlite3.Error as exc:
        raise AppError("Search database unavailable: %s" % exc, 503)
    return jsonify({"reindexed": count})


@bp.get("/health")
def health():
    status = {"database": "ok", "search_index": "ok", "pending_outbox": None}
    try:
        status["pending_outbox"] = get_db().execute(
            "SELECT COUNT(*) FROM outbox WHERE processed_at IS NULL").fetchone()[0]
    except sqlite3.Error:
        status["database"] = "down"
    try:
        get_search_db().execute("SELECT 1 FROM resources_fts LIMIT 1")
    except sqlite3.Error:
        status["search_index"] = "down"
    code = 200 if status["database"] == "ok" else 503
    return jsonify(status), code
