"""পাঠাগার (Pathagar) - Digital Resource-Sharing & Search Platform for the RUET Central Library."""
import logging
import os
import secrets

from flask import Flask, send_from_directory

from . import db, scheduler, search_index, sync
from .config import Config


def _load_or_create_secret(folder):
    """Persist a random SECRET_KEY next to the databases so sessions survive restarts."""
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, ".secret_key")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            return fh.read().strip()
    key = secrets.token_hex(32)
    with open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as fh:
        fh.write(key)
    return key


def create_app(overrides=None):
    app = Flask(__name__, static_folder="static", static_url_path="/static")
    app.config.from_object(Config)
    if overrides:
        app.config.update(overrides)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")

    # Never run with a publicly known session-signing key: generate one on first start.
    if app.config["SECRET_KEY"] == Config.SECRET_KEY and not app.testing and not (overrides or {}).get("SECRET_KEY"):
        app.config["SECRET_KEY"] = _load_or_create_secret(os.path.dirname(app.config["DB_PATH"]))

    db.init_db(app.config["DB_PATH"])
    index_discarded = search_index.init_search_db(app.config["SEARCH_DB_PATH"])

    # Catch up on any index updates left over from a previous run.
    conn = db.connect(app.config["DB_PATH"])
    sconn = search_index.open_search_db(app.config["SEARCH_DB_PATH"])
    try:
        if index_discarded:  # index file came from an older version: rebuild it
            sync.reindex(conn, sconn)
        sync.process_outbox(conn, sconn)
    finally:
        conn.close()
        sconn.close()

    app.config.setdefault("UPLOAD_DIR", None)
    if not app.config["UPLOAD_DIR"]:
        app.config["UPLOAD_DIR"] = os.path.join(os.path.dirname(app.config["DB_PATH"]), "uploads")
    os.makedirs(os.path.join(app.config["UPLOAD_DIR"], "covers"), exist_ok=True)

    from .routes import bp
    app.register_blueprint(bp)
    app.teardown_appcontext(db.close_connections)

    @app.get("/")
    def index():
        return send_from_directory(app.static_folder, "index.html")

    @app.get("/uploads/covers/<path:name>")
    def uploaded_cover(name):
        resp = send_from_directory(os.path.join(app.config["UPLOAD_DIR"], "covers"), name)
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["Cache-Control"] = "public, max-age=3600"
        return resp

    if app.config["SCHEDULER_ENABLED"] and not app.testing:
        app.scheduler = scheduler.start(app)

    return app
