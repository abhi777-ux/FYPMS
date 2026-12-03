"""Run the pytest suite and write docs/FYPMS_Test_Cases.xls (needs openpyxl + LibreOffice for the .xls conversion).

    python tests/generate_testcase_sheet.py
Test descriptions come from each test's docstring:  "<requirement> | <description> | <expected result>".
"""
import ast
import glob
import os
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from collections import OrderedDict

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill, Border, Side

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), os.pardir))
OUT_DIR = os.path.join(ROOT, "docs")
AREA = {"FR-1": "FR-1 Registration & Profile", "FR-2": "FR-2 Authentication", "FR-3": "FR-3 Proposal Submission",
        "FR-4": "FR-4 Review & Allocation", "FR-5": "FR-5 Milestone & Progress", "FR-6": "FR-6 Final Report & Evaluation",
        "EXT": "Extra features (notifications / dashboard)", "SEC": "Security", "DB": "Database", "UI": "Front-end wiring"}

MANUAL = [
    ("M-01", "UI", "Look & feel and responsive layout",
     "1. Run `python run.py` and open http://127.0.0.1:5000 in Chrome/Edge.\n2. Visit login, register, dashboard, proposal list, proposal detail, milestones pages.\n"
     "3. Resize the window to phone width (~390 px) or use browser dev-tools device mode; open the menu with the hamburger button.",
     "Pages are readable, aligned and consistent; no horizontal scrolling or overlapping text on phone width; hamburger menu opens/closes; status badges and progress bar are visible."),
    ("M-02", "FR-3 / FR-5 / FR-6", "File upload & download using the native file picker",
     "1. As a student, submit a proposal choosing a real PDF/DOCX with the 'Choose File' dialog.\n2. After approval, upload a weekly report and the final thesis + plagiarism PDFs.\n"
     "3. Click each document link as student, guide and examiner and open the downloaded file.\n4. Try choosing an .exe or a file larger than 10 MB.",
     "Valid files upload and download with the original name and open correctly; .exe / oversized files are rejected with a clear message and nothing is stored."),
    ("M-03", "FR-1 to FR-6", "End-to-end lifecycle with all four roles in a real browser",
     "1. Create admin with `python manage.py create-admin`, then `python manage.py seed-defaults`.\n2. Register a student, a guide and an examiner (use separate browser profiles/private windows).\n"
     "3. Student submits proposal -> guide approves -> student uploads reports for every milestone -> guide approves each -> student submits final report -> guide and examiner evaluate.\n"
     "4. Check the notification bell for each role and the final grade on the student's proposal page; sign out.",
     "Every step succeeds; each role sees only its own screens; notifications arrive; final grade = 60% internal + 40% external with the correct letter; sign-out returns to the login page."),
]


SELECTED = [   # the 27 automated cases listed in the sheet (the full suite still runs in pytest)
    "test_register_valid_roles", "test_register_duplicate_email", "test_register_duplicate_identifier", "test_register_weak_password",
    "test_login_with_email", "test_login_wrong_password", "test_account_lockout_after_failures", "test_logout_ends_session",
    "test_update_profile", "test_change_password",
    "test_submit_proposal_success", "test_submit_duplicate_title", "test_submit_invalid_file_extension",
    "test_similarity_score_flags_near_duplicate", "test_guide_approves_with_assignment", "test_guide_quota_exceeded",
    "test_submit_report_on_time", "test_submit_report_past_deadline_rejected", "test_guide_approves_report_with_marks", "test_submit_final_report",
    "test_full_evaluation_produces_weighted_grade", "test_evaluation_blocked_by_pending_milestones", "test_invalid_score_inputs",
    "test_csrf_required_on_post", "test_transaction_rolls_back_on_error", "test_every_api_call_in_js_has_a_backend_route",
    "test_seed_demo_profiles",
]


def collect_docstrings():
    info = OrderedDict()
    for path in sorted(glob.glob(os.path.join(ROOT, "tests", "test_*.py"))):
        mod = os.path.basename(path)[:-3]
        tree = ast.parse(open(path, encoding="utf-8").read())
        for node in tree.body:
            if isinstance(node, ast.FunctionDef) and node.name.startswith("test_"):
                doc = ast.get_docstring(node) or ""
                parts = [p.strip() for p in doc.split("|")]
                if len(parts) == 3:
                    info[(mod, node.name)] = parts
    order = {n: i for i, n in enumerate(SELECTED)}
    picked = sorted(((k, v) for k, v in info.items() if k[1] in order), key=lambda kv: order[kv[0][1]])
    assert len(picked) == len(SELECTED) <= 27, "SELECTED must name existing tests (max 27)"
    return OrderedDict(picked)


def run_pytest():
    xml = os.path.join(tempfile.mkdtemp(), "junit.xml")
    subprocess.run([sys.executable, "-m", "pytest", os.path.join(ROOT, "tests"), "-q", f"--junitxml={xml}"],
                   cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    results = {}
    for case in ET.parse(xml).getroot().iter("testcase"):
        mod = case.get("classname", "").split(".")[-1]
        fn = case.get("name").split("[")[0]
        bad = case.find("failure") is not None or case.find("error") is not None
        skipped = case.find("skipped") is not None
        r = results.setdefault((mod, fn), {"n": 0, "fail": 0, "skip": 0})
        r["n"] += 1
        r["fail"] += bad
        r["skip"] += skipped
    return results


def main():
    docs, results = collect_docstrings(), run_pytest()
    wb = Workbook()
    ws = wb.active
    ws.title = "Test Cases"
    head = ["Test Case ID", "Module / Requirement", "Test Type", "Test Description", "Test Function (pytest)", "Data Sets Run",
            "Expected Result", "Actual Result", "Status"]
    thin = Side(style="thin", color="999999")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    ws.append(["Final-Year Project Management System (FYPMS) - Test Cases"])
    ws.append(["27 automated cases (run by pytest; the repository holds a larger regression suite) + 3 manual cases (M-01..M-03) left for the tester."])
    ws.append([])
    ws.append(head)
    for c in ws[4]:
        c.font = Font(bold=True, color="FFFFFF"); c.fill = PatternFill("solid", fgColor="2B4A9A")
        c.alignment = Alignment(wrap_text=True, vertical="center"); c.border = border
    ws["A1"].font = Font(bold=True, size=14)
    passed = failed = total_runs = 0
    for i, ((mod, fn), (req, desc, exp)) in enumerate(docs.items(), start=1):
        r = results.get((mod, fn), {"n": 0, "fail": 0, "skip": 0})
        ok = r["n"] > 0 and r["fail"] == 0
        passed += ok; failed += (not ok); total_runs += r["n"]
        key = req.split()[0] if req.split()[0] in AREA else req.split("-")[0]
        area = AREA.get(req.split()[0], req)
        ws.append([f"TC-{i:03d}", area, "Automated", desc, f"{mod}.py::{fn}", r["n"], exp,
                   "As expected" if ok else "Deviation / not run", "Pass" if ok else "Fail"])
    for mid, area, title, steps, exp in MANUAL:
        ws.append([mid, area, "Manual", f"{title}\nSteps:\n{steps}", "-", "-", exp, "", "Manual - Pending"])
    for row in ws.iter_rows(min_row=5):
        for c in row:
            c.alignment = Alignment(wrap_text=True, vertical="top"); c.border = border
        if row[8].value == "Manual - Pending":
            row[8].fill = PatternFill("solid", fgColor="FFF0CF")
        elif row[8].value == "Pass":
            row[8].fill = PatternFill("solid", fgColor="D9F2E3")
        else:
            row[8].fill = PatternFill("solid", fgColor="FBE0DE")
    for col, w in zip("ABCDEFGHI", (11, 30, 11, 60, 44, 9, 52, 18, 16)):
        ws.column_dimensions[col].width = w
    ws.freeze_panes = "A5"

    s = wb.create_sheet("Summary")
    rows = [("Total test cases", len(docs) + len(MANUAL)), ("Automated test cases", len(docs)),
            ("Automated executions (incl. parametrised data sets)", total_runs), ("Automated - Pass", passed),
            ("Automated - Fail", failed), ("Manual - left for tester", len(MANUAL))]
    s.append(["Metric", "Count"])
    for r in rows:
        s.append(list(r))
    s.append([])
    s.append(["Module", "Automated cases"])
    counts = OrderedDict()
    for (mod, fn), (req, *_r) in docs.items():
        counts[AREA.get(req.split()[0], req)] = counts.get(AREA.get(req.split()[0], req), 0) + 1
    for k, v in counts.items():
        s.append([k, v])
    s["A1"].font = s["B1"].font = Font(bold=True)
    s.column_dimensions["A"].width = 52; s.column_dimensions["B"].width = 16

    os.makedirs(OUT_DIR, exist_ok=True)
    tmp = os.path.join(tempfile.mkdtemp(), "FYPMS_Test_Cases.xlsx")
    wb.save(tmp)
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if soffice:
        subprocess.run([soffice, "--headless", "--convert-to", "xls", "--outdir", OUT_DIR, tmp], check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        print("Written", os.path.join(OUT_DIR, "FYPMS_Test_Cases.xls"))
    else:
        shutil.copy(tmp, os.path.join(OUT_DIR, "FYPMS_Test_Cases.xlsx"))
        print("LibreOffice not found - wrote .xlsx instead (open it in Excel and Save As .xls)")
    print(f"automated cases={len(docs)} runs={total_runs} pass={passed} fail={failed}")


if __name__ == "__main__":
    main()
