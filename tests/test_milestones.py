"""FR-5 Milestone & progress tracking and final-report submission (FR-6 part 1)."""
import io
from datetime import timedelta

import pytest

from fypms import clock
from conftest import pdf


def past(days=3):
    return (clock.today() - timedelta(days=days)).isoformat()


def future(days=7):
    return (clock.today() + timedelta(days=days)).isoformat()


# ------------------------------------------------------------------ milestone definitions
def test_admin_creates_milestone(world):
    """FR-5 | Admin defines a milestone with deadline and marks | 201 and listed"""
    admin = world.user("admin")
    m = world.milestone(admin)
    assert any(x["id"] == m["id"] for x in admin.get("/api/milestones").get_json()["milestones"])


@pytest.mark.parametrize("over", [{"name": ""}, {"due_date": "31-12-2026"}, {"due_date": "2026-13-45"}, {"max_marks": 0},
                                  {"max_marks": 101}, {"max_marks": "abc"}, {"phase_order": 0}])
def test_milestone_validation(world, over):
    """FR-5 | Invalid milestone data (name, date, marks, order) | 400"""
    body = {"name": "M", "description": "", "phase_order": 1, "due_date": future(), "max_marks": 10}
    body.update(over)
    assert world.user("admin").post("/api/milestones", json=body).status_code == 400


def test_duplicate_milestone_name(world):
    """FR-5 | Duplicate milestone name (case-insensitive) | 409"""
    admin = world.user("admin")
    world.milestone(admin, "Design")
    r = admin.post("/api/milestones", json={"name": "DESIGN", "phase_order": 2, "due_date": future(), "max_marks": 5})
    assert r.status_code == 409


@pytest.mark.parametrize("role", ["student", "guide", "examiner"])
def test_milestone_admin_only(world, role):
    """FR-5 | Only admin may create milestones | 403 for others"""
    r = world.user(role).post("/api/milestones", json={"name": "X1", "phase_order": 1, "due_date": future(), "max_marks": 5})
    assert r.status_code == 403


def test_update_and_delete_milestone(world):
    """FR-5 | Admin edits then deletes an unused milestone | 200 each, then 404 on repeat"""
    admin = world.user("admin")
    m = world.milestone(admin)
    r = admin.put(f"/api/milestones/{m['id']}", json={"name": "Design v2", "phase_order": 1, "due_date": future(), "max_marks": 15})
    assert r.status_code == 200 and r.get_json()["milestone"]["max_marks"] == 15
    assert admin.delete(f"/api/milestones/{m['id']}").status_code == 200
    assert admin.delete(f"/api/milestones/{m['id']}").status_code == 404
    assert admin.put(f"/api/milestones/{m['id']}", json={}).status_code == 404


def test_cannot_delete_milestone_with_submissions(world):
    """FR-5 | Milestone with submissions cannot be deleted | 409"""
    prop, student, guide, admin = world.approved_project()
    m = world.milestone(admin)
    world.submit_report(student, prop["id"], m["id"])
    assert admin.delete(f"/api/milestones/{m['id']}").status_code == 409


# ------------------------------------------------------------------ report submission
def test_submit_report_on_time(world):
    """FR-5 | Student uploads a weekly report before the deadline | 201, status Submitted, not late, guide notified"""
    prop, student, guide, admin = world.approved_project()
    m = world.milestone(admin)
    r = world.submit_report(student, prop["id"], m["id"])
    rep = r.get_json()["report"]
    assert r.status_code == 201 and rep["status"] == "Submitted" and rep["is_late"] == 0
    assert any("new report" in n["message"] for n in guide.get("/api/notifications").get_json()["notifications"])


def test_submit_report_past_deadline_rejected(world):
    """FR-5 | Submission after the deadline when late is not allowed | 409 deadline passed"""
    prop, student, guide, admin = world.approved_project()
    m = world.milestone(admin, due=past())
    r = world.submit_report(student, prop["id"], m["id"])
    assert r.status_code == 409 and "deadline" in r.get_json()["error"].lower()


def test_submit_report_late_allowed_is_flagged(world):
    """FR-5 | Late submission on a milestone that allows late work | 201 and is_late flagged"""
    prop, student, guide, admin = world.approved_project()
    m = world.milestone(admin, due=past(), allow_late=True)
    r = world.submit_report(student, prop["id"], m["id"])
    assert r.status_code == 201 and r.get_json()["report"]["is_late"] == 1


def test_submit_report_on_deadline_day_is_ok(world):
    """FR-5 | Submission on the due date itself is on time (inclusive deadline) | 201 not late"""
    prop, student, guide, admin = world.approved_project()
    m = world.milestone(admin, due=clock.today().isoformat())
    r = world.submit_report(student, prop["id"], m["id"])
    assert r.status_code == 201 and r.get_json()["report"]["is_late"] == 0


@pytest.mark.parametrize("name,content", [("r.exe", b"MZ.."), ("r.pdf", b"not a pdf"), ("r.docx", b"%PDF-1.4"), ("r", b"%PDF-1.4")])
def test_submit_report_invalid_format(world, name, content):
    """FR-5 | Invalid report file format or mismatching content | 400 invalid file format"""
    prop, student, guide, admin = world.approved_project()
    m = world.milestone(admin)
    r = student.post(f"/api/proposals/{prop['id']}/reports", data={"milestone_id": str(m["id"]), "file": (io.BytesIO(content), name)},
                     content_type="multipart/form-data")
    assert r.status_code == 400


def test_submit_report_missing_file_or_milestone(world):
    """FR-5 | Missing file / missing milestone / unknown milestone | 400, 400, 404"""
    prop, student, guide, admin = world.approved_project()
    m = world.milestone(admin)
    url = f"/api/proposals/{prop['id']}/reports"
    assert student.post(url, data={"milestone_id": str(m["id"])}, content_type="multipart/form-data").status_code == 400
    assert student.post(url, data={"file": pdf()}, content_type="multipart/form-data").status_code == 400
    assert student.post(url, data={"milestone_id": "999", "file": pdf()}, content_type="multipart/form-data").status_code == 404


def test_submit_report_bad_source_link(world):
    """FR-5 | Source-code link must be http(s) | 400 for javascript: link, 201 for https link"""
    prop, student, guide, admin = world.approved_project()
    m = world.milestone(admin)
    url = f"/api/proposals/{prop['id']}/reports"
    bad = student.post(url, data={"milestone_id": str(m["id"]), "file": pdf(), "source_link": "javascript:alert(1)"},
                       content_type="multipart/form-data")
    assert bad.status_code == 400
    good = student.post(url, data={"milestone_id": str(m["id"]), "file": pdf(), "source_link": "https://github.com/x/y"},
                        content_type="multipart/form-data")
    assert good.status_code == 201


def test_report_only_for_approved_projects(world):
    """FR-5 | Reports cannot be submitted for a pending proposal | 409"""
    admin, student = world.user("admin"), world.user("student")
    m = world.milestone(admin)
    pid = world.proposal(student).get_json()["proposal"]["id"]
    assert world.submit_report(student, pid, m["id"]).status_code == 409


def test_report_only_by_team_member(world):
    """FR-5 | A student outside the team cannot submit | 403; other roles 403"""
    prop, student, guide, admin = world.approved_project()
    m = world.milestone(admin)
    outsider = world.user("student", 2)
    assert world.submit_report(outsider, prop["id"], m["id"]).status_code == 403
    assert guide.post(f"/api/proposals/{prop['id']}/reports", data={}, content_type="multipart/form-data").status_code == 403


def test_report_unknown_project(world):
    """FR-5 | Report for an unknown project | 404"""
    assert world.submit_report(world.user("student"), 999, 1).status_code == 404


def test_second_submission_blocked_while_pending(world):
    """FR-5 | New upload while previous is awaiting review | 409"""
    prop, student, guide, admin = world.approved_project()
    m = world.milestone(admin)
    world.submit_report(student, prop["id"], m["id"])
    assert world.submit_report(student, prop["id"], m["id"]).status_code == 409


# ------------------------------------------------------------------ guide evaluation
def _rid(student, pid):
    return student.get(f"/api/proposals/{pid}/reports").get_json()["reports"][0]["id"]


def test_guide_approves_report_with_marks(world):
    """FR-5 | Guide evaluates a report with marks and remarks | status Approved, marks stored, team notified"""
    prop, student, guide, admin = world.approved_project()
    m = world.milestone(admin, max_marks=10)
    world.submit_report(student, prop["id"], m["id"])
    r = guide.post(f"/api/reports/{_rid(student, prop['id'])}/review", json={"status": "Approved", "marks": 8.5, "remarks": "Good"})
    assert r.status_code == 200 and r.get_json()["report"]["marks"] == 8.5
    prog = student.get(f"/api/proposals/{prop['id']}/progress").get_json()
    assert prog["approved"] == 1 and prog["total"] == 1


@pytest.mark.parametrize("marks", [-1, 11, "abc", None])
def test_report_marks_validation(world, marks):
    """FR-5 | Marks outside 0..max, non-numeric or missing on approval | 400"""
    prop, student, guide, admin = world.approved_project()
    m = world.milestone(admin, max_marks=10)
    world.submit_report(student, prop["id"], m["id"])
    r = guide.post(f"/api/reports/{_rid(student, prop['id'])}/review", json={"status": "Approved", "marks": marks})
    assert r.status_code == 400


def test_needs_revision_requires_remarks_and_allows_resubmit(world):
    """FR-5 | 'Needs Revision' needs remarks; student can then resubmit | 400 without remarks, 201 resubmission"""
    prop, student, guide, admin = world.approved_project()
    m = world.milestone(admin)
    world.submit_report(student, prop["id"], m["id"])
    rid = _rid(student, prop["id"])
    assert guide.post(f"/api/reports/{rid}/review", json={"status": "Needs Revision"}).status_code == 400
    assert guide.post(f"/api/reports/{rid}/review", json={"status": "Needs Revision", "remarks": "add tests"}).status_code == 200
    assert world.submit_report(student, prop["id"], m["id"], "v2.pdf").status_code == 201


def test_cannot_resubmit_after_approval(world):
    """FR-5 | Resubmission after approval | 409"""
    prop, student, guide, admin = world.approved_project()
    m = world.milestone(admin)
    world.submit_report(student, prop["id"], m["id"])
    guide.post(f"/api/reports/{_rid(student, prop['id'])}/review", json={"status": "Approved", "marks": 5})
    assert world.submit_report(student, prop["id"], m["id"]).status_code == 409


def test_report_review_only_assigned_guide(world):
    """FR-5 | Only the assigned guide evaluates reports | 403 for other guide, student and admin"""
    prop, student, guide, admin = world.approved_project()
    m = world.milestone(admin)
    world.submit_report(student, prop["id"], m["id"])
    rid = _rid(student, prop["id"])
    other = world.user("guide", 2)
    body = {"status": "Approved", "marks": 5}
    assert other.post(f"/api/reports/{rid}/review", json=body).status_code == 403
    assert student.post(f"/api/reports/{rid}/review", json=body).status_code == 403
    assert admin.post(f"/api/reports/{rid}/review", json=body).status_code == 403


def test_report_review_twice_and_unknown(world):
    """FR-5 | Evaluate an already evaluated report / unknown report | 409 / 404"""
    prop, student, guide, admin = world.approved_project()
    m = world.milestone(admin)
    world.submit_report(student, prop["id"], m["id"])
    rid = _rid(student, prop["id"])
    assert guide.post(f"/api/reports/{rid}/review", json={"status": "Approved", "marks": 5}).status_code == 200
    assert guide.post(f"/api/reports/{rid}/review", json={"status": "Approved", "marks": 5}).status_code == 409
    assert guide.post("/api/reports/999/review", json={"status": "Approved", "marks": 5}).status_code == 404


def test_download_report_access(world):
    """FR-5 | Team and guide can download a report; outsiders cannot | 200 / 403"""
    prop, student, guide, admin = world.approved_project()
    m = world.milestone(admin)
    world.submit_report(student, prop["id"], m["id"])
    rid = _rid(student, prop["id"])
    assert student.get(f"/api/reports/{rid}/file").data.startswith(b"%PDF")
    assert guide.get(f"/api/reports/{rid}/file").status_code == 200
    assert world.user("student", 2).get(f"/api/reports/{rid}/file").status_code == 403
    assert student.get("/api/reports/999/file").status_code == 404


# ------------------------------------------------------------------ final report
def test_submit_final_report(world):
    """FR-6 | Student submits thesis PDF and plagiarism report | 201 and examiners notified"""
    prop, student, guide, admin = world.approved_project()
    examiner = world.user("examiner")
    r = world.submit_final(student, prop["id"])
    assert r.status_code == 201 and r.get_json()["final"]["plagiarism_percent"] == 8
    assert any("final report" in n["message"] for n in examiner.get("/api/notifications").get_json()["notifications"])


def test_final_report_only_once(world):
    """FR-6 | Second final report submission | 409"""
    prop, student, guide, admin = world.approved_project()
    world.submit_final(student, prop["id"])
    assert world.submit_final(student, prop["id"]).status_code == 409


@pytest.mark.parametrize("field", ["thesis", "plagiarism"])
def test_final_report_missing_file(world, field):
    """FR-6 | Thesis or plagiarism report missing | 400"""
    prop, student, guide, admin = world.approved_project()
    data = {"thesis": pdf(), "plagiarism": pdf()}
    data.pop(field)
    r = student.post(f"/api/proposals/{prop['id']}/final", data=data, content_type="multipart/form-data")
    assert r.status_code == 400


def test_final_report_must_be_pdf(world):
    """FR-6 | Thesis in a non-PDF format | 400"""
    prop, student, guide, admin = world.approved_project()
    r = student.post(f"/api/proposals/{prop['id']}/final", data={"thesis": (io.BytesIO(b"PK\x03\x04zz"), "t.docx"), "plagiarism": pdf()},
                     content_type="multipart/form-data")
    assert r.status_code == 400


@pytest.mark.parametrize("pct", ["-1", "101", "abc"])
def test_final_report_plagiarism_percent_validation(world, pct):
    """FR-6 | Plagiarism percentage outside 0-100 or non-numeric | 400"""
    prop, student, guide, admin = world.approved_project()
    assert world.submit_final(student, prop["id"], pct).status_code == 400


def test_failed_final_submission_leaves_no_orphans(world, app):
    """DB | Rejected final submission stores nothing | no row and no stray files in uploads/final"""
    import os
    prop, student, guide, admin = world.approved_project()
    student.post(f"/api/proposals/{prop['id']}/final", data={"thesis": pdf(), "plagiarism": (io.BytesIO(b"junk"), "p.pdf")},
                 content_type="multipart/form-data")
    folder = os.path.join(app.config["UPLOAD_FOLDER"], "final")
    assert not os.path.isdir(folder) or os.listdir(folder) == []
    assert student.get(f"/api/proposals/{prop['id']}/final").get_json()["final"] is None


def test_final_report_access_rules(world):
    """FR-6 | Final report only by team members of approved projects | 403 outsider, 409 pending project"""
    prop, student, guide, admin = world.approved_project()
    assert world.submit_final(world.user("student", 2), prop["id"]).status_code == 403
    s3 = world.user("student", 3)
    pid = world.proposal(s3, title="Pending Only Project").get_json()["proposal"]["id"]
    assert world.submit_final(s3, pid).status_code == 409


def test_final_report_downloads(world):
    """FR-6 | Thesis and plagiarism report download for authorised users | 200; unknown kind 404; outsider 403"""
    prop, student, guide, admin = world.approved_project()
    examiner = world.user("examiner")
    world.submit_final(student, prop["id"])
    base = f"/api/proposals/{prop['id']}/final"
    assert examiner.get(base + "/thesis").status_code == 200
    assert guide.get(base + "/plagiarism").status_code == 200
    assert student.get(base + "/other").status_code == 404
    assert world.user("student", 2).get(base + "/thesis").status_code == 403
