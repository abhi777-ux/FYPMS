"""FR-5 Milestone & Progress Tracking (admin-defined milestones with deadlines, weekly reports, guide review)
and the submission half of FR-6 (final thesis + plagiarism report)."""
from flask import Blueprint, current_app, g

from .. import clock, validators as v
from ..db import get_db, transaction
from ..security import login_required, remove_stored, save_upload, send_stored
from ..utils import ApiError, form_or_json, json_body, log_event, notify, notify_many, ok, rows_list
from .proposals import get_proposal_or_404, is_member, require_view, serialize

bp = Blueprint("milestones", __name__, url_prefix="/api")


# ------------------------------------------------------------------ milestone definitions (admin)
def _milestone_fields(data):
    return (
        v.text(data, "name", "Milestone name", 2, 80),
        v.text(data, "description", "Description", 1, 500, required=False),
        v.integer(data, "phase_order", "Phase order", 1, 50),
        v.iso_date(data, "due_date", "Due date"),
        v.number(data, "max_marks", "Maximum marks", 0.5, 100),
        1 if v.boolean(data, "allow_late", False) else 0,
    )


@bp.get("/milestones")
@login_required()
def list_milestones():
    rows = get_db().execute("SELECT * FROM milestones ORDER BY phase_order, due_date, id").fetchall()
    today = clock.today().isoformat()
    out = rows_list(rows)
    for m in out:
        m["overdue"] = m["due_date"] < today
    return ok(milestones=out)


@bp.post("/milestones")
@login_required("admin")
def create_milestone():
    fields = _milestone_fields(json_body())
    db = get_db()
    if db.execute("SELECT 1 FROM milestones WHERE name = ?", (fields[0],)).fetchone():
        raise ApiError(409, "A milestone with this name already exists.", {"name": "Duplicate name."})
    with transaction(db):
        cur = db.execute(
            "INSERT INTO milestones (name, description, phase_order, due_date, max_marks, allow_late, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)", fields + (clock.now_iso(),))
    return ok(201, milestone=dict(db.execute("SELECT * FROM milestones WHERE id = ?", (cur.lastrowid,)).fetchone()))


@bp.put("/milestones/<int:mid>")
@login_required("admin")
def update_milestone(mid):
    db = get_db()
    if db.execute("SELECT 1 FROM milestones WHERE id = ?", (mid,)).fetchone() is None:
        raise ApiError(404, "Milestone not found.")
    fields = _milestone_fields(json_body())
    if db.execute("SELECT 1 FROM milestones WHERE name = ? AND id <> ?", (fields[0], mid)).fetchone():
        raise ApiError(409, "A milestone with this name already exists.", {"name": "Duplicate name."})
    with transaction(db):
        db.execute("UPDATE milestones SET name=?, description=?, phase_order=?, due_date=?, max_marks=?, allow_late=?"
                   " WHERE id=?", fields + (mid,))
    return ok(milestone=dict(db.execute("SELECT * FROM milestones WHERE id = ?", (mid,)).fetchone()))


@bp.delete("/milestones/<int:mid>")
@login_required("admin")
def delete_milestone(mid):
    db = get_db()
    if db.execute("SELECT 1 FROM milestones WHERE id = ?", (mid,)).fetchone() is None:
        raise ApiError(404, "Milestone not found.")
    if db.execute("SELECT 1 FROM progress_reports WHERE milestone_id = ?", (mid,)).fetchone():
        raise ApiError(409, "Milestone already has submissions and cannot be deleted.")
    with transaction(db):
        db.execute("DELETE FROM milestones WHERE id = ?", (mid,))
    return ok(message="Milestone deleted.")


# ------------------------------------------------------------------ progress reports
def serialize_report(db, r):
    d = {k: r[k] for k in ("id", "proposal_id", "milestone_id", "file_name", "source_link", "notes", "submitted_at",
                           "is_late", "status", "guide_remarks", "marks", "reviewed_at")}
    d["submitted_by"] = db.execute("SELECT name FROM users WHERE id = ?", (r["submitted_by"],)).fetchone()["name"]
    d["milestone"] = db.execute("SELECT name, max_marks FROM milestones WHERE id = ?", (r["milestone_id"],)).fetchone()["name"]
    d["max_marks"] = db.execute("SELECT max_marks FROM milestones WHERE id = ?", (r["milestone_id"],)).fetchone()["max_marks"]
    return d


@bp.post("/proposals/<int:pid>/reports")
@login_required("student")
def submit_report(pid):
    db = get_db()
    p = get_proposal_or_404(db, pid)
    if not is_member(db, pid, g.user["id"]):
        raise ApiError(403, "Only team members can submit reports for this project.")
    if p["status"] != "Approved":
        raise ApiError(409, "Reports can be submitted only for approved projects.")
    data = form_or_json()
    mid = v.integer(data, "milestone_id", "Phase / Milestone", 1)
    ms = db.execute("SELECT * FROM milestones WHERE id = ?", (mid,)).fetchone()
    if ms is None:
        raise ApiError(404, "Milestone not found.", {"milestone_id": "Unknown milestone."})
    notes = v.text(data, "notes", "Notes", 1, 1000, required=False)
    link = v.url_optional(data, "source_link", "Source-code link")
    today = clock.today().isoformat()
    late = today > ms["due_date"]
    if late and not ms["allow_late"]:
        raise ApiError(409, f"Submission deadline ({ms['due_date']}) for '{ms['name']}' has passed.")
    prev = db.execute("SELECT status FROM progress_reports WHERE proposal_id = ? AND milestone_id = ?"
                      " ORDER BY id DESC LIMIT 1", (pid, mid)).fetchone()
    if prev and prev["status"] == "Approved":
        raise ApiError(409, "This milestone has already been approved.")
    if prev and prev["status"] == "Submitted":
        raise ApiError(409, "A submission for this milestone is awaiting guide review.")
    path, original = save_upload("file", current_app.config["REPORT_EXTENSIONS"], "reports")
    try:
        with transaction(db):
            cur = db.execute(
                "INSERT INTO progress_reports (proposal_id, milestone_id, file_path, file_name, source_link, notes,"
                " submitted_by, submitted_at, is_late) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (pid, mid, path, original, link or None, notes or None, g.user["id"], clock.now_iso(), 1 if late else 0))
            log_event(db, pid, g.user["id"], "Report submitted", ms["name"] + (" (late)" if late else ""))
            notify(db, p["assigned_guide_id"], f"{p['code']}: new report for '{ms['name']}'" + (" (late)" if late else ""),
                   f"#/proposals/{pid}")
    except Exception:
        remove_stored(path)
        raise
    row = db.execute("SELECT * FROM progress_reports WHERE id = ?", (cur.lastrowid,)).fetchone()
    return ok(201, report=serialize_report(db, row), message="Report submitted." + (" Marked as late." if late else ""))


@bp.get("/proposals/<int:pid>/reports")
@login_required()
def list_reports(pid):
    db = get_db()
    p = get_proposal_or_404(db, pid)
    require_view(db, g.user, p)
    rows = db.execute("SELECT * FROM progress_reports WHERE proposal_id = ? ORDER BY id DESC", (pid,)).fetchall()
    return ok(reports=[serialize_report(db, r) for r in rows])


@bp.get("/proposals/<int:pid>/progress")
@login_required()
def progress_summary(pid):
    """Per-milestone status of the latest submission, used for the progress tracker."""
    db = get_db()
    p = get_proposal_or_404(db, pid)
    require_view(db, g.user, p)
    out = []
    for m in db.execute("SELECT * FROM milestones ORDER BY phase_order, due_date, id").fetchall():
        last = db.execute("SELECT * FROM progress_reports WHERE proposal_id = ? AND milestone_id = ?"
                          " ORDER BY id DESC LIMIT 1", (pid, m["id"])).fetchone()
        out.append({"milestone_id": m["id"], "name": m["name"], "due_date": m["due_date"], "max_marks": m["max_marks"],
                    "allow_late": m["allow_late"], "status": last["status"] if last else "Not submitted",
                    "marks": last["marks"] if last else None, "is_late": bool(last["is_late"]) if last else False})
    done = sum(1 for m in out if m["status"] == "Approved")
    return ok(progress=out, approved=done, total=len(out))


@bp.get("/reports/<int:rid>/file")
@login_required()
def download_report(rid):
    db = get_db()
    r = db.execute("SELECT * FROM progress_reports WHERE id = ?", (rid,)).fetchone()
    if r is None:
        raise ApiError(404, "Report not found.")
    require_view(db, g.user, get_proposal_or_404(db, r["proposal_id"]))
    return send_stored(r["file_path"], r["file_name"])


@bp.post("/reports/<int:rid>/review")
@login_required("guide")
def review_report(rid):
    db = get_db()
    r = db.execute("SELECT * FROM progress_reports WHERE id = ?", (rid,)).fetchone()
    if r is None:
        raise ApiError(404, "Report not found.")
    p = get_proposal_or_404(db, r["proposal_id"])
    if p["assigned_guide_id"] != g.user["id"]:
        raise ApiError(403, "Only the assigned guide can evaluate this report.")
    if r["status"] != "Submitted":
        raise ApiError(409, "This report has already been evaluated.")
    data = json_body()
    ms = db.execute("SELECT * FROM milestones WHERE id = ?", (r["milestone_id"],)).fetchone()
    status = v.choice(data, "status", "Decision", ["Approved", "Needs Revision"])
    remarks = v.text(data, "remarks", "Guide remarks", 1, 1000, required=(status == "Needs Revision"))
    marks = v.number(data, "marks", "Marks", 0, ms["max_marks"], required=(status == "Approved"))
    with transaction(db):
        db.execute("UPDATE progress_reports SET status=?, guide_remarks=?, marks=?, reviewed_by=?, reviewed_at=? WHERE id=?",
                   (status, remarks or None, marks, g.user["id"], clock.now_iso(), rid))
        log_event(db, p["id"], g.user["id"], f"Report {status.lower()}", ms["name"])
        members = [x["user_id"] for x in db.execute("SELECT user_id FROM team_members WHERE proposal_id = ?", (p["id"],))]
        notify_many(db, members, f"{p['code']}: '{ms['name']}' report {status.lower()}" +
                    (f" ({marks:g}/{ms['max_marks']:g})" if marks is not None else ""), f"#/proposals/{p['id']}")
    row = db.execute("SELECT * FROM progress_reports WHERE id = ?", (rid,)).fetchone()
    return ok(report=serialize_report(db, row))


# ------------------------------------------------------------------ final report submission (FR-6)
def serialize_final(f):
    return {"proposal_id": f["proposal_id"], "thesis_name": f["thesis_name"], "plagiarism_name": f["plagiarism_name"],
            "plagiarism_percent": f["plagiarism_percent"], "submitted_at": f["submitted_at"]}


@bp.post("/proposals/<int:pid>/final")
@login_required("student")
def submit_final(pid):
    db = get_db()
    p = get_proposal_or_404(db, pid)
    if not is_member(db, pid, g.user["id"]):
        raise ApiError(403, "Only team members can submit the final report.")
    if p["status"] != "Approved":
        raise ApiError(409, "Final report can be submitted only for approved projects.")
    if db.execute("SELECT 1 FROM final_reports WHERE proposal_id = ?", (pid,)).fetchone():
        raise ApiError(409, "Final report has already been submitted.")
    data = form_or_json()
    percent = v.number(data, "plagiarism_percent", "Plagiarism percentage", 0, 100, required=False)
    cfg = current_app.config
    thesis, thesis_name = save_upload("thesis", cfg["THESIS_EXTENSIONS"], "final")
    try:
        plag, plag_name = save_upload("plagiarism", cfg["THESIS_EXTENSIONS"], "final")
    except Exception:
        remove_stored(thesis)
        raise
    try:
        with transaction(db):
            db.execute(
                "INSERT INTO final_reports (proposal_id, thesis_path, thesis_name, plagiarism_path, plagiarism_name,"
                " plagiarism_percent, submitted_by, submitted_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (pid, thesis, thesis_name, plag, plag_name, percent, g.user["id"], clock.now_iso()))
            log_event(db, pid, g.user["id"], "Final report submitted", thesis_name)
            examiners = [r["id"] for r in db.execute("SELECT id FROM users WHERE role = 'examiner' AND is_active = 1")]
            notify_many(db, examiners + [p["assigned_guide_id"]], f"{p['code']}: final report submitted for evaluation.",
                        f"#/proposals/{pid}")
    except Exception:
        remove_stored(thesis)
        remove_stored(plag)
        raise
    return ok(201, final=serialize_final(db.execute("SELECT * FROM final_reports WHERE proposal_id = ?", (pid,)).fetchone()),
              message="Final report submitted.")


@bp.get("/proposals/<int:pid>/final")
@login_required()
def get_final(pid):
    db = get_db()
    p = get_proposal_or_404(db, pid)
    require_view(db, g.user, p)
    f = db.execute("SELECT * FROM final_reports WHERE proposal_id = ?", (pid,)).fetchone()
    return ok(final=serialize_final(f) if f else None)


@bp.get("/proposals/<int:pid>/final/<kind>")
@login_required()
def download_final(pid, kind):
    db = get_db()
    p = get_proposal_or_404(db, pid)
    require_view(db, g.user, p)
    f = db.execute("SELECT * FROM final_reports WHERE proposal_id = ?", (pid,)).fetchone()
    if f is None:
        raise ApiError(404, "Final report not submitted yet.")
    if kind == "thesis":
        return send_stored(f["thesis_path"], f["thesis_name"])
    if kind == "plagiarism":
        return send_stored(f["plagiarism_path"], f["plagiarism_name"])
    raise ApiError(404, "Unknown document.")
