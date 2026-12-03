"""Security, database-connection and front-end/back-end wiring tests."""
import os
import re
import sqlite3
import threading

import pytest

from fypms import create_app
from fypms.db import connect, init_db, get_db, transaction
from conftest import reg_payload

STATIC = os.path.join(os.path.dirname(__file__), os.pardir, "fypms", "static")


def read(*p):
    with open(os.path.join(STATIC, *p), encoding="utf-8") as fh:
        return fh.read()


# ------------------------------------------------------------------ security
def test_csrf_required_on_post(client):
    """SEC | POST without CSRF token | 403"""
    assert client.c.post("/api/auth/login", json={"login": "a", "password": "b"}).status_code == 403


def test_csrf_wrong_token_rejected(client):
    """SEC | POST with a wrong CSRF token | 403"""
    r = client.c.post("/api/auth/login", json={"login": "a", "password": "b"}, headers={"X-CSRF-Token": "forged"})
    assert r.status_code == 403


def test_csrf_not_required_for_get(client):
    """SEC | Safe GET requests need no CSRF token | 200"""
    assert client.c.get("/api/health").status_code == 200


def test_csrf_token_rotates_on_login_keeps_session_valid(world):
    """SEC | After login the new CSRF token works for state-changing calls | 200"""
    api = world.user("student")
    assert api.post("/api/notifications/read-all").status_code == 200


def test_security_headers_present(client):
    """SEC | CSP, nosniff and frame protection headers are sent | headers present"""
    h = client.get("/").headers
    assert "script-src 'self'" in h["Content-Security-Policy"] and h["X-Content-Type-Options"] == "nosniff"
    assert h["X-Frame-Options"] == "DENY"


def test_api_responses_not_cached(client):
    """SEC | API responses are not cacheable | Cache-Control no-store"""
    assert client.get("/api/health").headers["Cache-Control"] == "no-store"


def test_unknown_route_returns_json_404(client):
    """SEC | Unknown API URL returns JSON error | 404 JSON body"""
    r = client.get("/api/nothing")
    assert r.status_code == 404 and r.get_json()["ok"] is False


def test_wrong_method_returns_json_405(client):
    """SEC | Wrong HTTP method returns JSON error | 405"""
    assert client.c.delete("/api/health", headers={"X-CSRF-Token": client.token}).status_code == 405


def test_xss_payload_stored_verbatim_not_executed(world):
    """SEC | HTML in a title is stored as text (front end escapes on render) | API returns raw text, JSON content type"""
    s = world.user("student")
    r = world.proposal(s, title="<script>alert(1)</script> Project")
    assert r.status_code == 201 and r.content_type == "application/json"
    assert r.get_json()["proposal"]["title"].startswith("<script>")


def test_frontend_escapes_output():
    """SEC | Front end renders user data through esc() and never uses eval/document.write | no unsafe constructs"""
    js = read("js", "app.js") + read("js", "ui.js")
    assert "eval(" not in js and "document.write" not in js
    assert "function esc" in read("js", "ui.js")


def test_no_inline_script_or_style_in_html():
    """SEC | index.html has no inline scripts, handlers or styles (CSP compatible) | none found"""
    page = read("index.html")
    assert not re.search(r"<script(?![^>]*\bsrc=)", page) and not re.search(r"\son\w+=", page) and "style=" not in page
    assert "style=\"" not in read("js", "app.js")


def test_download_requires_login(client):
    """SEC | File downloads require authentication | 401"""
    assert client.get("/api/proposals/1/document").status_code == 401
    assert client.get("/api/reports/1/file").status_code == 401


def test_uploads_not_served_statically(client):
    """SEC | The uploads folder is not reachable by URL | 404"""
    assert client.get("/uploads/proposals/x.pdf").status_code == 404
    assert client.get("/static/../uploads").status_code in (404, 308)


def test_generic_500_hides_internals(app):
    """SEC | Unexpected errors return a generic JSON message without stack trace | 500 'Internal server error.'"""
    app.config["PROPAGATE_EXCEPTIONS"] = False

    @app.route("/api/boom")
    def boom():
        raise RuntimeError("secret detail")

    r = app.test_client().get("/api/boom")
    assert r.status_code == 500 and "secret" not in r.get_data(as_text=True)


# ------------------------------------------------------------------ database
def test_schema_created_with_all_tables(app):
    """DB | Application start creates every table | 12 expected tables exist"""
    names = {r[0] for r in connect(app.config["DATABASE"]).execute("SELECT name FROM sqlite_master WHERE type='table'")}
    expected = {"users", "proposals", "team_members", "milestones", "progress_reports", "progress_log", "final_reports",
                "rubrics", "evaluations", "evaluation_scores", "grade_reports", "notifications"}
    assert expected <= names


def test_init_db_is_idempotent(app):
    """DB | Re-running schema creation keeps existing data | row count unchanged"""
    c = connect(app.config["DATABASE"])
    c.execute("INSERT INTO rubrics (name, max_marks, weightage) VALUES ('R', 5, 5)")
    init_db(app.config["DATABASE"]); init_db(app.config["DATABASE"])
    assert c.execute("SELECT COUNT(*) FROM rubrics").fetchone()[0] == 1


def test_connection_pragmas(app):
    """DB | Connections enable foreign keys, WAL and busy timeout | PRAGMA values set"""
    c = connect(app.config["DATABASE"])
    assert c.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    assert c.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    assert c.execute("PRAGMA busy_timeout").fetchone()[0] == 5000


def test_foreign_key_enforced(app):
    """DB | Foreign keys are enforced | inserting a team member for a missing proposal fails"""
    c = connect(app.config["DATABASE"])
    with pytest.raises(sqlite3.IntegrityError):
        c.execute("INSERT INTO team_members (proposal_id, user_id) VALUES (999, 999)")


def test_check_constraints_enforced(app):
    """DB | CHECK constraints reject invalid roles / statuses | IntegrityError"""
    c = connect(app.config["DATABASE"])
    with pytest.raises(sqlite3.IntegrityError):
        c.execute("INSERT INTO users (name,email,identifier,role,department,contact,password_hash,created_at)"
                  " VALUES ('a','a@b.co','X1','hacker','d','c','h','t')")


def test_unique_title_key_enforced_at_db_level(world, app):
    """DB | Duplicate-title rule is enforced by a UNIQUE index, not only by code | direct insert fails"""
    world.proposal(world.user("student"))
    c = connect(app.config["DATABASE"])
    with pytest.raises(sqlite3.IntegrityError):
        c.execute("INSERT INTO proposals (team_name,title,title_key,domain,abstract,document_path,document_name,leader_id,submitted_at)"
                  " SELECT team_name,title,title_key,domain,abstract,document_path,document_name,leader_id,submitted_at FROM proposals")


def test_transaction_rolls_back_on_error(app):
    """DB | transaction() rolls everything back when an error occurs | no partial rows"""
    with app.app_context():
        db = get_db()
        with pytest.raises(RuntimeError):
            with transaction(db):
                db.execute("INSERT INTO rubrics (name, max_marks, weightage) VALUES ('Tmp', 5, 5)")
                raise RuntimeError("boom")
        assert db.execute("SELECT COUNT(*) FROM rubrics").fetchone()[0] == 0


def test_transaction_commits(app):
    """DB | transaction() commits on success | row visible from a second connection"""
    with app.app_context():
        with transaction(get_db()) as db:
            db.execute("INSERT INTO rubrics (name, max_marks, weightage) VALUES ('Tmp', 5, 5)")
    assert connect(app.config["DATABASE"]).execute("SELECT COUNT(*) FROM rubrics").fetchone()[0] == 1


def test_connection_closed_after_request(app):
    """DB | Request connection is closed in teardown | using it afterwards raises ProgrammingError"""
    captured = {}

    @app.route("/api/_conn")
    def _conn():
        captured["db"] = get_db()
        return "ok"

    app.test_client().get("/api/_conn")
    with pytest.raises(sqlite3.ProgrammingError):
        captured["db"].execute("SELECT 1")


def test_failed_request_leaves_no_partial_data(world, app):
    """DB | Rejected proposal (duplicate title) leaves no extra rows or files | counts unchanged"""
    s1, s2 = world.user("student", 1), world.user("student", 2)
    world.proposal(s1)
    before = connect(app.config["DATABASE"]).execute("SELECT COUNT(*) FROM team_members").fetchone()[0]
    assert world.proposal(s2).status_code == 409
    c = connect(app.config["DATABASE"])
    assert c.execute("SELECT COUNT(*) FROM team_members").fetchone()[0] == before
    assert len(os.listdir(os.path.join(app.config["UPLOAD_FOLDER"], "proposals"))) == 1


def test_concurrent_registrations_are_safe(app):
    """DB | 8 parallel registrations (separate connections) all succeed without 'database is locked' | 8 users stored"""
    results = []

    def worker(i):
        api = app.test_client()
        tok = api.get("/api/auth/csrf").get_json()["csrf"]
        r = api.post("/api/auth/register", json=reg_payload("student", i), headers={"X-CSRF-Token": tok})
        results.append(r.status_code)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(1, 9)]
    [t.start() for t in threads]; [t.join() for t in threads]
    assert results.count(201) == 8
    assert connect(app.config["DATABASE"]).execute("SELECT COUNT(*) FROM users").fetchone()[0] == 8


def test_concurrent_same_email_only_one_wins(app):
    """DB | Parallel registrations with the same email | exactly one 201, rest 409"""
    results = []

    def worker(i):
        api = app.test_client()
        tok = api.get("/api/auth/csrf").get_json()["csrf"]
        results.append(api.post("/api/auth/register", json=reg_payload("student", 1, identifier=f"ID{i:05d}"),
                                headers={"X-CSRF-Token": tok}).status_code)

    ts = [threading.Thread(target=worker, args=(i,)) for i in range(5)]
    [t.start() for t in ts]; [t.join() for t in ts]
    assert sorted(results) == [201, 409, 409, 409, 409]


def test_data_persists_across_app_restart(tmp_path):
    """DB | Data survives restarting the application | user still present with a fresh app instance"""
    cfg = {"TESTING": True, "DATABASE": str(tmp_path / "p.db"), "UPLOAD_FOLDER": str(tmp_path / "u"), "SECRET_KEY": "k"}
    a1 = create_app(cfg); c = a1.test_client(); tok = c.get("/api/auth/csrf").get_json()["csrf"]
    assert c.post("/api/auth/register", json=reg_payload("student"), headers={"X-CSRF-Token": tok}).status_code == 201
    a2 = create_app(cfg); c2 = a2.test_client(); tok = c2.get("/api/auth/csrf").get_json()["csrf"]
    r = c2.post("/api/auth/login", json={"login": "student1@college.edu", "password": "Passw0rd1"}, headers={"X-CSRF-Token": tok})
    assert r.status_code == 200


def test_secret_key_file_created_and_reused(tmp_path):
    """DB | Without SECRET_KEY a key file is generated once and reused | same key after restart"""
    cfg = {"DATABASE": str(tmp_path / "s.db"), "UPLOAD_FOLDER": str(tmp_path / "u"), "SECRET_KEY": None}
    k1 = create_app(cfg).config["SECRET_KEY"]
    assert k1 and create_app(cfg).config["SECRET_KEY"] == k1


def test_manage_create_admin_and_seed(tmp_path, monkeypatch):
    """DB | manage.py creates the admin and default milestones/rubrics | admin can log in; rubric weights total 100"""
    import manage
    db = str(tmp_path / "m.db")
    monkeypatch.setenv("FYPMS_DATABASE", db)
    monkeypatch.setenv("FYPMS_UPLOAD_FOLDER", str(tmp_path / "u"))
    try:
        assert manage.main(["create-admin", "--name", "Root Admin", "--email", "root@x.edu", "--id", "ROOT1",
                            "--contact", "9999999999", "--password", "Secret123"]) == 0
        assert manage.main(["create-admin", "--name", "Root Admin", "--email", "root@x.edu", "--id", "ROOT1",
                            "--contact", "9999999999", "--password", "Secret123"]) == 1      # duplicate refused
        assert manage.main(["seed-defaults"]) == 0
        c = sqlite3.connect(db)
        assert c.execute("SELECT SUM(weightage) FROM rubrics").fetchone()[0] == 100
        assert c.execute("SELECT COUNT(*) FROM milestones").fetchone()[0] == 4
        assert c.execute("SELECT role FROM users").fetchone()[0] == "admin"
    finally:
        monkeypatch.undo()


def test_manage_rejects_weak_admin_password(tmp_path):
    """DB | create_admin enforces password policy | ApiError raised"""
    import manage
    from fypms.utils import ApiError
    a = create_app({"DATABASE": str(tmp_path / "w.db"), "UPLOAD_FOLDER": str(tmp_path / "u"), "SECRET_KEY": "k"})
    with pytest.raises(ApiError):
        manage.create_admin(a, "Root Admin", "r@x.edu", "ROOT2", "9999999999", "weak")


# ------------------------------------------------------------------ front-end <-> back-end wiring
def test_index_page_served_with_assets(client):
    """UI | Root URL serves the SPA and every referenced asset | 200 for html, css and three scripts"""
    page = client.get("/")
    assert page.status_code == 200 and b"FYPMS" in page.data
    for url in re.findall(r'(?:src|href)="(/static/[^"]+)"', page.get_data(as_text=True)):
        assert client.get(url).status_code == 200, url


def _js_calls():
    """Every Api.<verb>("/api/...") call in app.js; dynamic parts (ids) are replaced by 7."""
    src = re.sub(r'\.getAttribute\("[^"]*"\)', ".attr", read("js", "app.js"))
    calls = []
    pattern = re.compile(r'Api\.(get|post|put|patch|del)\(\s*((?:"[^"]*"|[\w.\[\]()]+)(?:\s*\+\s*(?:"[^"]*"|[\w.\[\]()]+(?:\([^)]*\))?))*)')
    for m in pattern.finditer(src):
        parts = re.findall(r'"([^"]*)"|([\w.\[\]()]+(?:\([^)]*\))?)', m.group(2))
        url = "".join(lit if lit or not var else "7" for lit, var in parts)
        if url.startswith("/api/"):
            calls.append((m.group(1), url.split("?")[0]))
    return calls


def test_every_api_call_in_js_has_a_backend_route(app):
    """UI | Each URL the JavaScript calls maps to a Flask route with the right HTTP method | no dangling endpoints"""
    verb = {"get": "GET", "post": "POST", "put": "PUT", "patch": "PATCH", "del": "DELETE"}
    rules = [(re.sub(r"<[^>]+>", "[^/]+", r.rule), r.methods) for r in app.url_map.iter_rules()]
    calls = _js_calls()
    assert len(calls) >= 25
    for v, url in calls:
        assert any(re.fullmatch(rx, url) and verb[v] in meths for rx, meths in rules), (v, url)


def test_form_field_names_match_api(world):
    """UI | Field names used by the HTML forms are the ones the API expects | proposal posted with UI names succeeds"""
    src = read("js", "app.js")
    for name in ("team_name", "title", "domain", "preferred_guide_id", "members", "abstract", "document", "milestone_id",
                 "source_link", "thesis", "plagiarism", "plagiarism_percent", "current_password", "new_password"):
        assert f'name="{name}"' in src, name
    s = world.user("student")
    assert world.proposal(s).status_code == 201


def test_seed_demo_profiles(tmp_path):
    """DB | manage.py seed-demo adds demo admin, guides, examiners and students (repeatable) | users present, can log in, second run adds none"""
    import manage
    a = create_app({"DATABASE": str(tmp_path / "d.db"), "UPLOAD_FOLDER": str(tmp_path / "u"), "SECRET_KEY": "k"})
    assert manage.seed_demo(a) == len(manage.DEMO_USERS) and manage.seed_demo(a) == 0
    c = a.test_client(); tok = c.get("/api/auth/csrf").get_json()["csrf"]
    for login, pw in (("admin@fypms.edu", "Admin@1234"), ("EMP101", manage.DEMO_PASSWORD), ("13000124145", manage.DEMO_PASSWORD)):
        assert c.post("/api/auth/login", json={"login": login, "password": pw}, headers={"X-CSRF-Token": tok}).status_code == 200
    roles = [r[0] for r in connect(a.config["DATABASE"]).execute("SELECT DISTINCT role FROM users")]
    assert sorted(roles) == ["admin", "examiner", "guide", "student"]
