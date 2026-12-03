"""FR-1 Registration & profile, FR-2 Authentication. Docstring format: requirement | description | expected."""
import pytest

from conftest import reg_payload


# ------------------------------------------------------------------ FR-1 registration
@pytest.mark.parametrize("role", ["student", "guide", "examiner"])
def test_register_valid_roles(client, role):
    """FR-1 | Register a user with valid details for each self-service role | 201 and profile returned without password"""
    r = client.post("/api/auth/register", json=reg_payload(role))
    assert r.status_code == 201
    user = r.get_json()["user"]
    assert user["role"] == role and "password_hash" not in user and "password" not in user


def test_register_admin_role_rejected(client):
    """FR-1 | Admin role cannot be chosen at registration | 400 validation error"""
    r = client.post("/api/auth/register", json=reg_payload("student", role="admin"))
    assert r.status_code == 400 and "role" in r.get_json()["fields"]


def test_register_duplicate_email(client):
    """FR-1 | Registering an already-used email | 409 'email already registered'"""
    client.post("/api/auth/register", json=reg_payload("student", 1))
    r = client.post("/api/auth/register", json=reg_payload("student", 2, email="STUDENT1@college.edu"))
    assert r.status_code == 409 and "email" in r.get_json()["fields"]


def test_register_duplicate_identifier(client):
    """FR-1 | Registering an already-used Roll No / Employee ID | 409 'ID already registered'"""
    client.post("/api/auth/register", json=reg_payload("student", 1))
    r = client.post("/api/auth/register", json=reg_payload("student", 2, identifier="13000120001"))
    assert r.status_code == 409 and "identifier" in r.get_json()["fields"]


@pytest.mark.parametrize("field", ["name", "email", "identifier", "role", "department", "contact", "password"])
def test_register_missing_field(client, field):
    """FR-1 | Each mandatory registration field is required | 400 naming the missing field"""
    payload = reg_payload("student")
    payload.pop(field)
    r = client.post("/api/auth/register", json=payload)
    assert r.status_code == 400 and field in r.get_json()["fields"]


@pytest.mark.parametrize("field,value", [
    ("email", "not-an-email"), ("email", "a@b"), ("name", "A"), ("name", "John123"), ("contact", "12345"),
    ("contact", "98765abcde"), ("identifier", "ab"), ("identifier", "bad id!"), ("department", "x"),
])
def test_register_invalid_values(client, field, value):
    """FR-1 | Invalid email / name / contact / ID / department formats are rejected | 400 with field error"""
    r = client.post("/api/auth/register", json=reg_payload("student", **{field: value}))
    assert r.status_code == 400 and field in r.get_json()["fields"]


@pytest.mark.parametrize("pw", ["short1", "allletters", "12345678", "a" * 129 + "1"])
def test_register_weak_password(client, pw):
    """FR-1 | Weak passwords (short, no digit, no letter, too long) are rejected | 400 password error"""
    r = client.post("/api/auth/register", json=reg_payload("student", password=pw))
    assert r.status_code == 400 and "password" in r.get_json()["fields"]


def test_register_non_json_body(client):
    """FR-1 | Registration with a non-JSON body | 400 error"""
    r = client.c.post("/api/auth/register", data="plain", headers={"X-CSRF-Token": client.token})
    assert r.status_code == 400


def test_password_is_hashed_in_database(client, app):
    """FR-1 | Password is never stored in plain text | stored value is a salted hash"""
    from fypms.db import connect
    client.post("/api/auth/register", json=reg_payload("student"))
    row = connect(app.config["DATABASE"]).execute("SELECT password_hash FROM users").fetchone()
    assert "Passw0rd1" not in row[0] and row[0].startswith("pbkdf2:")


def test_sql_injection_in_registration_is_inert(client, app):
    """FR-1 | SQL-injection text in a field is treated as data | rejected by validation, tables intact"""
    r = client.post("/api/auth/register", json=reg_payload("student", name="x'); DROP TABLE users;--"))
    assert r.status_code == 400
    from fypms.db import connect
    assert connect(app.config["DATABASE"]).execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0


# ------------------------------------------------------------------ FR-2 login
def test_login_with_email(world):
    """FR-2 | Login with email and correct password | 200 and session established"""
    api = world.user("student")
    assert api.get("/api/auth/me").get_json()["user"]["role"] == "student"


def test_login_with_user_id(client):
    """FR-2 | Login using the University Roll No / Employee ID instead of email | 200"""
    client.post("/api/auth/register", json=reg_payload("guide"))
    assert client.login("EMP001").status_code == 200


def test_login_wrong_password(client):
    """FR-2 | Wrong password | 401 'Invalid credentials'"""
    client.post("/api/auth/register", json=reg_payload("student"))
    r = client.login("student1@college.edu", "Wrong1234")
    assert r.status_code == 401 and r.get_json()["error"] == "Invalid credentials."


def test_login_unknown_user_same_message(client):
    """FR-2 | Unknown user gives the same message as wrong password | 401 identical text (no user enumeration)"""
    client.post("/api/auth/register", json=reg_payload("student"))
    a = client.login("nobody@college.edu").get_json()["error"]
    b = client.login("student1@college.edu", "Wrong1234").get_json()["error"]
    assert a == b


@pytest.mark.parametrize("payload", [{}, {"login": "x"}, {"password": "x"}, {"login": "", "password": ""}, {"login": 5, "password": 6}])
def test_login_missing_fields(client, payload):
    """FR-2 | Login with missing or malformed fields | 400"""
    assert client.post("/api/auth/login", json=payload).status_code == 400


def test_login_sql_injection_attempt(client):
    """FR-2 | SQL-injection string as login | 401, no authentication bypass"""
    client.post("/api/auth/register", json=reg_payload("student"))
    r = client.post("/api/auth/login", json={"login": "' OR '1'='1", "password": "' OR '1'='1"})
    assert r.status_code == 401


def test_account_lockout_after_failures(client):
    """FR-2 | 5 consecutive wrong passwords lock the account | 6th attempt (even correct) returns 429"""
    client.post("/api/auth/register", json=reg_payload("student"))
    for _ in range(5):
        assert client.login("student1@college.edu", "Bad12345").status_code == 401
    assert client.login("student1@college.edu").status_code == 429


def test_lockout_expires(client, app):
    """FR-2 | Lock expires after the lockout period | login succeeds again"""
    from fypms.db import connect
    client.post("/api/auth/register", json=reg_payload("student"))
    for _ in range(5):
        client.login("student1@college.edu", "Bad12345")
    conn = connect(app.config["DATABASE"])
    conn.execute("UPDATE users SET locked_until = '2000-01-01 00:00:00'")
    assert client.login("student1@college.edu").status_code == 200


def test_successful_login_resets_failure_counter(client):
    """FR-2 | A successful login resets earlier failed attempts | 4 failures + success + 4 failures does not lock"""
    client.post("/api/auth/register", json=reg_payload("student"))
    for _ in range(4):
        client.login("student1@college.edu", "Bad12345")
    assert client.login("student1@college.edu").status_code == 200
    for _ in range(4):
        client.login("student1@college.edu", "Bad12345")
    assert client.login("student1@college.edu").status_code == 200


def test_logout_ends_session(world):
    """FR-2 | Logout invalidates the session | /me returns no user and protected API returns 401"""
    api = world.user("student")
    api.logout()
    assert api.get("/api/auth/me").get_json()["user"] is None
    assert api.get("/api/proposals").status_code == 401


def test_protected_endpoint_requires_login(client):
    """FR-2 | Unauthenticated access to protected endpoints | 401 'Please sign in'"""
    for url in ("/api/proposals", "/api/notifications", "/api/dashboard", "/api/milestones", "/api/users"):
        assert client.get(url).status_code == 401


@pytest.mark.parametrize("role,url", [("student", "/api/users"), ("guide", "/api/users"), ("examiner", "/api/users")])
def test_admin_endpoints_forbidden_for_other_roles(world, role, url):
    """FR-2 | Unauthorised role access to an admin-only endpoint | 403"""
    assert world.user(role).get(url).status_code == 403


def test_deactivated_user_cannot_login(world):
    """FR-2 | Deactivated account | login returns 401 and an existing session is dropped"""
    admin, student = world.user("admin"), world.user("student")
    uid = student.user["id"]
    assert admin.patch(f"/api/users/{uid}", json={"is_active": False}).status_code == 200
    assert student.get("/api/proposals").status_code == 401
    assert world.new_client().login("student1@college.edu").status_code == 401


def test_session_cookie_flags(world):
    """FR-2 | Session cookie is HttpOnly and SameSite=Lax | flags present on Set-Cookie"""
    api = world.new_client()
    world.user("student")
    r = api.post("/api/auth/login", json={"login": "student1@college.edu", "password": "Passw0rd1"})
    cookie = r.headers.get("Set-Cookie", "")
    assert "HttpOnly" in cookie and "SameSite=Lax" in cookie


# ------------------------------------------------------------------ profile management
def test_update_profile(world):
    """FR-1 | Edit own name, department and contact | 200 and values updated"""
    api = world.user("student")
    r = api.put("/api/profile", json={"name": "New Name", "department": "ECE", "contact": "9123456789"})
    assert r.status_code == 200 and r.get_json()["user"]["department"] == "ECE"
    assert api.get("/api/auth/me").get_json()["user"]["name"] == "New Name"


def test_update_profile_validation(world):
    """FR-1 | Profile update with invalid contact | 400"""
    assert world.user("student").put("/api/profile", json={"name": "Ok Name", "department": "CSE", "contact": "1"}).status_code == 400


def test_profile_requires_login(client):
    """FR-1 | Profile update without login | 401"""
    assert client.put("/api/profile", json={}).status_code == 401


def test_change_password(world):
    """FR-1 | Change password with correct current password | 200 and new password works for login"""
    api = world.user("student")
    assert api.post("/api/profile/password", json={"current_password": "Passw0rd1", "new_password": "NewPass123"}).status_code == 200
    assert world.new_client().login("student1@college.edu", "Passw0rd1").status_code == 401
    assert world.new_client().login("student1@college.edu", "NewPass123").status_code == 200


def test_change_password_wrong_current(world):
    """FR-1 | Change password with wrong current password | 400"""
    r = world.user("student").post("/api/profile/password", json={"current_password": "nope", "new_password": "NewPass123"})
    assert r.status_code == 400


def test_change_password_weak_or_same(world):
    """FR-1 | New password weak or identical to current | 400"""
    api = world.user("student")
    assert api.post("/api/profile/password", json={"current_password": "Passw0rd1", "new_password": "abc"}).status_code == 400
    assert api.post("/api/profile/password", json={"current_password": "Passw0rd1", "new_password": "Passw0rd1"}).status_code == 400


# ------------------------------------------------------------------ admin user management / directory
def test_admin_updates_guide_quota(world):
    """FR-4 | Admin sets a guide's work-load quota | 200 and quota stored"""
    admin, guide = world.user("admin"), world.user("guide")
    r = admin.patch(f"/api/users/{guide.user['id']}", json={"max_groups": 2})
    assert r.status_code == 200 and r.get_json()["user"]["max_groups"] == 2


def test_quota_only_for_guides(world):
    """FR-4 | Quota change on a non-guide | 400"""
    admin, student = world.user("admin"), world.user("student")
    assert admin.patch(f"/api/users/{student.user['id']}", json={"max_groups": 2}).status_code == 400


def test_admin_cannot_deactivate_self(world):
    """FR-2 | Admin deactivating own account | 409"""
    admin = world.user("admin")
    assert admin.patch(f"/api/users/{admin.user['id']}", json={"is_active": False}).status_code == 409


def test_update_unknown_user(world):
    """FR-2 | Update of a non-existent user | 404"""
    assert world.user("admin").patch("/api/users/9999", json={"is_active": False}).status_code == 404


def test_guides_directory_lists_load(world):
    """FR-3 | Guide directory shows active guides with current load | list contains guide with load 0"""
    guide, student = world.user("guide"), world.user("student")
    guides = student.get("/api/guides").get_json()["guides"]
    assert guides[0]["id"] == guide.user["id"] and guides[0]["load"] == 0


def test_health_endpoint(client):
    """DB | Health endpoint performs a real database query | 200 healthy"""
    assert client.get("/api/health").get_json()["status"] == "healthy"
