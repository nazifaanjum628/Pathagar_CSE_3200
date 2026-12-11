"""UNIT TESTS - search query building and the FTS index in isolation."""
import pytest

from app import search_index as si


def row(i, title, author="Author", keywords="", description="", dept="CSE", rtype="book"):
    return {"id": i, "title": title, "author": author, "keywords": keywords,
            "description": description, "department": dept, "rtype": rtype, "updated_at": "t"}


@pytest.fixture
def sconn(tmp_path):
    conn = si.open_search_db(str(tmp_path / "s.db"))
    yield conn
    conn.close()


@pytest.mark.req("FR-07")
def test_build_match_quotes_every_token_as_prefix():
    assert si.build_match("oper sys") == '"oper"* AND "sys"*'


@pytest.mark.req("FR-07")
@pytest.mark.parametrize("text", ["", "   ", "!!!", "***", '""', None])
def test_build_match_returns_none_without_words(text):
    assert si.build_match(text) is None


@pytest.mark.req("FR-07", "NFR-03")
@pytest.mark.parametrize("text", ['" OR 1=1 --', "title:secret", "a NEAR b", "(unbalanced", "foo*bar", "-minus", "AND OR NOT"])
def test_hostile_or_operator_text_never_raises(sconn, text):
    si.upsert(sconn, row(1, "Anything"))
    si.search(sconn, text)  # must not raise a syntax error


@pytest.mark.req("FR-07")
def test_build_match_caps_token_count():
    assert si.build_match(" ".join(["w"] * 50)).count("AND") == 9


@pytest.mark.req("FR-07")
def test_prefix_and_case_insensitive_match(sconn):
    si.upsert(sconn, row(1, "Operating Systems"))
    assert si.search(sconn, "OPER sys") == [1]


@pytest.mark.req("FR-07")
def test_stemming_matches_plural_forms(sconn):
    si.upsert(sconn, row(1, "Relational Databases"))
    assert si.search(sconn, "database") == [1]


@pytest.mark.req("FR-07")
def test_title_match_outranks_description_match(sconn):
    si.upsert(sconn, row(1, "Cooking for Beginners", description="a short note about networks"))
    si.upsert(sconn, row(2, "Computer Networks", description="introductory text"))
    assert si.search(sconn, "networks")[0] == 2


@pytest.mark.req("FR-07")
def test_all_words_must_match(sconn):
    si.upsert(sconn, row(1, "Operating Systems"))
    si.upsert(sconn, row(2, "Operating Theatre Design"))
    assert si.search(sconn, "operating systems") == [1]


@pytest.mark.req("FR-07")
def test_search_by_author_keywords_and_accent_insensitive(sconn):
    si.upsert(sconn, row(1, "Untitled", author="José Álvarez", keywords="quantum"))
    assert si.search(sconn, "jose") == [1]
    assert si.search(sconn, "quantum") == [1]


@pytest.mark.req("FR-17")
def test_upsert_replaces_and_delete_removes(sconn):
    si.upsert(sconn, row(1, "Old Title"))
    si.upsert(sconn, row(1, "New Title"))
    assert si.search(sconn, "old") == []
    assert si.search(sconn, "new") == [1]
    si.delete(sconn, 1)
    assert si.search(sconn, "new") == []
