# Final-Year Project Management System (FYPMS)

A web application that manages final-year projects end to end: registration and login, proposal submission,
review and guide allocation, milestone tracking, final-report submission and weighted evaluation.
It implements the six functional requirements of the SRS plus five extras.

| Layer | Technology |
|---|---|
| Back end | Python 3 + Flask (JSON API under `/api`) |
| Database | SQLite (standard-library `sqlite3`, no ORM) |
| Front end | HTML, CSS and vanilla JavaScript single-page app (no build step, no CDN) |
| Tests | pytest regression suite + a 27-automated/3-manual test-case sheet + a test-case sheet (`docs/FYPMS_Test_Cases.xls`) |

## 1. Quick start

```bash
python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements.txt

python manage.py init-db             # creates instance/fypms.db (also done automatically on start-up)
python manage.py create-admin        # asks for name, email, employee ID, contact, password
python manage.py seed-defaults       # optional: 4 sample milestones and 5 rubrics (total weightage 100%)
python manage.py seed-demo           # optional: demo profiles (see section 1a) + the defaults above

python run.py                        # open http://127.0.0.1:5000
```

Administrators cannot self-register; they are created only with `manage.py create-admin`.
Students, guides and examiners register from the login page.

Optional environment variables: `FYPMS_DATABASE`, `FYPMS_UPLOAD_FOLDER`, `FYPMS_SECRET_KEY`, `FYPMS_HOST`, `FYPMS_PORT`, `FYPMS_DEBUG=1`.

### 1a. Demo profiles
The zip already contains `instance/fypms.db` filled by `python manage.py seed-demo` (re-run it any time; it never duplicates).

| Role | Login (email or ID) | Password |
|---|---|---|
| Admin | admin@fypms.edu / ADM001 | Admin@1234 |
| Guides | anita.sharma@fypms.edu (EMP101), rakesh.menon@fypms.edu (EMP102), sunita.rao@fypms.edu (EMP103) | Demo@1234 |
| Examiners | vikram.mehta@fypms.edu (EXT201), neha.kulkarni@fypms.edu (EXT202) | Demo@1234 |
| Students | abhinandan.das@fypms.edu (13000124145), riya.sen (…146), arjun.pal (…147), sneha.ghosh (…148), rahul.verma (…149), priya.nair (…150) @fypms.edu | Demo@1234 |

Change these passwords before any real use.

## 2. Roles and features

| Requirement | What it does | Who |
|---|---|---|
| FR-1 Registration & profile | Register with name, email, roll no / employee ID, role, department, contact, password; duplicate email/ID rejected; edit profile and change password (extra) | everyone |
| FR-2 Authentication | Login by email **or** ID, role-based access, logout, lock-out after 5 wrong passwords (15 min) | everyone |
| FR-3 Proposal submission | Team, title, domain, abstract, synopsis file, preferred guide; unique Proposal ID `PRP-YYYY-NNNN`; duplicate title blocked; similarity score against earlier proposals (extra) | student |
| FR-4 Review & allocation | Approve / reject with remarks and assign a guide; guide work-load quota enforced; admin can re-allocate | guide, admin |
| FR-5 Milestones & progress | Admin-defined milestones with deadlines (extra); students upload reports/code; late uploads blocked or flagged; guide evaluates with marks and remarks | admin, student, guide |
| FR-6 Final report & evaluation | Thesis PDF + plagiarism report; configurable weighted rubrics (extra); internal (guide) and external (examiner) scoring; final grade = 60 % internal + 40 % external | student, guide, examiner, admin |
| Extra: notifications | In-app notifications with unread badge | everyone |

Grade bands: O >= 90, A+ >= 80, A >= 70, B+ >= 60, B >= 50, C >= 40, otherwise F.

Typical flow: admin sets milestones and rubrics -> student submits proposal -> guide/admin approves and assigns guide ->
student uploads a report per milestone -> guide approves each -> student submits final report -> guide and examiner evaluate -> grade is published.

## 3. Project layout

```
FYPMS/
├── run.py, manage.py            start server / admin & setup commands
├── requirements.txt, pytest.ini
├── fypms/
│   ├── __init__.py              app factory, CSRF hook, security headers, JSON error handlers
│   ├── config.py, db.py, schema.sql, security.py, validators.py, similarity.py, utils.py, clock.py
│   ├── routes/                  auth.py, proposals.py, milestones.py, evaluation.py, misc.py
│   └── static/                  index.html, css/style.css, js/api.js, js/ui.js, js/app.js
├── tests/                       pytest suite + generate_testcase_sheet.py
├── docs/                        FYPMS_Test_Cases.xls, screenshots/
├── instance/                    SQLite database + generated secret key (created at run time)
└── uploads/                     uploaded files (random names)
```

## 4. Database and front-end/back-end connection

* Every request gets one SQLite connection (`flask.g`), configured with `foreign_keys=ON`, WAL journal and a 5 s busy timeout, and closed in the teardown hook.
* Writes run inside `transaction()` (`BEGIN IMMEDIATE ... COMMIT/ROLLBACK`), so a failed request never leaves partial data (uploaded files are removed too).
* All SQL uses bound parameters; uniqueness (email, ID, normalised project title, one evaluation per evaluator) and value ranges are also enforced by the schema.
* The browser talks to the server only through `fypms/static/js/api.js` (fetch + JSON/multipart + CSRF header). A test checks that every URL used by the JavaScript has a matching Flask route and HTTP method.
* Security: PBKDF2 password hashing, HttpOnly SameSite session cookie, CSRF token on every state-changing call, Content-Security-Policy (no inline scripts/styles), upload extension + content-signature checks, 10 MB limit, access-checked downloads, escaped output.

## 5. Running the tests

```bash
python -m pytest                       # full regression suite, uses a throw-away database per test
python tests/generate_testcase_sheet.py   # re-runs the suite and rewrites docs/FYPMS_Test_Cases.xls (needs LibreOffice for .xls)
```

`docs/FYPMS_Test_Cases.xls` lists 27 automated test cases (all passing; the repository's larger regression suite also runs under pytest) and **3 manual cases (M-01 to M-03)** that are left for you:
look-and-feel/responsive check, real file upload/download with the browser's file picker, and the complete four-role lifecycle.
Fill in the *Actual Result* and *Status* columns for those three rows after trying them.

## 6. Notes and limits

* Development server (`python run.py`) is for demos; for production use a WSGI server (e.g. `waitress`/`gunicorn`) behind HTTPS and set `SESSION_COOKIE_SECURE=True` in `config.py`.
* Similarity is a term-frequency cosine measure on title + abstract (a warning for reviewers, not a block). It is not a plagiarism checker; the plagiarism report is uploaded by the student.
* Passwords cannot be reset by e-mail (no mail server); an admin can create a new account or deactivate an old one.
