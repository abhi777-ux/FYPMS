"""Default configuration for FYPMS. Every value can be overridden through create_app(test_config)
or through environment variables (FYPMS_DATABASE, FYPMS_UPLOAD_FOLDER, FYPMS_SECRET_KEY)."""
import os
from datetime import timedelta

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), os.pardir))


class Config:
    # --- storage -------------------------------------------------------------------------------
    DATABASE = os.environ.get("FYPMS_DATABASE", os.path.join(BASE_DIR, "instance", "fypms.db"))
    UPLOAD_FOLDER = os.environ.get("FYPMS_UPLOAD_FOLDER", os.path.join(BASE_DIR, "uploads"))
    MAX_CONTENT_LENGTH = 10 * 1024 * 1024          # 10 MB per request (proposal / report / thesis)

    # --- security ------------------------------------------------------------------------------
    SECRET_KEY = os.environ.get("FYPMS_SECRET_KEY")   # if None, a key file is created in instance/
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = os.environ.get("FYPMS_COOKIE_SECURE") == "1"   # set FYPMS_COOKIE_SECURE=1 when served over HTTPS
    PERMANENT_SESSION_LIFETIME = timedelta(hours=8)
    MAX_FAILED_LOGINS = 5
    LOCKOUT_MINUTES = 15

    # --- business rules ------------------------------------------------------------------------
    TEAM_MIN_SIZE = 1
    TEAM_MAX_SIZE = 4
    DEFAULT_GUIDE_QUOTA = 5
    SIMILARITY_ALERT_THRESHOLD = 50.0                 # percent; proposals at/above are flagged
    INTERNAL_WEIGHT = 0.6                             # share of the final grade given by the guide
    EXTERNAL_WEIGHT = 0.4                             # share given by the external examiner(s)
    PROPOSAL_EXTENSIONS = {"pdf", "doc", "docx", "txt"}
    REPORT_EXTENSIONS = {"pdf", "doc", "docx", "ppt", "pptx", "zip", "txt"}
    THESIS_EXTENSIONS = {"pdf"}

    # Grade bands used in the grade report: (minimum percent, grade)
    GRADE_BANDS = [(90, "O"), (80, "A+"), (70, "A"), (60, "B+"), (50, "B"), (40, "C"), (0, "F")]
