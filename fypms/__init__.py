"""Final-Year Project Management System (FYPMS) - Flask application factory."""
import os
import secrets

from flask import Flask, jsonify, request, send_from_directory
from werkzeug.exceptions import HTTPException

from . import db as database
from .config import Config
from .security import check_csrf
from .utils import ApiError

STATIC_DIR = os.path.join(os.path.dirname(__file__), "static")


def _ensure_secret(app):
    if app.config.get("SECRET_KEY"):
        return
    key_file = os.path.join(os.path.dirname(os.path.abspath(app.config["DATABASE"])), "secret.key")
    if app.config["DATABASE"] == ":memory:":
        app.config["SECRET_KEY"] = secrets.token_hex(32)
        return
    os.makedirs(os.path.dirname(key_file), exist_ok=True)
    if not os.path.exists(key_file):
        with open(key_file, "w", encoding="utf-8") as fh:
            fh.write(secrets.token_hex(32))
    with open(key_file, encoding="utf-8") as fh:
        app.config["SECRET_KEY"] = fh.read().strip()


def create_app(test_config: dict = None) -> Flask:
    app = Flask(__name__, static_folder=STATIC_DIR, static_url_path="/static")
    app.config.from_object(Config)
    for key, env in (("DATABASE", "FYPMS_DATABASE"), ("UPLOAD_FOLDER", "FYPMS_UPLOAD_FOLDER"), ("SECRET_KEY", "FYPMS_SECRET_KEY")):
        if os.environ.get(env):                      # read at start-up, so manage.py / run.py honour the environment
            app.config[key] = os.environ[env]
    if test_config:
        app.config.update(test_config)
    _ensure_secret(app)
    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)
    database.init_app(app)

    # ---- request hooks -------------------------------------------------------------------------
    @app.before_request
    def _csrf_guard():
        check_csrf()

    @app.after_request
    def _headers(resp):
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Referrer-Policy"] = "same-origin"
        resp.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
            "frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
        )
        if request.path.startswith("/api/"):
            resp.headers["Cache-Control"] = "no-store"
        return resp

    # ---- error handlers (always JSON for /api) -------------------------------------------------
    @app.errorhandler(ApiError)
    def _api_error(err):
        body = {"ok": False, "error": err.message}
        if err.fields:
            body["fields"] = err.fields
        return jsonify(body), err.status

    @app.errorhandler(413)
    def _too_large(_e):
        limit = app.config["MAX_CONTENT_LENGTH"] // (1024 * 1024)
        return jsonify({"ok": False, "error": f"File too large. Maximum size is {limit} MB."}), 413

    @app.errorhandler(HTTPException)
    def _http_error(err):
        return jsonify({"ok": False, "error": err.description or err.name}), err.code

    @app.errorhandler(Exception)
    def _unexpected(err):
        app.logger.exception("Unhandled error: %s", err)
        return jsonify({"ok": False, "error": "Internal server error."}), 500

    # ---- blueprints ----------------------------------------------------------------------------
    from .routes import auth, proposals, milestones, evaluation, misc

    for module in (auth, proposals, milestones, evaluation, misc):
        app.register_blueprint(module.bp)

    # ---- single-page front end -----------------------------------------------------------------
    @app.route("/")
    def index():
        return send_from_directory(STATIC_DIR, "index.html")

    @app.route("/api/health")
    def health():
        database.get_db().execute("SELECT 1").fetchone()
        return jsonify({"ok": True, "status": "healthy"})

    return app
