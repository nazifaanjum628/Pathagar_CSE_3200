"""Shared test helpers."""
from werkzeug.security import generate_password_hash

from app import db as dbm
from app import search_index
from app.services import iso, utcnow


def db_conn(app):
    return dbm.connect(app.config["DB_PATH"])


def search_conn(app):
    return search_index.open_search_db(app.config["SEARCH_DB_PATH"])


def add_user(app, username, password="secret1", role="member", full_name=None):
    conn = db_conn(app)
    try:
        conn.execute(
            "INSERT INTO users (username, full_name, password_hash, role, created_at) VALUES (?,?,?,?,?)",
            (username, full_name or username.title(), generate_password_hash(password), role, iso(utcnow())),
        )
        return conn.execute("SELECT id FROM users WHERE username = ?", (username,)).fetchone()["id"]
    finally:
        conn.close()


def login(app, username, password="secret1"):
    client = app.test_client()
    res = client.post("/api/auth/login", json={"username": username, "password": password})
    assert res.status_code == 200, res.get_json()
    return client


def new_resource(client, **overrides):
    data = {"title": "Sample Title", "author": "Some Author", "type": "book", "copies": 1}
    data.update(overrides)
    res = client.post("/api/resources", json=data)
    assert res.status_code == 201, res.get_json()
    return res.get_json()


def search(client, q, **params):
    params["q"] = q
    res = client.get("/api/resources", query_string=params)
    assert res.status_code == 200, res.get_json()
    return res.get_json()
