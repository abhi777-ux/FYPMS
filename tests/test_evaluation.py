"""FR-6 Final report evaluation: rubrics, internal/external scoring, weighted grade; notifications; dashboard."""
import pytest

from fypms import clock
from conftest import pdf


def ready_project(world, with_rubrics=True, approve_milestone=True, final=True):
    prop, student, guide, admin = world.approved_project()
    examiner = world.user("examiner")
    m = world.milestone(admin, max_marks=10)
    if with_rubrics:
        world.rubrics(admin)
    if approve_milestone:
        world.submit_report(student, prop["id"], m["id"])
        rid = student.get(f"/api/proposals/{prop['id']}/reports").get_json()["reports"][0]["id"]
        guide.post(f"/api/reports/{rid}/review", json={"status": "Approved", "marks": 9})
    if final:
        world.submit_final(student, prop["id"])
    return prop, student, guide, admin, examiner


def scores(api, a=20, b=10):
    rubrics = api.get("/api/rubrics").get_json()["rubrics"]
    vals = {"Implementation": a, "Documentation": b}
    return [{"rubric_id": r["id"], "marks": vals[r["name"]]} for r in rubrics]


# ------------------------------------------------------------------ rubrics
def test_rubric_crud_and_weight_total(world):
    """FR-6 | Admin configures rubrics; weightage total tracked | created, listed, total 100"""
    admin = world.user("admin")
    world.rubrics(admin)
    data = admin.get("/api/rubrics").get_json()
    assert len(data["rubrics"]) == 2 and data["total_weightage"] == 100


def test_rubric_total_cannot_exceed_100(world):
    """FR-6 | Total rubric weightage above 100% | 400"""
    admin = world.user("admin")
    world.rubrics(admin)
    assert admin.post("/api/rubrics", json={"name": "Extra", "max_marks": 5, "weightage": 1}).status_code == 400


@pytest.mark.parametrize("body", [{"name": "", "max_marks": 5, "weightage": 5}, {"name": "R", "max_marks": 0, "weightage": 5},
                                  {"name": "R", "max_marks": 5, "weightage": 0}, {"name": "R", "max_marks": "x", "weightage": 5},
                                  {"name": "R", "max_marks": 5, "weightage": 101}])
def test_rubric_validation(world, body):
    """FR-6 | Invalid rubric values | 400"""
    assert world.user("admin").post("/api/rubrics", json=body).status_code == 400


def test_rubric_duplicate_update_delete(world):
    """FR-6 | Duplicate rubric 409; update and delete work; unknown rubric 404 | as listed"""
    admin = world.user("admin")
    world.rubrics(admin)
    rid = admin.get("/api/rubrics").get_json()["rubrics"][0]["id"]
    assert admin.post("/api/rubrics", json={"name": "documentation", "max_marks": 5, "weightage": 1}).status_code == 409
    assert admin.put(f"/api/rubrics/{rid}", json={"name": "Implementation", "max_marks": 25, "weightage": 60}).status_code == 200
    assert admin.delete(f"/api/rubrics/{rid}").status_code == 200
    assert admin.delete(f"/api/rubrics/{rid}").status_code == 404
    assert admin.put("/api/rubrics/999", json={}).status_code == 404


@pytest.mark.parametrize("role", ["student", "guide", "examiner"])
def test_rubric_admin_only(world, role):
    """FR-6 | Non-admin roles cannot change rubrics | 403 (but can read them)"""
    api = world.user(role)
    assert api.post("/api/rubrics", json={"name": "R", "max_marks": 5, "weightage": 5}).status_code == 403
    assert api.get("/api/rubrics").status_code == 200


def test_rubrics_locked_after_evaluation(world):
    """FR-6 | Rubrics cannot change once evaluations exist | 409"""
    prop, student, guide, admin, examiner = ready_project(world)
    guide.post(f"/api/proposals/{prop['id']}/evaluate", json={"scores": scores(guide)})
    assert admin.post("/api/rubrics", json={"name": "Zed", "max_marks": 5, "weightage": 5}).status_code == 409
    assert admin.delete("/api/rubrics/1").status_code == 409


# ------------------------------------------------------------------ evaluation
def test_full_evaluation_produces_weighted_grade(world):
    """FR-6 | Guide (internal) + examiner (external) scores give weighted final percentage and grade | 60/40 weighting, grade letter"""
    prop, student, guide, admin, examiner = ready_project(world)
    r1 = guide.post(f"/api/proposals/{prop['id']}/evaluate", json={"scores": scores(guide, 20, 10), "remarks": "great"})
    assert r1.status_code == 201 and r1.get_json()["percent"] == 100 and r1.get_json()["grade"] is None
    r2 = examiner.post(f"/api/proposals/{prop['id']}/evaluate", json={"scores": scores(examiner, 10, 5)})
    assert r2.status_code == 201 and r2.get_json()["percent"] == 50
    grade = student.get(f"/api/proposals/{prop['id']}/grade").get_json()["grade"]
    assert grade["internal_percent"] == 100 and grade["external_percent"] == 50
    assert grade["final_percent"] == 80 and grade["grade"] == "A+"


@pytest.mark.parametrize("percent,letter", [(95, "O"), (80, "A+"), (70, "A"), (60, "B+"), (50, "B"), (40, "C"), (39, "F")])
def test_grade_bands(app, percent, letter):
    """FR-6 | Grade letter boundaries | correct letter for each band edge"""
    from fypms.routes.evaluation import grade_for
    with app.app_context():
        assert grade_for(percent) == letter


def test_multiple_external_examiners_are_averaged(world):
    """FR-6 | Two external examiners are averaged | external percent is the mean"""
    prop, student, guide, admin, e1 = ready_project(world)
    e2 = world.user("examiner", 2)
    pid = prop["id"]
    guide.post(f"/api/proposals/{pid}/evaluate", json={"scores": scores(guide, 20, 10)})
    e1.post(f"/api/proposals/{pid}/evaluate", json={"scores": scores(e1, 20, 10)})
    e2.post(f"/api/proposals/{pid}/evaluate", json={"scores": scores(e2, 0, 0)})
    assert admin.get(f"/api/proposals/{pid}/grade").get_json()["grade"]["external_percent"] == 50


def test_no_grade_until_both_evaluations(world):
    """FR-6 | Grade is not generated with only an internal evaluation | grade is null"""
    prop, student, guide, admin, examiner = ready_project(world)
    guide.post(f"/api/proposals/{prop['id']}/evaluate", json={"scores": scores(guide)})
    assert student.get(f"/api/proposals/{prop['id']}/grade").get_json()["grade"] is None


def test_evaluation_blocked_without_final_report(world):
    """FR-6 | Evaluation before the final report is submitted | 409"""
    prop, student, guide, admin, examiner = ready_project(world, final=False)
    assert guide.post(f"/api/proposals/{prop['id']}/evaluate", json={"scores": []}).status_code == 409


def test_evaluation_blocked_by_pending_milestones(world):
    """FR-6 | Pending milestone approvals block evaluation | 409 naming the milestone"""
    prop, student, guide, admin, examiner = ready_project(world, approve_milestone=False)
    r = guide.post(f"/api/proposals/{prop['id']}/evaluate", json={"scores": scores(guide)})
    assert r.status_code == 409 and "Pending milestone approvals" in r.get_json()["error"]


def test_evaluation_blocked_without_rubrics(world):
    """FR-6 | Evaluation without configured rubrics (total != 100) | 409"""
    prop, student, guide, admin, examiner = ready_project(world, with_rubrics=False)
    assert examiner.post(f"/api/proposals/{prop['id']}/evaluate", json={"scores": [{"rubric_id": 1, "marks": 1}]}).status_code == 409


def test_invalid_score_inputs(world):
    """FR-6 | Invalid scores: above max, negative, text, missing rubric, duplicate, empty | 400 each"""
    prop, student, guide, admin, examiner = ready_project(world)
    url = f"/api/proposals/{prop['id']}/evaluate"
    rb = guide.get("/api/rubrics").get_json()["rubrics"]
    a, b = rb[0]["id"], rb[1]["id"]
    bad = [
        [{"rubric_id": a, "marks": 999}, {"rubric_id": b, "marks": 1}],
        [{"rubric_id": a, "marks": -1}, {"rubric_id": b, "marks": 1}],
        [{"rubric_id": a, "marks": "abc"}, {"rubric_id": b, "marks": 1}],
        [{"rubric_id": a, "marks": 1}],
        [{"rubric_id": a, "marks": 1}, {"rubric_id": a, "marks": 1}],
        [{"rubric_id": a, "marks": 1}, {"rubric_id": 999, "marks": 1}],
        [], "text", None,
    ]
    for s in bad:
        assert guide.post(url, json={"scores": s}).status_code == 400, s
    assert guide.post(url, json={"scores": scores(guide)}).status_code == 201     # nothing was stored by failures


def test_evaluate_once_per_evaluator(world):
    """FR-6 | An evaluator cannot evaluate the same project twice | 409"""
    prop, student, guide, admin, examiner = ready_project(world)
    url = f"/api/proposals/{prop['id']}/evaluate"
    assert guide.post(url, json={"scores": scores(guide)}).status_code == 201
    assert guide.post(url, json={"scores": scores(guide)}).status_code == 409


def test_evaluate_authorisation(world):
    """FR-6 | Student/admin cannot evaluate; other guide cannot evaluate; unknown project 404 | 403/403/403/404"""
    prop, student, guide, admin, examiner = ready_project(world)
    url = f"/api/proposals/{prop['id']}/evaluate"
    other_guide = world.user("guide", 2)
    for who in (student, admin, other_guide):
        assert who.post(url, json={"scores": scores(guide)}).status_code == 403
    assert guide.post("/api/proposals/999/evaluate", json={"scores": []}).status_code == 404


def test_evaluations_visibility(world):
    """FR-6 | Guide/admin see all evaluations, examiner only own, student none | counts 2/2/1, 403 for student"""
    prop, student, guide, admin, examiner = ready_project(world)
    e2 = world.user("examiner", 2)
    pid = prop["id"]
    guide.post(f"/api/proposals/{pid}/evaluate", json={"scores": scores(guide)})
    examiner.post(f"/api/proposals/{pid}/evaluate", json={"scores": scores(examiner)})
    e2.post(f"/api/proposals/{pid}/evaluate", json={"scores": scores(e2)})
    assert len(admin.get(f"/api/proposals/{pid}/evaluations").get_json()["evaluations"]) == 3
    assert len(guide.get(f"/api/proposals/{pid}/evaluations").get_json()["evaluations"]) == 3
    assert len(examiner.get(f"/api/proposals/{pid}/evaluations").get_json()["evaluations"]) == 1
    assert student.get(f"/api/proposals/{pid}/evaluations").status_code == 403


def test_examiner_cannot_see_projects_without_final_report(world):
    """FR-6 | Examiner list contains only projects with a submitted final report | empty before, one after"""
    prop, student, guide, admin, examiner = ready_project(world, final=False)
    assert examiner.get("/api/proposals").get_json()["proposals"] == []
    assert examiner.get(f"/api/proposals/{prop['id']}").status_code == 403
    world.submit_final(student, prop["id"])
    assert len(examiner.get("/api/proposals").get_json()["proposals"]) == 1


def test_evaluation_status_endpoint(world):
    """FR-6 | Evaluation status reports blockers to the UI | lists pending milestones and readiness"""
    prop, student, guide, admin, examiner = ready_project(world, approve_milestone=False)
    st = guide.get(f"/api/proposals/{prop['id']}/evaluation-status").get_json()
    assert st["final_submitted"] and st["pending_milestones"] == ["Design"] and st["rubrics_ready"]


def test_grade_notification_to_team(world):
    """FR-6 | Team is notified when the grade is published | notification 'final grade published'"""
    prop, student, guide, admin, examiner = ready_project(world)
    guide.post(f"/api/proposals/{prop['id']}/evaluate", json={"scores": scores(guide)})
    examiner.post(f"/api/proposals/{prop['id']}/evaluate", json={"scores": scores(examiner)})
    assert any("grade published" in n["message"] for n in student.get("/api/notifications").get_json()["notifications"])


# ------------------------------------------------------------------ notifications + dashboard
def test_notifications_read_flow(world):
    """EXT | Notifications can be marked read individually and all at once | unread count decreases to 0"""
    prop, student, guide, admin = world.approved_project()
    data = student.get("/api/notifications").get_json()
    assert data["unread"] >= 1
    first = data["notifications"][0]["id"]
    student.post(f"/api/notifications/{first}/read")
    assert student.get("/api/notifications").get_json()["unread"] == data["unread"] - 1
    student.post("/api/notifications/read-all")
    assert student.get("/api/notifications").get_json()["unread"] == 0


def test_cannot_read_others_notification(world):
    """EXT | Marking another user's notification | 404"""
    prop, student, guide, admin = world.approved_project()
    nid = student.get("/api/notifications").get_json()["notifications"][0]["id"]
    assert guide.post(f"/api/notifications/{nid}/read").status_code == 404


@pytest.mark.parametrize("role,key", [("admin", "Proposals"), ("guide", "My groups"), ("examiner", "Projects ready"), ("student", "Proposal")])
def test_dashboard_per_role(world, role, key):
    """EXT | Dashboard shows role-specific statistics | expected stat key present"""
    assert key in world.user(role).get("/api/dashboard").get_json()["stats"]
