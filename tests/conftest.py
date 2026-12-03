"""Shared pytest fixtures. Every test gets a brand-new SQLite file and upload folder (tmp_path)."""
import io
import os
import sys
from datetime import timedelta

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), os.pardir)))

from fypms import create_app, clock                      # noqa: E402
from manage import create_admin                          # noqa: E402

PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"
DOCX = b"PK\x03\x04" + b"\x00" * 40
LONG_ABSTRACT = ("This project builds a web based platform that lets students submit proposals, guides review them and "
                 "examiners evaluate the final thesis using configurable rubrics and weighted grading.")


class Api:
    """Thin wrapper over Flask's test client that handles the CSRF token like the browser front end does."""

    def __init__(self, app):
        self.app = app
        self.c = app.test_client()
        self.user = None
        self.csrf()

    def csrf(self):
        self.token = self.c.get("/api/auth/csrf").get_json()["csrf"]
        return self.token

    def _h(self):
        return {"X-CSRF-Token": self.token}

    def get(self, url, **kw):
        return self.c.get(url, **kw)

    def post(self, url, json=None, data=None, **kw):
        return self.c.post(url, json=json, data=data, headers=self._h(), **kw)

    def put(self, url, json=None, **kw):
        return self.c.put(url, json=json, headers=self._h(), **kw)

    def patch(self, url, json=None, **kw):
        return self.c.patch(url, json=json, headers=self._h(), **kw)

    def delete(self, url, **kw):
        return self.c.delete(url, headers=self._h(), **kw)

    def login(self, login, password="Passw0rd1"):
        r = self.post("/api/auth/login", json={"login": login, "password": password})
        if r.status_code == 200:
            self.token = r.get_json()["csrf"]
            self.user = r.get_json()["user"]
        return r

    def logout(self):
        return self.post("/api/auth/logout")


@pytest.fixture()
def app(tmp_path):
    application = create_app({
        "TESTING": True,
        "DATABASE": str(tmp_path / "test.db"),
        "UPLOAD_FOLDER": str(tmp_path / "uploads"),
        "SECRET_KEY": "test-secret",
    })
    yield application


@pytest.fixture()
def client(app):
    return Api(app)


def reg_payload(kind="student", n=1, **over):
    role = kind
    base = {"name": f"Test {role.title()} {chr(64 + n)}", "email": f"{role}{n}@college.edu",
            "identifier": {"student": f"1300012{n:04d}", "guide": f"EMP{n:03d}", "examiner": f"EXT{n:03d}"}[role],
            "role": role, "department": "CSE", "contact": f"98765{n:05d}", "password": "Passw0rd1"}
    base.update(over)
    return base


def pdf(name="file.pdf", content=PDF):
    return (io.BytesIO(content), name)


class World:
    """Builds users / data quickly through the real API."""

    def __init__(self, app):
        self.app = app
        self.clients = {}

    def new_client(self):
        return Api(self.app)

    def user(self, role, n=1, **over):
        key = (role, n)
        if key in self.clients:
            return self.clients[key]
        api = self.new_client()
        if role == "admin":
            with self.app.app_context():
                create_admin(self.app, f"Admin {chr(64 + n)}", f"admin{n}@college.edu", f"ADM{n:03d}", "9000000000", "Passw0rd1")
            email = f"admin{n}@college.edu"
        else:
            payload = reg_payload(role, n, **over)
            r = api.post("/api/auth/register", json=payload)
            assert r.status_code == 201, r.get_json()
            email = payload["email"]
        assert api.login(email).status_code == 200
        self.clients[key] = api
        return api

    def milestone(self, admin, name="Design", due=None, max_marks=10, allow_late=False, order=1):
        due = due or (clock.today() + timedelta(days=10)).isoformat()
        r = admin.post("/api/milestones", json={"name": name, "description": "d", "phase_order": order, "due_date": due,
                                                  "max_marks": max_marks, "allow_late": allow_late})
        assert r.status_code == 201, r.get_json()
        return r.get_json()["milestone"]

    def rubrics(self, admin):
        for name, mx, w in (("Implementation", 20, 60), ("Documentation", 10, 40)):
            assert admin.post("/api/rubrics", json={"name": name, "max_marks": mx, "weightage": w}).status_code == 201

    def proposal(self, student, title="Smart Attendance Tracker", guide_id=None, members="", abstract=LONG_ABSTRACT,
                 team="Team Alpha", domain="Web Development"):
        data = {"team_name": team, "title": title, "domain": domain, "abstract": abstract, "members": members,
                "document": pdf("synopsis.pdf")}
        if guide_id:
            data["preferred_guide_id"] = str(guide_id)
        return student.post("/api/proposals", data=data, content_type="multipart/form-data")

    def approved_project(self, title="Smart Attendance Tracker"):
        """student1 + guide1 + admin; returns (proposal dict, student, guide, admin)."""
        admin, guide, student = self.user("admin"), self.user("guide"), self.user("student")
        r = self.proposal(student, title=title, guide_id=guide.user["id"])
        assert r.status_code == 201, r.get_json()
        prop = r.get_json()["proposal"]
        rv = guide.post(f"/api/proposals/{prop['id']}/review", json={"status": "Approved", "remarks": "ok"})
        assert rv.status_code == 200, rv.get_json()
        return rv.get_json()["proposal"], student, guide, admin

    def submit_report(self, student, pid, mid, name="week1.pdf"):
        return student.post(f"/api/proposals/{pid}/reports",
                            data={"milestone_id": str(mid), "file": pdf(name), "notes": "weekly"},
                            content_type="multipart/form-data")

    def submit_final(self, student, pid, percent="8"):
        return student.post(f"/api/proposals/{pid}/final", data={"thesis": pdf("thesis.pdf"), "plagiarism": pdf("plag.pdf"),
                                                                  "plagiarism_percent": percent},
                            content_type="multipart/form-data")


@pytest.fixture()
def world(app):
    return World(app)
