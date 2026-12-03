"""Authentication helpers: password hashing, session user, role guards, CSRF and safe file uploads."""
import hmac
import os
import secrets
import uuid
from functools import wraps

from flask import current_app, g, request, session, send_file
from werkzeug.security import check_password_hash, generate_password_hash

from .db import get_db
from .utils import ApiError

CSRF_SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


# ---------------------------------------------------------------- passwords
def hash_password(pw: str) -> str:
    return generate_password_hash(pw, method="pbkdf2:sha256:260000")


def verify_password(stored: str, pw: str) -> bool:
    return check_password_hash(stored, pw)


# ---------------------------------------------------------------- CSRF
def csrf_token() -> str:
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(32)
    return session["csrf"]


def check_csrf() -> None:
    """Called from before_request for every state-changing /api request."""
    if request.method in CSRF_SAFE_METHODS or not request.path.startswith("/api/"):
        return
    sent = request.headers.get("X-CSRF-Token", "")
    expected = session.get("csrf", "")
    if not expected or not sent or not hmac.compare_digest(sent, expected):
        raise ApiError(403, "Invalid or missing CSRF token. Reload the page and try again.")


# ---------------------------------------------------------------- current user / role guards
def load_user():
    uid = session.get("uid")
    if not uid:
        return None
    row = get_db().execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()
    if row is None or not row["is_active"]:
        session.pop("uid", None)
        return None
    return row


def login_required(*roles):
    """@login_required() = any signed-in user; @login_required('admin','guide') = only these roles."""

    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            user = load_user()
            if user is None:
                raise ApiError(401, "Please sign in to continue.")
            if roles and user["role"] not in roles:
                raise ApiError(403, "You are not authorised to perform this action.")
            g.user = user
            return fn(*args, **kwargs)

        return wrapper

    return decorator


def public_user(row) -> dict:
    keys = ("id", "name", "email", "identifier", "role", "department", "contact", "max_groups", "is_active", "created_at")
    return {k: row[k] for k in keys}


# ---------------------------------------------------------------- uploads
_MAGIC = {
    "pdf": (b"%PDF",),
    "docx": (b"PK\x03\x04",),
    "pptx": (b"PK\x03\x04",),
    "zip": (b"PK\x03\x04",),
    "doc": (b"\xd0\xcf\x11\xe0",),
    "ppt": (b"\xd0\xcf\x11\xe0",),
}


def save_upload(field: str, allowed: set, category: str, required: bool = True):
    """Validate and store an uploaded file. Returns (relative_path, original_name) or (None, None)."""
    storage = request.files.get(field)
    if storage is None or not storage.filename:
        if required:
            raise ApiError(400, "A file is required.", {field: "Please choose a file."})
        return None, None
    original = os.path.basename(storage.filename.replace("\\", "/"))
    ext = original.rsplit(".", 1)[-1].lower() if "." in original else ""
    if ext not in allowed:
        raise ApiError(400, f"Invalid file format. Allowed: {', '.join(sorted(allowed))}.",
                       {field: f"Allowed formats: {', '.join(sorted(allowed))}"})
    head = storage.stream.read(8)
    storage.stream.seek(0)
    if not head:
        raise ApiError(400, "The uploaded file is empty.", {field: "File is empty."})
    if ext in _MAGIC:
        if not any(head.startswith(m) for m in _MAGIC[ext]):
            raise ApiError(400, "File content does not match its extension.", {field: "Corrupt or mislabelled file."})
    elif ext == "txt":
        sample = storage.stream.read(2048)
        storage.stream.seek(0)
        if b"\x00" in sample:
            raise ApiError(400, "Text file contains binary data.", {field: "Not a valid text file."})
    folder = os.path.join(current_app.config["UPLOAD_FOLDER"], category)
    os.makedirs(folder, exist_ok=True)
    stored = f"{uuid.uuid4().hex}.{ext}"
    storage.save(os.path.join(folder, stored))
    return f"{category}/{stored}", original[:150]


def send_stored(rel_path: str, download_name: str):
    base = os.path.realpath(current_app.config["UPLOAD_FOLDER"])
    full = os.path.realpath(os.path.join(base, rel_path))
    if not full.startswith(base + os.sep) or not os.path.isfile(full):
        raise ApiError(404, "File not found.")
    return send_file(full, as_attachment=True, download_name=download_name)


def remove_stored(rel_path: str) -> None:
    if not rel_path:
        return
    base = os.path.realpath(current_app.config["UPLOAD_FOLDER"])
    full = os.path.realpath(os.path.join(base, rel_path))
    if full.startswith(base + os.sep) and os.path.isfile(full):
        try:
            os.remove(full)
        except OSError:
            pass
