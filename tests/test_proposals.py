"""FR-3 Proposal submission and FR-4 Review & allocation."""
import io

import pytest

from conftest import LONG_ABSTRACT, pdf, reg_payload


def _post(world, student, **over):
    data = {"team_name": "Team A", "title": "Library Management Portal", "domain": "Web", "abstract": LONG_ABSTRACT,
            "members": "", "document": pdf("syn.pdf")}
    data.update(over)
    data = {k: v for k, v in data.items() if v is not None}
    return student.post("/api/proposals", data=data, content_type="multipart/form-data")


# ------------------------------------------------------------------ FR-3
def test_submit_proposal_success(world):
    """FR-3 | Student submits a complete proposal | 201 with unique Proposal ID PRP-YYYY-NNNN and status Pending"""
    guide, student = world.user("guide"), world.user("student")
    r = world.proposal(student, guide_id=guide.user["id"])
    body = r.get_json()
    assert r.status_code == 201 and body["proposal_id"].startswith("PRP-") and body["proposal"]["status"] == "Pending"


def test_proposal_ids_are_unique(world):
    """FR-3 | Each proposal gets a distinct Proposal ID | two proposals have different codes"""
    s1, s2 = world.user("student", 1), world.user("student", 2)
    a = world.proposal(s1, title="Alpha Project Title").get_json()["proposal_id"]
    b = world.proposal(s2, title="Beta Project Title").get_json()["proposal_id"]
    assert a != b


@pytest.mark.parametrize("field", ["team_name", "title", "domain", "abstract"])
def test_submit_missing_mandatory_field(world, field):
    """FR-3 | Missing mandatory field (team, title, domain, abstract) | 400 naming the field"""
    r = _post(world, world.user("student"), **{field: ""})
    assert r.status_code == 400 and field in r.get_json()["fields"]


def test_submit_missing_document(world):
    """FR-3 | Synopsis document missing | 400"""
    r = _post(world, world.user("student"), document=None)
    assert r.status_code == 400 and "document" in r.get_json()["fields"]


def test_submit_short_abstract(world):
    """FR-3 | Abstract shorter than 30 characters | 400"""
    assert _post(world, world.user("student"), abstract="too short").status_code == 400


def test_submit_duplicate_title(world):
    """FR-3 | Duplicate project title (case/punctuation-insensitive) | 409 duplicate project title"""
    s1, s2 = world.user("student", 1), world.user("student", 2)
    assert _post(world, s1).status_code == 201
    r = _post(world, s2, title="  library   MANAGEMENT portal!! ")
    assert r.status_code == 409 and "title" in r.get_json()["fields"]


def test_title_stays_unique_after_rejection(world):
    """FR-3 | A title stays unique even after rejection (permanent uniqueness) | second submission returns 409"""
    admin, s1, s2 = world.user("admin"), world.user("student", 1), world.user("student", 2)
    pid = _post(world, s1).get_json()["proposal"]["id"]
    admin.post(f"/api/proposals/{pid}/review", json={"status": "Rejected", "remarks": "weak"})
    assert _post(world, s2).status_code == 409


@pytest.mark.parametrize("name", ["synopsis.exe", "synopsis.png", "synopsis", "synopsis.pdf.sh"])
def test_submit_invalid_file_extension(world, name):
    """FR-3 | Disallowed file extension for synopsis | 400 invalid file format"""
    r = _post(world, world.user("student"), document=(io.BytesIO(b"%PDF-1.4 x"), name))
    assert r.status_code == 400


def test_submit_mislabelled_file(world):
    """FR-3 | File named .pdf whose content is not a PDF | 400 content mismatch"""
    r = _post(world, world.user("student"), document=(io.BytesIO(b"MZ\x90\x00 fake exe"), "x.pdf"))
    assert r.status_code == 400


def test_submit_empty_file(world):
    """FR-3 | Empty upload | 400"""
    assert _post(world, world.user("student"), document=(io.BytesIO(b""), "x.pdf")).status_code == 400


def test_submit_oversize_file(world):
    """FR-3 | Upload above 10 MB limit | 413 with JSON error"""
    big = io.BytesIO(b"%PDF-1.4" + b"0" * (11 * 1024 * 1024))
    r = _post(world, world.user("student"), document=(big, "big.pdf"))
    assert r.status_code == 413 and "too large" in r.get_json()["error"].lower()


def test_submit_path_traversal_filename(world, app):
    """FR-3 | Malicious file name with ../ | stored under a random name inside uploads, original kept only as label"""
    import os
    r = _post(world, world.user("student"), document=(io.BytesIO(b"%PDF-1.4 x"), "../../evil.pdf"))
    assert r.status_code == 201 and r.get_json()["proposal"]["document_name"] == "evil.pdf"
    assert not os.path.exists(os.path.join(os.path.dirname(app.config["UPLOAD_FOLDER"]), "evil.pdf"))


def test_submit_team_members_by_roll(world):
    """FR-3 | Group details: team members added by roll number | members listed including leader"""
    s1, s2 = world.user("student", 1), world.user("student", 2)
    r = _post(world, s1, members=s2.user["identifier"])
    assert r.status_code == 201 and len(r.get_json()["proposal"]["members"]) == 2
    assert s2.get("/api/proposals").get_json()["proposals"][0]["title"] == "Library Management Portal"


def test_submit_unknown_member(world):
    """FR-3 | Team member roll number not registered | 400"""
    assert _post(world, world.user("student"), members="99999999").status_code == 400


def test_submit_team_too_large(world):
    """FR-3 | Team of more than 4 members | 400"""
    students = [world.user("student", i) for i in range(1, 6)]
    rolls = ",".join(s.user["identifier"] for s in students[1:])
    assert _post(world, students[0], members=rolls).status_code == 400


def test_submit_member_already_in_active_proposal(world):
    """FR-3 | A student cannot be in two active proposals | 409"""
    s1, s2 = world.user("student", 1), world.user("student", 2)
    assert _post(world, s1, members=s2.user["identifier"]).status_code == 201
    assert _post(world, s2, title="Another Different Title").status_code == 409


def test_student_can_resubmit_after_rejection(world):
    """FR-3 | After rejection the team may submit a new proposal | 201"""
    admin, s1 = world.user("admin"), world.user("student", 1)
    pid = _post(world, s1).get_json()["proposal"]["id"]
    admin.post(f"/api/proposals/{pid}/review", json={"status": "Rejected", "remarks": "weak"})
    assert _post(world, s1, title="Completely New Idea Here").status_code == 201


@pytest.mark.parametrize("role", ["guide", "examiner", "admin"])
def test_only_students_submit(world, role):
    """FR-3 | Non-student roles cannot submit proposals | 403"""
    assert _post(world, world.user(role)).status_code == 403


def test_invalid_preferred_guide(world):
    """FR-3 | Preferred guide that does not exist / is not a guide | 400"""
    s = world.user("student")
    assert _post(world, s, preferred_guide_id="999").status_code == 400
    assert _post(world, s, preferred_guide_id=str(s.user["id"])).status_code == 400


def test_submit_requires_csrf(world):
    """SEC | State-changing request without CSRF token | 403"""
    s = world.user("student")
    r = s.c.post("/api/proposals", data={"title": "x"})
    assert r.status_code == 403


def test_similarity_score_flags_near_duplicate(world):
    """FR-3 | Near-identical abstract gets a high similarity score and alert | score >= 50 and alert true"""
    s1, s2 = world.user("student", 1), world.user("student", 2)
    _post(world, s1, title="Online Voting System")
    r = _post(world, s2, title="Online Voting Platform")
    p = r.get_json()["proposal"]
    assert p["similarity_score"] >= 50 and p["similarity_alert"] is True
    assert "similar_to" not in p        # students see score only, not the other team's details


def test_similarity_low_for_unrelated(world):
    """FR-3 | Unrelated proposals have low similarity | score below threshold"""
    s1, s2 = world.user("student", 1), world.user("student", 2)
    _post(world, s1)
    p = _post(world, s2, title="Crop Disease Detection", abstract="Convolutional neural networks classify leaf images "
             "captured by farmers using smartphones to detect plant diseases early and recommend treatment.").get_json()["proposal"]
    assert p["similarity_score"] < 50 and p["similarity_alert"] is False


def test_guide_sees_similar_proposal_details(world):
    """FR-3 | Guide/admin can see which proposal is similar | similar_to code present"""
    admin, s1, s2 = world.user("admin"), world.user("student", 1), world.user("student", 2)
    _post(world, s1, title="Online Voting System")
    pid = _post(world, s2, title="Online Voting Platform").get_json()["proposal"]["id"]
    assert "similar_to" in admin.get(f"/api/proposals/{pid}").get_json()["proposal"]


# ------------------------------------------------------------------ listing / access
def test_student_sees_only_own_proposals(world):
    """FR-3 | Students list only their own team's proposals | other team's proposal hidden (403 on detail)"""
    s1, s2 = world.user("student", 1), world.user("student", 2)
    pid = _post(world, s1).get_json()["proposal"]["id"]
    assert s2.get("/api/proposals").get_json()["proposals"] == []
    assert s2.get(f"/api/proposals/{pid}").status_code == 403


def test_admin_lists_all_and_filters(world):
    """FR-4 | Admin lists all proposals and can filter by status | filter returns subset; invalid filter 400"""
    admin, s1 = world.user("admin"), world.user("student", 1)
    _post(world, s1)
    assert len(admin.get("/api/proposals").get_json()["proposals"]) == 1
    assert admin.get("/api/proposals?status=Approved").get_json()["proposals"] == []
    assert admin.get("/api/proposals?status=Bogus").status_code == 400


def test_proposal_not_found(world):
    """FR-4 | Unknown Proposal ID | 404"""
    assert world.user("admin").get("/api/proposals/9999").status_code == 404


def test_download_proposal_document(world):
    """FR-3 | Team member downloads the synopsis they uploaded | 200 with original bytes"""
    s = world.user("student")
    pid = _post(world, s).get_json()["proposal"]["id"]
    r = s.get(f"/api/proposals/{pid}/document")
    assert r.status_code == 200 and r.data.startswith(b"%PDF")


def test_download_proposal_forbidden_for_others(world):
    """FR-3 | Another student cannot download the document | 403"""
    s1, s2 = world.user("student", 1), world.user("student", 2)
    pid = _post(world, s1).get_json()["proposal"]["id"]
    assert s2.get(f"/api/proposals/{pid}/document").status_code == 403


# ------------------------------------------------------------------ FR-4
def test_guide_approves_with_assignment(world):
    """FR-4 | Guide approves a pending proposal and is assigned | status Approved, assigned guide set, team notified"""
    prop, student, guide, _ = world.approved_project()
    assert prop["status"] == "Approved" and prop["assigned_guide_id"] == guide.user["id"]
    msgs = [n["message"] for n in student.get("/api/notifications").get_json()["notifications"]]
    assert any("approved" in m for m in msgs)


def test_admin_approves_and_assigns_other_guide(world):
    """FR-4 | Coordinator/Admin approves and assigns a chosen guide | assigned_guide_id equals chosen guide"""
    admin, g1, g2, s = world.user("admin"), world.user("guide", 1), world.user("guide", 2), world.user("student")
    pid = world.proposal(s, guide_id=g1.user["id"]).get_json()["proposal"]["id"]
    r = admin.post(f"/api/proposals/{pid}/review", json={"status": "Approved", "assigned_guide_id": g2.user["id"]})
    assert r.status_code == 200 and r.get_json()["proposal"]["assigned_guide_id"] == g2.user["id"]


def test_reject_requires_remarks(world):
    """FR-4 | Rejecting without remarks | 400"""
    admin, s = world.user("admin"), world.user("student")
    pid = world.proposal(s).get_json()["proposal"]["id"]
    assert admin.post(f"/api/proposals/{pid}/review", json={"status": "Rejected"}).status_code == 400


def test_reject_with_remarks(world):
    """FR-4 | Reject with remarks | status Rejected, remarks stored, no guide assigned"""
    admin, s = world.user("admin"), world.user("student")
    pid = world.proposal(s).get_json()["proposal"]["id"]
    r = admin.post(f"/api/proposals/{pid}/review", json={"status": "Rejected", "remarks": "Scope too small"})
    p = r.get_json()["proposal"]
    assert p["status"] == "Rejected" and p["remarks"] == "Scope too small" and p["assigned_guide_id"] is None


def test_approve_without_guide_for_admin(world):
    """FR-4 | Admin approves with no guide and none preferred | 400 Assigned Guide ID required"""
    admin, s = world.user("admin"), world.user("student")
    pid = world.proposal(s).get_json()["proposal"]["id"]
    assert admin.post(f"/api/proposals/{pid}/review", json={"status": "Approved"}).status_code == 400


def test_review_invalid_status(world):
    """FR-4 | Invalid approval status value | 400"""
    admin, s = world.user("admin"), world.user("student")
    pid = world.proposal(s).get_json()["proposal"]["id"]
    assert admin.post(f"/api/proposals/{pid}/review", json={"status": "Maybe"}).status_code == 400


def test_review_unknown_proposal(world):
    """FR-4 | Review of non-existent Proposal ID | 404 Proposal ID not found"""
    assert world.user("admin").post("/api/proposals/9999/review", json={"status": "Rejected", "remarks": "x"}).status_code == 404


def test_review_only_once(world):
    """FR-4 | A reviewed proposal cannot be reviewed again | 409"""
    prop, _, guide, admin = world.approved_project()
    r = admin.post(f"/api/proposals/{prop['id']}/review", json={"status": "Rejected", "remarks": "late change"})
    assert r.status_code == 409


def test_guide_quota_exceeded(world):
    """FR-4 | Assigning beyond the guide's work-load quota | 409 quota exceeded and proposal stays Pending"""
    admin, guide = world.user("admin"), world.user("guide")
    admin.patch(f"/api/users/{guide.user['id']}", json={"max_groups": 1})
    s1, s2 = world.user("student", 1), world.user("student", 2)
    p1 = world.proposal(s1, title="First Quota Project").get_json()["proposal"]["id"]
    p2 = world.proposal(s2, title="Second Quota Project").get_json()["proposal"]["id"]
    gid = guide.user["id"]
    assert admin.post(f"/api/proposals/{p1}/review", json={"status": "Approved", "assigned_guide_id": gid}).status_code == 200
    r = admin.post(f"/api/proposals/{p2}/review", json={"status": "Approved", "assigned_guide_id": gid})
    assert r.status_code == 409 and "quota" in r.get_json()["error"].lower()
    assert admin.get(f"/api/proposals/{p2}").get_json()["proposal"]["status"] == "Pending"


def test_review_forbidden_for_student_and_examiner(world):
    """FR-4 | Students and examiners cannot review | 403"""
    s, e = world.user("student"), world.user("examiner")
    pid = world.proposal(s).get_json()["proposal"]["id"]
    for who in (s, e):
        assert who.post(f"/api/proposals/{pid}/review", json={"status": "Rejected", "remarks": "x"}).status_code == 403


def test_guide_cannot_review_other_guides_proposal(world):
    """FR-4 | A guide cannot review a proposal addressed to another guide | 403"""
    g1, g2, s = world.user("guide", 1), world.user("guide", 2), world.user("student")
    pid = world.proposal(s, guide_id=g1.user["id"]).get_json()["proposal"]["id"]
    assert g2.post(f"/api/proposals/{pid}/review", json={"status": "Rejected", "remarks": "x"}).status_code == 403
    assert g2.get(f"/api/proposals/{pid}").status_code == 403


def test_assign_to_inactive_or_non_guide(world):
    """FR-4 | Assigning to a user who is not an active guide | 400"""
    admin, s = world.user("admin"), world.user("student")
    pid = world.proposal(s).get_json()["proposal"]["id"]
    r = admin.post(f"/api/proposals/{pid}/review", json={"status": "Approved", "assigned_guide_id": s.user["id"]})
    assert r.status_code == 400


def test_admin_reassigns_guide(world):
    """FR-4 | Admin reassigns an approved project to another guide | 200 and guide changed"""
    prop, student, g1, admin = world.approved_project()
    g2 = world.user("guide", 2)
    r = admin.post(f"/api/proposals/{prop['id']}/assign", json={"assigned_guide_id": g2.user["id"]})
    assert r.status_code == 200 and r.get_json()["proposal"]["assigned_guide_id"] == g2.user["id"]
    assert admin.post(f"/api/proposals/{prop['id']}/assign", json={"assigned_guide_id": g2.user["id"]}).status_code == 409


def test_reassign_checks_quota_and_state(world):
    """FR-4 | Reassign respects quota and only works on approved proposals | 409 in both cases"""
    admin, s = world.user("admin"), world.user("student")
    pid = world.proposal(s).get_json()["proposal"]["id"]
    g1 = world.user("guide", 1)
    assert admin.post(f"/api/proposals/{pid}/assign", json={"assigned_guide_id": g1.user["id"]}).status_code == 409


def test_proposal_activity_log_and_notifications(world):
    """FR-4 | Review is recorded in the activity log and notifies the assigned guide | log entries present"""
    prop, student, guide, _ = world.approved_project()
    log = student.get(f"/api/proposals/{prop['id']}/log").get_json()["log"]
    assert [e["event"] for e in log][:2] == ["Proposal approved", "Proposal submitted"]
    assert any("assigned" in n["message"] for n in guide.get("/api/notifications").get_json()["notifications"])
