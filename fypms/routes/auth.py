"""FR-1 User Registration & Profile Management, FR-2 Authentication / Login."""
import sqlite3
from datetime import timedelta

from flask import Blueprint, current_app, g, session

from .. import clock, validators as v
from ..db import get_db, transaction
from ..security import (csrf_token, hash_password, load_user, login_required, public_user, verify_password)
from ..utils import ApiError, json_body, ok, rows_list

bp = Blueprint("auth", __name__, url_prefix="/api")


@bp.get("/auth/csrf")
def get_csrf():
    return ok(csrf=csrf_token())


@bp.post("/auth/register")
def register():
    data = json_body()
    name = v.name(data)
    email = v.email(data)
    ident = v.identifier(data)
    role = v.role(data)
    dept = v.text(data, "department", "Department", 2, 60)
    contact = v.phone(data)
    pw = v.password(data)
    db = get_db()
    if db.execute("SELECT 1 FROM users WHERE email = ?", (email,)).fetchone():
        raise ApiError(409, "This email is already registered.", {"email": "Email already registered."})
    if db.execute("SELECT 1 FROM users WHERE identifier = ?", (ident,)).fetchone():
        raise ApiError(409, "This Roll No / Employee ID is already registered.",
                       {"identifier": "ID already registered."})
    try:
        with transaction(db):
            cur = db.execute(
                "INSERT INTO users (name, email, identifier, role, department, contact, password_hash, max_groups, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (name, email, ident, role, dept, contact, hash_password(pw),
                 current_app.config["DEFAULT_GUIDE_QUOTA"], clock.now_iso()),
            )
    except sqlite3.IntegrityError:
        raise ApiError(409, "Email or ID already registered.")
    user = db.execute("SELECT * FROM users WHERE id = ?", (cur.lastrowid,)).fetchone()
    return ok(201, user=public_user(user), message="Registration successful. You can now sign in.")


@bp.post("/auth/login")
def login():
    data = json_body()
    login_id = data.get("login")
    pw = data.get("password")
    if not isinstance(login_id, str) or not login_id.strip() or not isinstance(pw, str) or not pw:
        raise ApiError(400, "Email / ID and password are required.")
    login_id = login_id.strip()
    db = get_db()
    row = db.execute("SELECT * FROM users WHERE email = ? OR identifier = ?", (login_id, login_id)).fetchone()
    now = clock.now_iso()
    if row is not None and row["locked_until"] and row["locked_until"] > now:
        raise ApiError(429, "Too many failed attempts. Account locked temporarily; try again later.")
    if row is None or not row["is_active"] or not verify_password(row["password_hash"], pw):
        if row is not None and row["is_active"]:
            attempts = row["failed_attempts"] + 1
            locked = None
            if attempts >= current_app.config["MAX_FAILED_LOGINS"]:
                locked = (clock.now() + timedelta(minutes=current_app.config["LOCKOUT_MINUTES"])).strftime("%Y-%m-%d %H:%M:%S")
                attempts = 0
            with transaction(db):
                db.execute("UPDATE users SET failed_attempts = ?, locked_until = ? WHERE id = ?",
                           (attempts, locked, row["id"]))
        raise ApiError(401, "Invalid credentials.")
    with transaction(db):
        db.execute("UPDATE users SET failed_attempts = 0, locked_until = NULL WHERE id = ?", (row["id"],))
    csrf = session.get("csrf")
    session.clear()                      # prevent session fixation
    session["uid"] = row["id"]
    session["csrf"] = csrf or csrf_token()
    session.permanent = True
    return ok(user=public_user(row), csrf=session["csrf"])


@bp.post("/auth/logout")
def logout():
    session.pop("uid", None)
    return ok(message="Signed out.")


@bp.get("/auth/me")
def me():
    user = load_user()
    return ok(user=public_user(user) if user else None, csrf=csrf_token())


# ------------------------------------------------------------------ profile (extra 1)
@bp.put("/profile")
@login_required()
def update_profile():
    data = json_body()
    name = v.name(data)
    dept = v.text(data, "department", "Department", 2, 60)
    contact = v.phone(data)
    db = get_db()
    with transaction(db):
        db.execute("UPDATE users SET name = ?, department = ?, contact = ? WHERE id = ?",
                   (name, dept, contact, g.user["id"]))
    return ok(user=public_user(db.execute("SELECT * FROM users WHERE id = ?", (g.user["id"],)).fetchone()))


@bp.post("/profile/password")
@login_required()
def change_password():
    data = json_body()
    current = data.get("current_password")
    if not isinstance(current, str) or not verify_password(g.user["password_hash"], current):
        raise ApiError(400, "Current password is incorrect.", {"current_password": "Incorrect password."})
    new = v.password(data, "new_password", "New password")
    if new == current:
        raise ApiError(400, "New password must differ from the current password.",
                       {"new_password": "Must differ from current password."})
    db = get_db()
    with transaction(db):
        db.execute("UPDATE users SET password_hash = ? WHERE id = ?", (hash_password(new), g.user["id"]))
    return ok(message="Password changed.")


# ------------------------------------------------------------------ user directory
@bp.get("/guides")
@login_required()
def list_guides():
    db = get_db()
    rows = db.execute(
        "SELECT u.id, u.name, u.department, u.max_groups,"
        " (SELECT COUNT(*) FROM proposals p WHERE p.assigned_guide_id = u.id AND p.status = 'Approved') AS load"
        " FROM users u WHERE u.role = 'guide' AND u.is_active = 1 ORDER BY u.name"
    ).fetchall()
    return ok(guides=rows_list(rows))


@bp.get("/users")
@login_required("admin")
def list_users():
    rows = get_db().execute(
        "SELECT id, name, email, identifier, role, department, contact, max_groups, is_active, created_at"
        " FROM users ORDER BY role, name"
    ).fetchall()
    return ok(users=rows_list(rows))


@bp.patch("/users/<int:user_id>")
@login_required("admin")
def update_user(user_id):
    data = json_body()
    db = get_db()
    target = db.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    if target is None:
        raise ApiError(404, "User not found.")
    is_active = target["is_active"]
    max_groups = target["max_groups"]
    if "is_active" in data:
        is_active = 1 if v.boolean(data, "is_active") else 0
        if target["id"] == g.user["id"] and not is_active:
            raise ApiError(409, "You cannot deactivate your own account.")
    if "max_groups" in data:
        if target["role"] != "guide":
            raise ApiError(400, "Work-load quota applies to guides only.", {"max_groups": "Guides only."})
        max_groups = v.integer(data, "max_groups", "Guide quota", 1, 20)
    with transaction(db):
        db.execute("UPDATE users SET is_active = ?, max_groups = ? WHERE id = ?", (is_active, max_groups, user_id))
    row = db.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    return ok(user=public_user(row))
