"""Small shared helpers: API error type, JSON responses, notifications and the activity log."""
from flask import jsonify, request

from . import clock


class ApiError(Exception):
    """Raised anywhere in a request; converted to a JSON error response by the app."""

    def __init__(self, status: int, message: str, fields: dict = None):
        super().__init__(message)
        self.status = status
        self.message = message
        self.fields = fields or {}


def ok(status: int = 200, **data):
    payload = {"ok": True}
    payload.update(data)
    return jsonify(payload), status


def json_body() -> dict:
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise ApiError(400, "Request body must be a JSON object.")
    return data


def form_or_json() -> dict:
    """Accept multipart/form-data (file uploads) or JSON."""
    if request.is_json:
        return json_body()
    return {k: v for k, v in request.form.items()}


def row_dict(row):
    return dict(row) if row is not None else None


def rows_list(rows):
    return [dict(r) for r in rows]


def notify(db, user_id, message, link=None):
    db.execute(
        "INSERT INTO notifications (user_id, message, link, created_at) VALUES (?, ?, ?, ?)",
        (user_id, message, link, clock.now_iso()),
    )


def notify_many(db, user_ids, message, link=None):
    for uid in {u for u in user_ids if u}:
        notify(db, uid, message, link)


def log_event(db, proposal_id, actor_id, event, detail=""):
    db.execute(
        "INSERT INTO progress_log (proposal_id, actor_id, event, detail, created_at) VALUES (?, ?, ?, ?, ?)",
        (proposal_id, actor_id, event, detail, clock.now_iso()),
    )
