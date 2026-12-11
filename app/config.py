"""Configuration. Every value can be overridden with an environment variable."""
import os

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-only-change-me")
    # Relational database: users, resources, loans, outbox, search log (transactions)
    DB_PATH = os.environ.get("LIB_DB", os.path.join(BASE_DIR, "data", "library.db"))
    # Search database: full-text index of resource metadata (kept in sync by sync service)
    SEARCH_DB_PATH = os.environ.get("LIB_SEARCH_DB", os.path.join(BASE_DIR, "data", "search.db"))

    LOAN_DAYS = int(os.environ.get("LOAN_DAYS", "14"))
    MAX_ACTIVE_LOANS = int(os.environ.get("MAX_ACTIVE_LOANS", "3"))
    MAX_RENEWALS = int(os.environ.get("MAX_RENEWALS", "1"))

    SCHEDULER_ENABLED = os.environ.get("SCHEDULER_ENABLED", "1") == "1"
    SCHEDULER_INTERVAL_SECONDS = int(os.environ.get("SCHEDULER_INTERVAL", "60"))

    MAX_CONTENT_LENGTH = 2 * 1024 * 1024  # 2 MB upload cap (CSV import)
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"

    LOGIN_MAX_FAILURES = 5
    LOGIN_WINDOW_SECONDS = 300
