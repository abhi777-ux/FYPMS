"""FR-3 Project Proposal Submission and FR-4 Proposal Review & Allocation (+ similarity score, notifications)."""
import re
import sqlite3

from flask import Blueprint, current_app, g, request

from .. import clock, validators as v
from ..db import get_db, transaction
from ..security import login_required, remove_stored, save_upload, send_stored
from ..similarity import most_similar
from ..utils import ApiError, form_or_json, json_body, log_event, notify, notify_many, ok, rows_list

bp = Blueprint("proposals", __name__, url_prefix="/api")

ACTIVE = ("Pending", "Approved")


# ------------------------------------------------------------------ shared helpers (used by other blueprints)
def get_proposal_or_404(db, proposal_id):
    row = db.execute("SELECT * FROM proposals WHERE id = ?", (proposal_id,)).fetchone()
    if row is None:
        raise ApiError(404, "Proposal ID not found.")
    return row


def is_member(db, proposal_id, user_id):
    return db.execute("SELECT 1 FROM team_members WHERE proposal_id = ? AND user_id = ?",
                      (proposal_id, user_id)).fetchone() is not None


def can_view(db, user, p):
    role = user["role"]
    if role == "admin":
        return True
    if role == "student":
        return is_member(db, p["id"], user["id"])
    if role == "guide":
        return p["assigned_guide_id"] == user["id"] or (p["status"] == "Pending" and p["preferred_guide_id"] in (user["id"], None))
    if role == "examiner":
        return db.execute("SELECT 1 FROM final_reports WHERE proposal_id = ?", (p["id"],)).fetchone() is not None
    return False


def require_view(db, user, p):
    if not can_view(db, user, p):
        raise ApiError(403, "You do not have access to this proposal.")


def guide_load(db, guide_id, exclude_proposal=None):
    sql = "SELECT COUNT(*) FROM proposals WHERE assigned_guide_id = ? AND status = 'Approved'"
    params = [guide_id]
    if exclude_proposal:
        sql += " AND id <> ?"
        params.append(exclude_proposal)
    return db.execute(sql, params).fetchone()[0]


def title_key(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", title.lower()).strip()


def serialize(db, p, viewer):
    d = {k: p[k] for k in ("id", "code", "team_name", "title", "domain", "abstract", "document_name", "status",
                           "remarks", "reviewed_at", "submitted_at", "preferred_guide_id", "assigned_guide_id",
                           "similarity_score")}
    names = {r["id"]: r["name"] for r in db.execute("SELECT id, name FROM users").fetchall()}
    d["leader"] = names.get(p["leader_id"])
    d["preferred_guide"] = names.get(p["preferred_guide_id"])
    d["assigned_guide"] = names.get(p["assigned_guide_id"])
    d["members"] = rows_list(db.execute(
        "SELECT u.id, u.name, u.identifier FROM team_members t JOIN users u ON u.id = t.user_id"
        " WHERE t.proposal_id = ? ORDER BY u.name", (p["id"],)))
    d["similarity_alert"] = p["similarity_score"] >= current_app.config["SIMILARITY_ALERT_THRESHOLD"]
    if viewer["role"] in ("guide", "admin") and p["similar_to_id"]:
        other = db.execute("SELECT code, title FROM proposals WHERE id = ?", (p["similar_to_id"],)).fetchone()
        if other:
            d["similar_to"] = {"code": other["code"], "title": other["title"]}
    d["has_final_report"] = db.execute("SELECT 1 FROM final_reports WHERE proposal_id = ?", (p["id"],)).fetchone() is not None
    return d


def check_quota(db, guide, proposal_id=None):
    if guide_load(db, guide["id"], proposal_id) >= guide["max_groups"]:
        raise ApiError(409, f"Guide work-load quota exceeded ({guide['max_groups']} groups).",
                       {"assigned_guide_id": "Guide quota exceeded."})


def active_guide_or_400(db, guide_id, field):
    guide = db.execute("SELECT * FROM users WHERE id = ? AND role = 'guide' AND is_active = 1", (guide_id,)).fetchone()
    if guide is None:
        raise ApiError(400, "Selected guide does not exist or is inactive.", {field: "Invalid guide."})
    return guide


# ------------------------------------------------------------------ FR-3 submit
@bp.post("/proposals")
@login_required("student")
def submit_proposal():
    data = form_or_json()
    team_name = v.text(data, "team_name", "Group / team name", 2, 60)
    title = v.text(data, "title", "Project title", 5, 150)
    domain = v.text(data, "domain", "Domain", 2, 60)
    abstract = v.text(data, "abstract", "Synopsis / abstract", 30, 3000)
    guide_id = v.integer(data, "preferred_guide_id", "Preferred guide", 1, required=False)
    raw_members = data.get("members", "")
    if isinstance(raw_members, list):
        rolls = [str(x).strip() for x in raw_members]
    else:
        rolls = [x.strip() for x in str(raw_members).replace("\n", ",").split(",")]
    rolls = [r for r in rolls if r]

    db = get_db()
    leader = g.user
    if guide_id is not None:
        active_guide_or_400(db, guide_id, "preferred_guide_id")

    # team: leader + roll numbers
    team = {leader["id"]: leader}
    missing = []
    for roll in rolls:
        row = db.execute("SELECT * FROM users WHERE identifier = ? AND role = 'student' AND is_active = 1", (roll,)).fetchone()
        if row is None:
            missing.append(roll)
        else:
            team[row["id"]] = row
    if missing:
        raise ApiError(400, f"Team member(s) not registered as students: {', '.join(missing)}.", {"members": "Unknown roll number."})
    cfg = current_app.config
    if len(team) > cfg["TEAM_MAX_SIZE"]:
        raise ApiError(400, f"A team can have at most {cfg['TEAM_MAX_SIZE']} members.", {"members": "Too many members."})
    for uid, row in team.items():
        busy = db.execute(
            "SELECT p.code FROM proposals p JOIN team_members t ON t.proposal_id = p.id"
            " WHERE t.user_id = ? AND p.status IN ('Pending', 'Approved')", (uid,)).fetchone()
        if busy:
            raise ApiError(409, f"{row['name']} ({row['identifier']}) already belongs to active proposal {busy['code']}.")

    key = title_key(title)
    if db.execute("SELECT 1 FROM proposals WHERE title_key = ?", (key,)).fetchone():
        raise ApiError(409, "A proposal with this project title already exists.", {"title": "Duplicate project title."})

    path, original = save_upload("document", cfg["PROPOSAL_EXTENSIONS"], "proposals")
    others = db.execute("SELECT id, title, abstract FROM proposals").fetchall()
    score, similar_id = most_similar(title, abstract, [(o["id"], o["title"], o["abstract"]) for o in others])
    try:
        with transaction(db):
            cur = db.execute(
                "INSERT INTO proposals (team_name, title, title_key, domain, abstract, document_path, document_name,"
                " leader_id, preferred_guide_id, similarity_score, similar_to_id, submitted_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (team_name, title, key, domain, abstract, path, original, leader["id"], guide_id, score,
                 similar_id if score > 0 else None, clock.now_iso()))
            pid = cur.lastrowid
            code = f"PRP-{clock.today().year}-{pid:04d}"
            db.execute("UPDATE proposals SET code = ? WHERE id = ?", (code, pid))
            for uid in team:
                db.execute("INSERT INTO team_members (proposal_id, user_id) VALUES (?, ?)", (pid, uid))
            log_event(db, pid, leader["id"], "Proposal submitted", code)
            admins = [r["id"] for r in db.execute("SELECT id FROM users WHERE role = 'admin' AND is_active = 1")]
            notify_many(db, admins + ([guide_id] if guide_id else []),
                        f"New proposal {code}: {title}", f"#/proposals/{pid}")
            notify_many(db, [u for u in team if u != leader["id"]],
                        f"You were added to proposal {code}: {title}", f"#/proposals/{pid}")
    except sqlite3.IntegrityError:
        remove_stored(path)
        raise ApiError(409, "A proposal with this project title already exists.", {"title": "Duplicate project title."})
    except Exception:
        remove_stored(path)
        raise
    row = get_proposal_or_404(db, pid)
    return ok(201, proposal=serialize(db, row, g.user), proposal_id=code,
              message=f"Proposal submitted. Your Proposal ID is {code}.")


# ------------------------------------------------------------------ list / detail / download
@bp.get("/proposals")
@login_required()
def list_proposals():
    db = get_db()
    user = g.user
    status = request.args.get("status")
    where, params = [], []
    if user["role"] == "student":
        where.append("p.id IN (SELECT proposal_id FROM team_members WHERE user_id = ?)")
        params.append(user["id"])
    elif user["role"] == "guide":
        where.append("(p.assigned_guide_id = ? OR (p.status = 'Pending' AND (p.preferred_guide_id = ? OR p.preferred_guide_id IS NULL)))")
        params += [user["id"], user["id"]]
    elif user["role"] == "examiner":
        where.append("p.id IN (SELECT proposal_id FROM final_reports)")
    if status:
        if status not in ("Pending", "Approved", "Rejected"):
            raise ApiError(400, "Invalid status filter.")
        where.append("p.status = ?")
        params.append(status)
    sql = "SELECT p.* FROM proposals p" + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY p.id DESC"
    rows = db.execute(sql, params).fetchall()
    return ok(proposals=[serialize(db, r, user) for r in rows])


@bp.get("/proposals/<int:pid>")
@login_required()
def proposal_detail(pid):
    db = get_db()
    p = get_proposal_or_404(db, pid)
    require_view(db, g.user, p)
    return ok(proposal=serialize(db, p, g.user))


@bp.get("/proposals/<int:pid>/document")
@login_required()
def download_proposal(pid):
    db = get_db()
    p = get_proposal_or_404(db, pid)
    require_view(db, g.user, p)
    return send_stored(p["document_path"], p["document_name"])


@bp.get("/proposals/<int:pid>/log")
@login_required()
def proposal_log(pid):
    db = get_db()
    p = get_proposal_or_404(db, pid)
    require_view(db, g.user, p)
    rows = db.execute(
        "SELECT l.event, l.detail, l.created_at, u.name AS actor FROM progress_log l"
        " LEFT JOIN users u ON u.id = l.actor_id WHERE l.proposal_id = ? ORDER BY l.id DESC", (pid,)).fetchall()
    return ok(log=rows_list(rows))


# ------------------------------------------------------------------ FR-4 review & allocation
@bp.post("/proposals/<int:pid>/review")
@login_required("guide", "admin")
def review_proposal(pid):
    data = json_body()
    db = get_db()
    p = get_proposal_or_404(db, pid)
    user = g.user
    if user["role"] == "guide" and p["preferred_guide_id"] not in (None, user["id"]):
        raise ApiError(403, "This proposal is addressed to another guide.")
    if p["status"] != "Pending":
        raise ApiError(409, f"Proposal has already been {p['status'].lower()}.")
    status = v.choice(data, "status", "Approval status", ["Approved", "Rejected"])
    remarks = v.text(data, "remarks", "Remarks", 1, 1000, required=(status == "Rejected"))
    guide_id = v.integer(data, "assigned_guide_id", "Assigned guide", 1, required=False)
    assigned = None
    if status == "Approved":
        if guide_id is None:
            guide_id = p["preferred_guide_id"] or (user["id"] if user["role"] == "guide" else None)
        if guide_id is None:
            raise ApiError(400, "Assigned Guide ID is required to approve a proposal.", {"assigned_guide_id": "Required."})
        assigned = active_guide_or_400(db, guide_id, "assigned_guide_id")
    with transaction(db):
        if assigned is not None:
            check_quota(db, assigned)
        db.execute(
            "UPDATE proposals SET status = ?, remarks = ?, assigned_guide_id = ?, reviewed_by = ?, reviewed_at = ? WHERE id = ?",
            (status, remarks or None, assigned["id"] if assigned else None, user["id"], clock.now_iso(), pid))
        members = [r["user_id"] for r in db.execute("SELECT user_id FROM team_members WHERE proposal_id = ?", (pid,))]
        if status == "Approved":
            log_event(db, pid, user["id"], "Proposal approved", f"Guide: {assigned['name']}")
            notify_many(db, members, f"Proposal {p['code']} approved. Guide: {assigned['name']}.", f"#/proposals/{pid}")
            notify(db, assigned["id"], f"You have been assigned proposal {p['code']}: {p['title']}", f"#/proposals/{pid}")
        else:
            log_event(db, pid, user["id"], "Proposal rejected", remarks)
            notify_many(db, members, f"Proposal {p['code']} was rejected. Remarks: {remarks}", f"#/proposals/{pid}")
    return ok(proposal=serialize(db, get_proposal_or_404(db, pid), user), message=f"Proposal {status.lower()}.")


@bp.post("/proposals/<int:pid>/assign")
@login_required("admin")
def reassign_guide(pid):
    data = json_body()
    db = get_db()
    p = get_proposal_or_404(db, pid)
    if p["status"] != "Approved":
        raise ApiError(409, "Only approved proposals can be (re)assigned a guide.")
    guide_id = v.integer(data, "assigned_guide_id", "Assigned guide", 1)
    guide = active_guide_or_400(db, guide_id, "assigned_guide_id")
    if guide["id"] == p["assigned_guide_id"]:
        raise ApiError(409, "This guide is already assigned to the proposal.")
    with transaction(db):
        check_quota(db, guide, pid)
        db.execute("UPDATE proposals SET assigned_guide_id = ? WHERE id = ?", (guide["id"], pid))
        log_event(db, pid, g.user["id"], "Guide reassigned", guide["name"])
        members = [r["user_id"] for r in db.execute("SELECT user_id FROM team_members WHERE proposal_id = ?", (pid,))]
        notify_many(db, members, f"Guide for {p['code']} changed to {guide['name']}.", f"#/proposals/{pid}")
        notify(db, guide["id"], f"You have been assigned proposal {p['code']}: {p['title']}", f"#/proposals/{pid}")
    return ok(proposal=serialize(db, get_proposal_or_404(db, pid), g.user), message="Guide reassigned.")
