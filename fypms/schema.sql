-- FYPMS database schema (SQLite 3)
-- Every statement is idempotent, so init_db() can be run safely many times.

CREATE TABLE IF NOT EXISTS users (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    name            TEXT    NOT NULL,
    email           TEXT    NOT NULL UNIQUE COLLATE NOCASE,
    identifier      TEXT    NOT NULL UNIQUE COLLATE NOCASE,   -- University Roll Number / Employee ID
    role            TEXT    NOT NULL CHECK (role IN ('student', 'guide', 'examiner', 'admin')),
    department      TEXT    NOT NULL,
    contact         TEXT    NOT NULL,
    password_hash   TEXT    NOT NULL,
    max_groups      INTEGER NOT NULL DEFAULT 5 CHECK (max_groups BETWEEN 1 AND 20),
    is_active       INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    failed_attempts INTEGER NOT NULL DEFAULT 0,
    locked_until    TEXT,
    created_at      TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS proposals (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    code               TEXT UNIQUE,                       -- unique Proposal ID, e.g. PRP-2026-0001
    team_name          TEXT    NOT NULL,
    title              TEXT    NOT NULL,
    title_key          TEXT    NOT NULL UNIQUE,           -- normalised title: duplicate titles are rejected
    domain             TEXT    NOT NULL,
    abstract           TEXT    NOT NULL,
    document_path      TEXT    NOT NULL,
    document_name      TEXT    NOT NULL,
    leader_id          INTEGER NOT NULL REFERENCES users(id),
    preferred_guide_id INTEGER REFERENCES users(id),
    assigned_guide_id  INTEGER REFERENCES users(id),
    status             TEXT    NOT NULL DEFAULT 'Pending' CHECK (status IN ('Pending', 'Approved', 'Rejected')),
    remarks            TEXT,
    reviewed_by        INTEGER REFERENCES users(id),
    reviewed_at        TEXT,
    similarity_score   REAL    NOT NULL DEFAULT 0,
    similar_to_id      INTEGER REFERENCES proposals(id),
    submitted_at       TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS team_members (
    proposal_id INTEGER NOT NULL REFERENCES proposals(id) ON DELETE CASCADE,
    user_id     INTEGER NOT NULL REFERENCES users(id),
    PRIMARY KEY (proposal_id, user_id)
);

CREATE TABLE IF NOT EXISTS milestones (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT    NOT NULL UNIQUE COLLATE NOCASE,
    description TEXT    NOT NULL DEFAULT '',
    phase_order INTEGER NOT NULL DEFAULT 1 CHECK (phase_order >= 1),
    due_date    TEXT    NOT NULL,                         -- YYYY-MM-DD, inclusive
    max_marks   REAL    NOT NULL DEFAULT 10 CHECK (max_marks > 0 AND max_marks <= 100),
    allow_late  INTEGER NOT NULL DEFAULT 0 CHECK (allow_late IN (0, 1)),
    created_at  TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS progress_reports (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    proposal_id    INTEGER NOT NULL REFERENCES proposals(id) ON DELETE CASCADE,
    milestone_id   INTEGER NOT NULL REFERENCES milestones(id),
    file_path      TEXT    NOT NULL,
    file_name      TEXT    NOT NULL,
    source_link    TEXT,
    notes          TEXT,
    submitted_by   INTEGER NOT NULL REFERENCES users(id),
    submitted_at   TEXT    NOT NULL,
    is_late        INTEGER NOT NULL DEFAULT 0 CHECK (is_late IN (0, 1)),
    status         TEXT    NOT NULL DEFAULT 'Submitted' CHECK (status IN ('Submitted', 'Approved', 'Needs Revision')),
    guide_remarks  TEXT,
    marks          REAL,
    reviewed_by    INTEGER REFERENCES users(id),
    reviewed_at    TEXT
);

CREATE TABLE IF NOT EXISTS progress_log (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    proposal_id INTEGER NOT NULL REFERENCES proposals(id) ON DELETE CASCADE,
    actor_id    INTEGER REFERENCES users(id),
    event       TEXT NOT NULL,
    detail      TEXT NOT NULL DEFAULT '',
    created_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS final_reports (
    proposal_id        INTEGER PRIMARY KEY REFERENCES proposals(id) ON DELETE CASCADE,
    thesis_path        TEXT NOT NULL,
    thesis_name        TEXT NOT NULL,
    plagiarism_path    TEXT NOT NULL,
    plagiarism_name    TEXT NOT NULL,
    plagiarism_percent REAL CHECK (plagiarism_percent IS NULL OR (plagiarism_percent >= 0 AND plagiarism_percent <= 100)),
    submitted_by       INTEGER NOT NULL REFERENCES users(id),
    submitted_at       TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS rubrics (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    name      TEXT NOT NULL UNIQUE COLLATE NOCASE,
    max_marks REAL NOT NULL CHECK (max_marks > 0 AND max_marks <= 100),
    weightage REAL NOT NULL CHECK (weightage > 0 AND weightage <= 100)
);

CREATE TABLE IF NOT EXISTS evaluations (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    proposal_id    INTEGER NOT NULL REFERENCES proposals(id) ON DELETE CASCADE,
    evaluator_id   INTEGER NOT NULL REFERENCES users(id),
    evaluator_type TEXT NOT NULL CHECK (evaluator_type IN ('Internal', 'External')),
    remarks        TEXT,
    submitted_at   TEXT NOT NULL,
    UNIQUE (proposal_id, evaluator_id)
);

CREATE TABLE IF NOT EXISTS evaluation_scores (
    evaluation_id INTEGER NOT NULL REFERENCES evaluations(id) ON DELETE CASCADE,
    rubric_id     INTEGER NOT NULL REFERENCES rubrics(id),
    marks         REAL    NOT NULL CHECK (marks >= 0),
    PRIMARY KEY (evaluation_id, rubric_id)
);

CREATE TABLE IF NOT EXISTS grade_reports (
    proposal_id      INTEGER PRIMARY KEY REFERENCES proposals(id) ON DELETE CASCADE,
    internal_percent REAL NOT NULL,
    external_percent REAL NOT NULL,
    final_percent    REAL NOT NULL,
    grade            TEXT NOT NULL,
    generated_at     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS notifications (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    message    TEXT    NOT NULL,
    link       TEXT,
    is_read    INTEGER NOT NULL DEFAULT 0 CHECK (is_read IN (0, 1)),
    created_at TEXT    NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_proposals_status    ON proposals(status);
CREATE INDEX IF NOT EXISTS idx_proposals_leader    ON proposals(leader_id);
CREATE INDEX IF NOT EXISTS idx_proposals_pref      ON proposals(preferred_guide_id);
CREATE INDEX IF NOT EXISTS idx_proposals_assigned  ON proposals(assigned_guide_id);
CREATE INDEX IF NOT EXISTS idx_members_user        ON team_members(user_id);
CREATE INDEX IF NOT EXISTS idx_reports_proposal    ON progress_reports(proposal_id, milestone_id);
CREATE INDEX IF NOT EXISTS idx_notifications_user  ON notifications(user_id, is_read);
CREATE INDEX IF NOT EXISTS idx_log_proposal        ON progress_log(proposal_id);
