"""Business rules: validation, borrowing, returning, renewing, overdue detection."""
import csv
import io
import re
from datetime import datetime, timedelta, timezone

from .db import tx
from .errors import AppError

RESOURCE_TYPES = ("book", "thesis", "journal", "report")
YEAR_MIN = 1000
COPIES_MIN, COPIES_MAX = 1, 100
USERNAME_RE = re.compile(r"^[A-Za-z0-9_]{3,30}$")
PASSWORD_MIN, PASSWORD_MAX = 6, 72


# ---- time helpers ----------------------------------------------------------

def utcnow():
    return datetime.now(timezone.utc)


def iso(dt):
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds")


def parse_iso(text):
    return datetime.fromisoformat(text)


# ---- validation ------------------------------------------------------------

def _clean_isbn(value):
    cleaned = re.sub(r"[\s-]", "", str(value or ""))
    if not cleaned:
        return ""
    if re.fullmatch(r"\d{13}", cleaned) or re.fullmatch(r"\d{9}[\dXx]", cleaned):
        return cleaned.upper()
    return None


def validate_resource(data):
    """Validate/normalise resource input. Raises AppError(422) listing every problem."""
    errors = {}
    clean = {}

    title = str(data.get("title") or "").strip()
    if not title:
        errors["title"] = "Title is required."
    elif len(title) > 200:
        errors["title"] = "Title must be at most 200 characters."
    clean["title"] = title

    author = str(data.get("author") or "").strip()
    if not author:
        errors["author"] = "Author is required."
    elif len(author) > 120:
        errors["author"] = "Author must be at most 120 characters."
    clean["author"] = author

    rtype = str(data.get("type") or data.get("rtype") or "book").strip().lower()
    if rtype not in RESOURCE_TYPES:
        errors["type"] = "Type must be one of: %s." % ", ".join(RESOURCE_TYPES)
    clean["rtype"] = rtype

    isbn = _clean_isbn(data.get("isbn"))
    if isbn is None:
        errors["isbn"] = "ISBN must have 10 or 13 digits (hyphens allowed)."
        isbn = ""
    clean["isbn"] = isbn

    year_raw = data.get("year")
    year = None
    if year_raw not in (None, ""):
        try:
            year = int(str(year_raw).strip())
        except ValueError:
            errors["year"] = "Year must be a whole number."
        else:
            year_max = utcnow().year + 1
            if not (YEAR_MIN <= year <= year_max):
                errors["year"] = "Year must be between %d and %d." % (YEAR_MIN, year_max)
    clean["year"] = year

    for key, limit in (("department", 80), ("keywords", 300), ("description", 2000)):
        value = str(data.get(key) or "").strip()
        if len(value) > limit:
            errors[key] = "%s must be at most %d characters." % (key.capitalize(), limit)
        clean[key] = value

    genre_raw = data.get("genre_id")
    genre_id = None
    if genre_raw not in (None, "", 0, "0"):
        try:
            genre_id = int(str(genre_raw).strip())
        except ValueError:
            errors["genre_id"] = "Genre is not valid."
    clean["genre_id"] = genre_id

    copies_raw = data.get("copies", data.get("copies_total", 1))
    if copies_raw in (None, ""):
        copies_raw = 1
    try:
        copies = int(str(copies_raw).strip())
    except ValueError:
        errors["copies"] = "Copies must be a whole number."
        copies = 1
    else:
        if not (COPIES_MIN <= copies <= COPIES_MAX):
            errors["copies"] = "Copies must be between %d and %d." % (COPIES_MIN, COPIES_MAX)
    clean["copies"] = copies

    if errors:
        raise AppError("Validation failed.", 422, errors)
    return clean


def validate_registration(data):
    errors = {}
    username = str(data.get("username") or "").strip()
    if not USERNAME_RE.match(username):
        errors["username"] = "Username must be 3-30 letters, digits or underscores."
    full_name = str(data.get("full_name") or "").strip()
    if not (1 <= len(full_name) <= 80):
        errors["full_name"] = "Full name is required (max 80 characters)."
    password = str(data.get("password") or "")
    if not (PASSWORD_MIN <= len(password) <= PASSWORD_MAX):
        errors["password"] = "Password must be %d-%d characters." % (PASSWORD_MIN, PASSWORD_MAX)
    if errors:
        raise AppError("Validation failed.", 422, errors)
    return {"username": username, "full_name": full_name, "password": password}


GENRE_NAME_MAX = 40


def validate_genre(data):
    errors, clean = {}, {}
    name = " ".join(str(data.get("name") or "").split())
    if not (2 <= len(name) <= GENRE_NAME_MAX):
        errors["name"] = "Genre name must be 2-%d characters." % GENRE_NAME_MAX
    clean["name"] = name
    name_bn = " ".join(str(data.get("name_bn") or "").split())
    if len(name_bn) > GENRE_NAME_MAX:
        errors["name_bn"] = "Bangla name must be at most %d characters." % GENRE_NAME_MAX
    clean["name_bn"] = name_bn
    hue_raw = data.get("hue")
    hue = None
    if hue_raw not in (None, ""):
        try:
            hue = int(str(hue_raw).strip())
        except ValueError:
            errors["hue"] = "Colour must be a number between 0 and 359."
        else:
            if not 0 <= hue <= 359:
                errors["hue"] = "Colour must be a number between 0 and 359."
    clean["hue"] = hue
    if errors:
        raise AppError("Validation failed.", 422, errors)
    return clean


def validate_member(data, creating):
    """Validate an admin create/update of a user. On update every field is optional."""
    errors, clean = {}, {}
    if creating or "username" in data:
        username = str(data.get("username") or "").strip()
        if not USERNAME_RE.match(username):
            errors["username"] = "Username must be 3-30 letters, digits or underscores."
        clean["username"] = username
    if creating or "full_name" in data:
        full_name = str(data.get("full_name") or "").strip()
        if not (1 <= len(full_name) <= 80):
            errors["full_name"] = "Full name is required (max 80 characters)."
        clean["full_name"] = full_name
    password = str(data.get("password") or "")
    if creating or password:
        if not (PASSWORD_MIN <= len(password) <= PASSWORD_MAX):
            errors["password"] = "Password must be %d-%d characters." % (PASSWORD_MIN, PASSWORD_MAX)
        clean["password"] = password
    if creating or "role" in data:
        role = str(data.get("role") or "member").strip().lower()
        if role not in ("member", "librarian"):
            errors["role"] = "Role must be member or librarian."
        clean["role"] = role
    if "active" in data:
        clean["active"] = 1 if data["active"] in (True, 1, "1", "true") else 0
    if errors:
        raise AppError("Validation failed.", 422, errors)
    return clean


COVER_MAX_BYTES = 1024 * 1024


def sniff_image(blob):
    """Return the file extension for PNG/JPEG/WebP bytes, else None (SVG is refused on purpose)."""
    if blob.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if blob.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if blob[:4] == b"RIFF" and blob[8:12] == b"WEBP":
        return "webp"
    return None


# ---- loans -----------------------------------------------------------------

def mark_overdue(conn, now=None):
    """Flag active loans whose due date has passed. Returns the number changed."""
    now = now or utcnow()
    cur = conn.execute(
        "UPDATE loans SET status = 'overdue' WHERE status = 'active' AND due_at < ?",
        (iso(now),),
    )
    return cur.rowcount


def borrow(conn, user_id, resource_id, loan_days, max_active, now=None):
    now = now or utcnow()
    mark_overdue(conn, now)
    with tx(conn):
        res = conn.execute(
            "SELECT id, title, copies_available FROM resources WHERE id = ? AND deleted = 0",
            (resource_id,),
        ).fetchone()
        if res is None:
            raise AppError("Resource not found.", 404)
        if res["copies_available"] < 1:
            raise AppError("No copies of this resource are currently available.", 409)

        loans = conn.execute(
            "SELECT resource_id, status FROM loans WHERE user_id = ? AND status IN ('active', 'overdue')",
            (user_id,),
        ).fetchall()
        if any(l["status"] == "overdue" for l in loans):
            raise AppError("This member has overdue items and must return them first.", 409)
        if any(l["resource_id"] == resource_id for l in loans):
            raise AppError("This member already has this resource on loan.", 409)
        if len(loans) >= max_active:
            raise AppError("Loan limit reached (%d items)." % max_active, 409)

        cur = conn.execute(
            "INSERT INTO loans (resource_id, user_id, borrowed_at, due_at, status) VALUES (?, ?, ?, ?, 'active')",
            (resource_id, user_id, iso(now), iso(now + timedelta(days=loan_days))),
        )
        conn.execute(
            "UPDATE resources SET copies_available = copies_available - 1 WHERE id = ?",
            (resource_id,),
        )
        return cur.lastrowid


def return_loan(conn, loan_id, acting_user, now=None):
    now = now or utcnow()
    with tx(conn):
        loan = conn.execute("SELECT * FROM loans WHERE id = ?", (loan_id,)).fetchone()
        if loan is None:
            raise AppError("Loan not found.", 404)
        if acting_user["role"] != "librarian" and loan["user_id"] != acting_user["id"]:
            raise AppError("You can only return your own loans.", 403)
        if loan["status"] == "returned":
            raise AppError("This loan has already been returned.", 409)
        conn.execute(
            "UPDATE loans SET status = 'returned', returned_at = ? WHERE id = ?",
            (iso(now), loan_id),
        )
        conn.execute(
            "UPDATE resources SET copies_available = copies_available + 1 WHERE id = ?",
            (loan["resource_id"],),
        )
    return loan["resource_id"]


def renew_loan(conn, loan_id, acting_user, loan_days, max_renewals, now=None):
    now = now or utcnow()
    mark_overdue(conn, now)
    with tx(conn):
        loan = conn.execute("SELECT * FROM loans WHERE id = ?", (loan_id,)).fetchone()
        if loan is None:
            raise AppError("Loan not found.", 404)
        if acting_user["role"] != "librarian" and loan["user_id"] != acting_user["id"]:
            raise AppError("You can only renew your own loans.", 403)
        if loan["status"] == "returned":
            raise AppError("This loan has already been returned.", 409)
        if loan["status"] == "overdue":
            raise AppError("Overdue loans cannot be renewed. Please return the item.", 409)
        if loan["renewals"] >= max_renewals:
            raise AppError("Renewal limit reached.", 409)
        new_due = parse_iso(loan["due_at"]) + timedelta(days=loan_days)
        conn.execute(
            "UPDATE loans SET due_at = ?, renewals = renewals + 1 WHERE id = ?",
            (iso(new_due), loan_id),
        )
    return iso(new_due)


# ---- CSV import ------------------------------------------------------------

def parse_csv(text):
    """Yield (row_number, dict) from CSV text with a header row."""
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames or "title" not in [f.strip().lower() for f in reader.fieldnames]:
        raise AppError("CSV must have a header row containing at least 'title' and 'author'.", 422)
    for number, row in enumerate(reader, start=2):
        yield number, {(k or "").strip().lower(): (v or "").strip() for k, v in row.items()}
