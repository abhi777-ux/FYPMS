"""FR-6 Final Report Evaluation: configurable rubrics (extra), internal/external scoring and weighted grade."""
from flask import Blueprint, current_app, g

from .. import clock, validators as v
from ..db import get_db, transaction
from ..security import login_required
from ..utils import ApiError, json_body, log_event, notify_many, ok, rows_list
from .proposals import get_proposal_or_404, require_view

bp = Blueprint("evaluation", __name__, url_prefix="/api")


# ------------------------------------------------------------------ rubrics
def rubric_total(db, exclude=None):
    sql, params = "SELECT COALESCE(SUM(weightage), 0) FROM rubrics", ()
    if exclude:
        sql += " WHERE id <> ?"
        params = (exclude,)
    return db.execute(sql, params).fetchone()[0]


def _rubric_fields(data):
    return (v.text(data, "name", "Rubric name", 2, 80),
            v.number(data, "max_marks", "Maximum marks", 0.5, 100),
            v.number(data, "weightage", "Weightage (%)", 0.5, 100))


def _no_evaluations(db):
    if db.execute("SELECT 1 FROM evaluations").fetchone():
        raise ApiError(409, "Rubrics are locked because evaluations already exist.")


@bp.get("/rubrics")
@login_required()
def list_rubrics():
    db = get_db()
    return ok(rubrics=rows_list(db.execute("SELECT * FROM rubrics ORDER BY id")), total_weightage=rubric_total(db))


@bp.post("/rubrics")
@login_required("admin")
def create_rubric():
    name, max_marks, weight = _rubric_fields(json_body())
    db = get_db()
    _no_evaluations(db)
    if db.execute("SELECT 1 FROM rubrics WHERE name = ?", (name,)).fetchone():
        raise ApiError(409, "A rubric with this name already exists.", {"name": "Duplicate name."})
    if rubric_total(db) + weight > 100.0001:
        raise ApiError(400, "Total weightage cannot exceed 100%.", {"weightage": "Total would exceed 100%."})
    with transaction(db):
        cur = db.execute("INSERT INTO rubrics (name, max_marks, weightage) VALUES (?, ?, ?)", (name, max_marks, weight))
    return ok(201, rubric=dict(db.execute("SELECT * FROM rubrics WHERE id = ?", (cur.lastrowid,)).fetchone()),
              total_weightage=rubric_total(db))


@bp.put("/rubrics/<int:rid>")
@login_required("admin")
def update_rubric(rid):
    db = get_db()
    if db.execute("SELECT 1 FROM rubrics WHERE id = ?", (rid,)).fetchone() is None:
        raise ApiError(404, "Rubric not found.")
    _no_evaluations(db)
    name, max_marks, weight = _rubric_fields(json_body())
    if db.execute("SELECT 1 FROM rubrics WHERE name = ? AND id <> ?", (name, rid)).fetchone():
        raise ApiError(409, "A rubric with this name already exists.", {"name": "Duplicate name."})
    if rubric_total(db, rid) + weight > 100.0001:
        raise ApiError(400, "Total weightage cannot exceed 100%.", {"weightage": "Total would exceed 100%."})
    with transaction(db):
        db.execute("UPDATE rubrics SET name = ?, max_marks = ?, weightage = ? WHERE id = ?", (name, max_marks, weight, rid))
    return ok(rubric=dict(db.execute("SELECT * FROM rubrics WHERE id = ?", (rid,)).fetchone()), total_weightage=rubric_total(db))


@bp.delete("/rubrics/<int:rid>")
@login_required("admin")
def delete_rubric(rid):
    db = get_db()
    if db.execute("SELECT 1 FROM rubrics WHERE id = ?", (rid,)).fetchone() is None:
        raise ApiError(404, "Rubric not found.")
    _no_evaluations(db)
    with transaction(db):
        db.execute("DELETE FROM rubrics WHERE id = ?", (rid,))
    return ok(message="Rubric deleted.", total_weightage=rubric_total(db))


# ------------------------------------------------------------------ evaluation
def grade_for(percent: float) -> str:
    for minimum, letter in current_app.config["GRADE_BANDS"]:
        if percent >= minimum:
            return letter
    return "F"


def milestones_pending(db, pid):
    pending = []
    for m in db.execute("SELECT id, name FROM milestones ORDER BY phase_order, id").fetchall():
        last = db.execute("SELECT status FROM progress_reports WHERE proposal_id = ? AND milestone_id = ?"
                          " ORDER BY id DESC LIMIT 1", (pid, m["id"])).fetchone()
        if last is None or last["status"] != "Approved":
            pending.append(m["name"])
    return pending


def evaluation_percent(db, evaluation_id):
    rows = db.execute(
        "SELECT s.marks, r.max_marks, r.weightage FROM evaluation_scores s JOIN rubrics r ON r.id = s.rubric_id"
        " WHERE s.evaluation_id = ?", (evaluation_id,)).fetchall()
    return round(sum(r["marks"] / r["max_marks"] * r["weightage"] for r in rows), 2)


def recompute_grade(db, pid):
    evs = db.execute("SELECT id, evaluator_type FROM evaluations WHERE proposal_id = ?", (pid,)).fetchall()
    internal = [evaluation_percent(db, e["id"]) for e in evs if e["evaluator_type"] == "Internal"]
    external = [evaluation_percent(db, e["id"]) for e in evs if e["evaluator_type"] == "External"]
    if not internal or not external:
        return None
    cfg = current_app.config
    i_pct = sum(internal) / len(internal)
    e_pct = sum(external) / len(external)
    final = round(cfg["INTERNAL_WEIGHT"] * i_pct + cfg["EXTERNAL_WEIGHT"] * e_pct, 2)
    db.execute(
        "INSERT INTO grade_reports (proposal_id, internal_percent, external_percent, final_percent, grade, generated_at)"
        " VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(proposal_id) DO UPDATE SET internal_percent = excluded.internal_percent,"
        " external_percent = excluded.external_percent, final_percent = excluded.final_percent,"
        " grade = excluded.grade, generated_at = excluded.generated_at",
        (pid, round(i_pct, 2), round(e_pct, 2), final, grade_for(final), clock.now_iso()))
    return final


@bp.post("/proposals/<int:pid>/evaluate")
@login_required("guide", "examiner")
def evaluate(pid):
    db = get_db()
    user = g.user
    p = get_proposal_or_404(db, pid)                                              # 404
    if user["role"] == "guide" and p["assigned_guide_id"] != user["id"]:           # 403
        raise ApiError(403, "Only the assigned guide can submit the internal evaluation.")
    if p["status"] != "Approved" or db.execute("SELECT 1 FROM final_reports WHERE proposal_id = ?", (pid,)).fetchone() is None:
        raise ApiError(409, "The final report has not been submitted yet.")        # 409 state checks
    pending = milestones_pending(db, pid)
    if pending:
        raise ApiError(409, "Pending milestone approvals: " + ", ".join(pending) + ".")
    rubrics = db.execute("SELECT * FROM rubrics ORDER BY id").fetchall()
    if not rubrics or abs(rubric_total(db) - 100) > 0.01:
        raise ApiError(409, "Evaluation rubrics are not configured (total weightage must be 100%).")
    if db.execute("SELECT 1 FROM evaluations WHERE proposal_id = ? AND evaluator_id = ?", (pid, user["id"])).fetchone():
        raise ApiError(409, "You have already evaluated this project.")
    data = json_body()                                                            # 400 validation
    scores = data.get("scores")
    if not isinstance(scores, list) or not scores:
        raise ApiError(400, "Scores are required for every rubric.", {"scores": "Required."})
    given = {}
    for item in scores:
        if not isinstance(item, dict):
            raise ApiError(400, "Invalid score input.", {"scores": "Invalid format."})
        rid = v.integer(item, "rubric_id", "Rubric", 1)
        if rid in given:
            raise ApiError(400, "Invalid score input: duplicate rubric.", {"scores": "Duplicate rubric."})
        given[rid] = item
    valid = {r["id"]: r for r in rubrics}
    if set(given) != set(valid):
        raise ApiError(400, "Invalid score input: every rubric must be scored exactly once.", {"scores": "Score all rubrics."})
    cleaned = {}
    for rid, item in given.items():
        r = valid[rid]
        cleaned[rid] = v.number(item, "marks", f"Marks for {r['name']}", 0, r["max_marks"])
    remarks = v.text(data, "remarks", "Remarks", 1, 1000, required=False)
    etype = "Internal" if user["role"] == "guide" else "External"
    with transaction(db):
        cur = db.execute("INSERT INTO evaluations (proposal_id, evaluator_id, evaluator_type, remarks, submitted_at)"
                         " VALUES (?, ?, ?, ?, ?)", (pid, user["id"], etype, remarks or None, clock.now_iso()))
        for rid, marks in cleaned.items():
            db.execute("INSERT INTO evaluation_scores (evaluation_id, rubric_id, marks) VALUES (?, ?, ?)", (cur.lastrowid, rid, marks))
        log_event(db, pid, user["id"], f"{etype} evaluation submitted")
        final = recompute_grade(db, pid)
        if final is not None:
            members = [r["user_id"] for r in db.execute("SELECT user_id FROM team_members WHERE proposal_id = ?", (pid,))]
            notify_many(db, members, f"{p['code']}: final grade published.", f"#/proposals/{pid}")
    grade = db.execute("SELECT * FROM grade_reports WHERE proposal_id = ?", (pid,)).fetchone()
    return ok(201, evaluation_id=cur.lastrowid, percent=evaluation_percent(db, cur.lastrowid),
              grade=dict(grade) if grade else None, message=f"{etype} evaluation submitted.")


@bp.get("/proposals/<int:pid>/evaluations")
@login_required("guide", "examiner", "admin")
def list_evaluations(pid):
    db = get_db()
    p = get_proposal_or_404(db, pid)
    require_view(db, g.user, p)
    sql = ("SELECT e.*, u.name AS evaluator FROM evaluations e JOIN users u ON u.id = e.evaluator_id"
           " WHERE e.proposal_id = ?")
    params = [pid]
    if g.user["role"] == "examiner":
        sql += " AND e.evaluator_id = ?"
        params.append(g.user["id"])
    out = []
    for e in db.execute(sql + " ORDER BY e.id", params).fetchall():
        scores = rows_list(db.execute(
            "SELECT r.name, r.max_marks, r.weightage, s.marks FROM evaluation_scores s JOIN rubrics r ON r.id = s.rubric_id"
            " WHERE s.evaluation_id = ? ORDER BY r.id", (e["id"],)))
        out.append({"id": e["id"], "evaluator": e["evaluator"], "type": e["evaluator_type"], "remarks": e["remarks"],
                    "submitted_at": e["submitted_at"], "percent": evaluation_percent(db, e["id"]), "scores": scores})
    return ok(evaluations=out)


@bp.get("/proposals/<int:pid>/evaluation-status")
@login_required()
def evaluation_status(pid):
    """Tells the UI whether the current user can evaluate and what is blocking."""
    db = get_db()
    p = get_proposal_or_404(db, pid)
    require_view(db, g.user, p)
    mine = db.execute("SELECT 1 FROM evaluations WHERE proposal_id = ? AND evaluator_id = ?", (pid, g.user["id"])).fetchone()
    return ok(final_submitted=db.execute("SELECT 1 FROM final_reports WHERE proposal_id = ?", (pid,)).fetchone() is not None,
              pending_milestones=milestones_pending(db, pid), already_evaluated=mine is not None,
              rubrics_ready=abs(rubric_total(db) - 100) <= 0.01)


@bp.get("/proposals/<int:pid>/grade")
@login_required()
def get_grade(pid):
    db = get_db()
    p = get_proposal_or_404(db, pid)
    require_view(db, g.user, p)
    row = db.execute("SELECT * FROM grade_reports WHERE proposal_id = ?", (pid,)).fetchone()
    return ok(grade=dict(row) if row else None)
