import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

from app import create_app  # noqa: E402
from app.routes import reset_login_throttle  # noqa: E402
import helpers  # noqa: E402


@pytest.fixture
def app(tmp_path):
    application = create_app({
        "TESTING": True,
        "SCHEDULER_ENABLED": False,
        "SECRET_KEY": "test-secret",
        "DB_PATH": str(tmp_path / "library.db"),
        "SEARCH_DB_PATH": str(tmp_path / "search.db"),
    })
    reset_login_throttle()
    helpers.add_user(application, "librarian", role="librarian", full_name="Lib Rarian")
    helpers.add_user(application, "alice", full_name="Alice Student")
    helpers.add_user(application, "bob", full_name="Bob Faculty")
    return application


@pytest.fixture
def lib(app):
    return helpers.login(app, "librarian")


@pytest.fixture
def alice(app):
    return helpers.login(app, "alice")


@pytest.fixture
def bob(app):
    return helpers.login(app, "bob")
