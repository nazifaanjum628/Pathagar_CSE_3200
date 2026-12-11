"""UNIT TESTS - input validation.

Techniques: equivalence partitioning (valid / invalid classes) and boundary value
analysis (just below, on, and just above each limit).
"""
import pytest

from app.errors import AppError
from app.services import utcnow, validate_registration, validate_resource

BASE = {"title": "T", "author": "A"}
THIS_YEAR = utcnow().year


def ok(**kw):
    return validate_resource({**BASE, **kw})


def fails(field, **kw):
    with pytest.raises(AppError) as exc:
        validate_resource({**BASE, **kw})
    assert exc.value.status == 422
    assert field in exc.value.details
    return exc.value


@pytest.mark.req("FR-03")
@pytest.mark.parametrize("year", [1000, 1999, THIS_YEAR, THIS_YEAR + 1, "", None])
def test_year_valid_values_and_boundaries(year):
    assert ok(year=year)["year"] == (int(year) if year not in ("", None) else None)


@pytest.mark.req("FR-03")
@pytest.mark.parametrize("year", [999, 0, -5, THIS_YEAR + 2, "abc", "20x4", "19.5"])
def test_year_invalid_values_and_boundaries(year):
    fails("year", year=year)


@pytest.mark.req("FR-03")
@pytest.mark.parametrize("copies", [1, 2, 50, 99, 100, "7"])
def test_copies_valid(copies):
    assert ok(copies=copies)["copies"] == int(copies)


@pytest.mark.req("FR-03")
@pytest.mark.parametrize("copies", [0, -1, 101, 1000, "many", "1.5"])
def test_copies_invalid(copies):
    fails("copies", copies=copies)


@pytest.mark.req("FR-03")
def test_copies_defaults_to_one():
    assert validate_resource(BASE)["copies"] == 1


@pytest.mark.req("FR-03")
@pytest.mark.parametrize("title", ["A", "x" * 199, "x" * 200, "  padded  "])
def test_title_valid(title):
    assert ok(title=title)["title"] == title.strip()


@pytest.mark.req("FR-03")
@pytest.mark.parametrize("title", ["", "   ", None, "x" * 201])
def test_title_invalid(title):
    fails("title", title=title)


@pytest.mark.req("FR-03")
def test_author_required_and_max_length():
    fails("author", author="")
    fails("author", author="a" * 121)
    assert ok(author="a" * 120)["author"] == "a" * 120


@pytest.mark.req("FR-03")
@pytest.mark.parametrize("isbn,expected", [
    ("", ""), ("9780132350884", "9780132350884"), ("978-0-13-235088-4", "9780132350884"),
    ("0132350882", "0132350882"), ("013235088x", "013235088X"),
])
def test_isbn_valid(isbn, expected):
    assert ok(isbn=isbn)["isbn"] == expected


@pytest.mark.req("FR-03")
@pytest.mark.parametrize("isbn", ["12345", "978013235088", "97801323508844", "abcdefghij", "12345678X9"])
def test_isbn_invalid(isbn):
    fails("isbn", isbn=isbn)


@pytest.mark.req("FR-03")
@pytest.mark.parametrize("rtype", ["book", "thesis", "journal", "report", "BOOK"])
def test_type_valid(rtype):
    assert ok(type=rtype)["rtype"] == rtype.lower()


@pytest.mark.req("FR-03")
def test_type_invalid_and_default():
    fails("type", type="magazine")
    assert validate_resource(BASE)["rtype"] == "book"


@pytest.mark.req("FR-03")
def test_all_errors_reported_together():
    with pytest.raises(AppError) as exc:
        validate_resource({"title": "", "author": "", "year": "abc", "copies": 0})
    assert {"title", "author", "year", "copies"} <= set(exc.value.details)


# ---- registration ----------------------------------------------------------

REG = {"username": "alice_1", "full_name": "Alice", "password": "secret1"}


@pytest.mark.req("FR-01")
@pytest.mark.parametrize("username", ["abc", "a" * 30, "user_name_9", "ABC"])
def test_username_valid(username):
    assert validate_registration({**REG, "username": username})["username"] == username


@pytest.mark.req("FR-01")
@pytest.mark.parametrize("username", ["", "ab", "a" * 31, "has space", "semi;colon", "dash-es", "ünï"])
def test_username_invalid(username):
    with pytest.raises(AppError) as exc:
        validate_registration({**REG, "username": username})
    assert "username" in exc.value.details


@pytest.mark.req("FR-01")
@pytest.mark.parametrize("password,valid", [("12345", False), ("123456", True), ("x" * 72, True), ("x" * 73, False), ("", False)])
def test_password_length_boundaries(password, valid):
    if valid:
        validate_registration({**REG, "password": password})
    else:
        with pytest.raises(AppError) as exc:
            validate_registration({**REG, "password": password})
        assert "password" in exc.value.details


@pytest.mark.req("FR-01")
def test_full_name_required():
    with pytest.raises(AppError):
        validate_registration({**REG, "full_name": "  "})
