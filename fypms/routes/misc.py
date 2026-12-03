"""Notifications and role-based dashboard."""
from flask import Blueprint, g, request

from ..db import get_db, transaction
from ..security import login_required
from ..utils import ApiError, ok, rows_list

bp = Blueprint("misc", __name__, url_prefix="/api")


@bp.get("/notifications")
@login_required()
def list_notifications():
    db = get_db()
    rows = db.execute("SELECT * FROM notifications WHERE user_id = ? ORDER BY id DESC LIMIT 100", (g.user["id"],)).fetchall()
    unread = db.execute("SELECT COUNT(*) FROM notifications WHERE user_id = ? AND is_read = 0", (g.user["id"],)).fetchone()[0]
    return ok(notifications=rows_list(rows), unread=unread)


@bp.post("/notifications/<int:nid>/read")
@login_required()
def mark_read(nid):
    db = get_db()
    row = db.execute("SELECT user_id FROM notifications WHERE id = ?", (nid,)).fetchone()
    if row is None or row["user_id"] != g.user["id"]:
        raise ApiError(404, "Notification not found.")
    with transaction(db):
        db.execute("UPDATE notifications SET is_read = 1 WHERE id = ?", (nid,))
    return ok()


@bp.post("/notifications/read-all")
@login_required()
def mark_all_read():
    db = get_db()
    with transaction(db):
        db.execute("UPDATE notifications SET is_read = 1 WHERE user_id = ?", (g.user["id"],))
    return ok()


def _count(db, sql, params=()):
    return db.execute(sql, params).fetchone()[0]


@bp.get("/dashboard")
@login_required()
def dashboard():
    db, u = get_db(), g.user
    stats = {}
    if u["role"] == "admin":
        stats = {
            "Users": _count(db, "SELECT COUNT(*) FROM users"),
            "Proposals": _count(db, "SELECT COUNT(*) FROM proposals"),
            "Pending review": _count(db, "SELECT COUNT(*) FROM proposals WHERE status = 'Pending'"),
            "Approved": _count(db, "SELECT COUNT(*) FROM proposals WHERE status = 'Approved'"),
            "Rejected": _count(db, "SELECT COUNT(*) FROM proposals WHERE status = 'Rejected'"),
            "Final reports": _count(db, "SELECT COUNT(*) FROM final_reports"),
            "Grades published": _count(db, "SELECT COUNT(*) FROM grade_reports"),
        }
    elif u["role"] == "guide":
        stats = {
            "My groups": _count(db, "SELECT COUNT(*) FROM proposals WHERE assigned_guide_id = ? AND status = 'Approved'", (u["id"],)),
            "Quota": u["max_groups"],
            "Proposals to review": _count(db, "SELECT COUNT(*) FROM proposals WHERE status = 'Pending' AND (preferred_guide_id = ? OR preferred_guide_id IS NULL)", (u["id"],)),
            "Reports to evaluate": _count(db, "SELECT COUNT(*) FROM progress_reports r JOIN proposals p ON p.id = r.proposal_id WHERE p.assigned_guide_id = ? AND r.status = 'Submitted'", (u["id"],)),
        }
    elif u["role"] == "examiner":
        stats = {
            "Projects ready": _count(db, "SELECT COUNT(*) FROM final_reports"),
            "Evaluated by me": _count(db, "SELECT COUNT(*) FROM evaluations WHERE evaluator_id = ?", (u["id"],)),
        }
    else:
        row = db.execute("SELECT p.* FROM proposals p JOIN team_members t ON t.proposal_id = p.id WHERE t.user_id = ?"
                         " ORDER BY p.id DESC LIMIT 1", (u["id"],)).fetchone()
        stats = {"Proposal": row["code"] if row else "None yet", "Status": row["status"] if row else "-"}
    unread = _count(db, "SELECT COUNT(*) FROM notifications WHERE user_id = ? AND is_read = 0", (u["id"],))
    return ok(stats=stats, unread=unread)
