#!/usr/bin/env python3
"""Command-line management for FYPMS.

    python manage.py init-db                       create the SQLite database/tables (safe to repeat)
    python manage.py create-admin                  create an administrator (prompts for details)
    python manage.py seed-defaults                 add default milestones and evaluation rubrics
    python manage.py seed-demo                     add demo admin, guides, examiners, students + defaults
    python manage.py create-admin --name "Admin" --email a@x.com --id ADMIN1 --contact 9999999999 --password Secret123
"""
import argparse
import getpass
import sys

from fypms import clock, validators as v
from fypms import create_app
from fypms.db import get_db, init_db, transaction
from fypms.security import hash_password
from fypms.utils import ApiError

DEFAULT_MILESTONES = [
    ("Requirement Analysis", "SRS and problem definition", 1, 10),
    ("Design", "Architecture, DFD and database design", 2, 10),
    ("Implementation", "Coding and unit testing", 3, 20),
    ("Testing", "System testing and bug fixing", 4, 10),
]
DEFAULT_RUBRICS = [("Problem Understanding", 10, 15), ("Design & Implementation", 20, 35),
                   ("Testing & Results", 10, 20), ("Documentation", 10, 15), ("Presentation / Viva", 10, 15)]


def create_admin(app, name, email, ident, contact, password, department="Administration"):
    data = {"name": name, "email": email, "identifier": ident, "contact": contact, "password": password}
    with app.app_context():
        db = get_db()
        name, email = v.name(data), v.email(data)
        ident, contact, password = v.identifier(data), v.phone(data), v.password(data)
        if db.execute("SELECT 1 FROM users WHERE email = ? OR identifier = ?", (email, ident)).fetchone():
            raise ApiError(409, "An account with this email or ID already exists.")
        with transaction(db):
            db.execute("INSERT INTO users (name, email, identifier, role, department, contact, password_hash, created_at)"
                       " VALUES (?, ?, ?, 'admin', ?, ?, ?, ?)",
                       (name, email, ident, department, contact, hash_password(password), clock.now_iso()))


def seed_defaults(app):
    from datetime import timedelta
    with app.app_context():
        db = get_db()
        base = clock.today()
        with transaction(db):
            for i, (name, desc, order, marks) in enumerate(DEFAULT_MILESTONES, start=1):
                db.execute("INSERT OR IGNORE INTO milestones (name, description, phase_order, due_date, max_marks, allow_late, created_at)"
                           " VALUES (?, ?, ?, ?, ?, 0, ?)",
                           (name, desc, order, (base + timedelta(days=30 * i)).isoformat(), marks, clock.now_iso()))
            if db.execute("SELECT COUNT(*) FROM rubrics").fetchone()[0] == 0:
                db.executemany("INSERT INTO rubrics (name, max_marks, weightage) VALUES (?, ?, ?)", DEFAULT_RUBRICS)


DEMO_PASSWORD = "Demo@1234"
DEMO_USERS = [
    ("Admin Coordinator", "admin@fypms.edu", "ADM001", "admin", "Administration", "9000000001", "Admin@1234"),
    ("Dr. Anita Sharma", "anita.sharma@fypms.edu", "EMP101", "guide", "CSE", "9000000011", DEMO_PASSWORD),
    ("Prof. Rakesh Menon", "rakesh.menon@fypms.edu", "EMP102", "guide", "IT", "9000000012", DEMO_PASSWORD),
    ("Dr. Sunita Rao", "sunita.rao@fypms.edu", "EMP103", "guide", "CSE", "9000000013", DEMO_PASSWORD),
    ("Dr. Vikram Mehta", "vikram.mehta@fypms.edu", "EXT201", "examiner", "CSE", "9000000021", DEMO_PASSWORD),
    ("Dr. Neha Kulkarni", "neha.kulkarni@fypms.edu", "EXT202", "examiner", "ECE", "9000000022", DEMO_PASSWORD),
    ("Abhinandan Das", "abhinandan.das@fypms.edu", "13000124145", "student", "CSE", "9000000101", DEMO_PASSWORD),
    ("Riya Sen", "riya.sen@fypms.edu", "13000124146", "student", "CSE", "9000000102", DEMO_PASSWORD),
    ("Arjun Pal", "arjun.pal@fypms.edu", "13000124147", "student", "CSE", "9000000103", DEMO_PASSWORD),
    ("Sneha Ghosh", "sneha.ghosh@fypms.edu", "13000124148", "student", "IT", "9000000104", DEMO_PASSWORD),
    ("Rahul Verma", "rahul.verma@fypms.edu", "13000124149", "student", "IT", "9000000105", DEMO_PASSWORD),
    ("Priya Nair", "priya.nair@fypms.edu", "13000124150", "student", "CSE", "9000000106", DEMO_PASSWORD),
]


def seed_demo(app):
    """Insert demo profiles (admin, guides, examiners, students) plus default milestones/rubrics. Safe to repeat."""
    added = 0
    with app.app_context():
        db = get_db()
        with transaction(db):
            for name, email, ident, role, dept, contact, pw in DEMO_USERS:
                if db.execute("SELECT 1 FROM users WHERE email = ? OR identifier = ?", (email, ident)).fetchone():
                    continue
                db.execute("INSERT INTO users (name, email, identifier, role, department, contact, password_hash, created_at)"
                           " VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (name, email, ident, role, dept, contact, hash_password(pw), clock.now_iso()))
                added += 1
    seed_defaults(app)
    return added


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init-db")
    sub.add_parser("seed-defaults")
    sub.add_parser("seed-demo")
    ca = sub.add_parser("create-admin")
    for flag in ("--name", "--email", "--id", "--contact", "--password"):
        ca.add_argument(flag)
    args = parser.parse_args(argv)
    app = create_app()
    init_db(app.config["DATABASE"])
    if args.cmd == "init-db":
        print(f"Database ready at {app.config['DATABASE']}")
    elif args.cmd == "seed-demo":
        print(f"{seed_demo(app)} demo profiles added (guides/examiners/students password: {DEMO_PASSWORD}; admin: admin@fypms.edu / Admin@1234).")
    elif args.cmd == "seed-defaults":
        seed_defaults(app)
        print("Default milestones and rubrics added.")
    else:
        name = args.name or input("Admin name: ")
        email = args.email or input("Admin email: ")
        ident = args.id or input("Employee ID: ")
        contact = args.contact or input("Contact number: ")
        password = args.password or getpass.getpass("Password: ")
        try:
            create_admin(app, name, email, ident, contact, password)
        except ApiError as err:
            print(f"Error: {err.message}", file=sys.stderr)
            return 1
        print(f"Administrator {email} created.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
