"""Input validation helpers. Each function returns the cleaned value or raises ApiError(400)."""
import re
from datetime import date

from .utils import ApiError

EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")
NAME_RE = re.compile(r"^[A-Za-z][A-Za-z .'\-]{1,79}$")
IDENT_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9\-_/]{2,29}$")
PHONE_RE = re.compile(r"^\+?[0-9]{10,13}$")
ROLES_SELF = ("student", "guide", "examiner")     # admins are created with manage.py only


def _fail(field, message):
    raise ApiError(400, message, {field: message})


def text(data, field, label, min_len=1, max_len=200, required=True):
    value = data.get(field)
    if value is None or (isinstance(value, str) and not value.strip()):
        if required:
            _fail(field, f"{label} is required.")
        return ""
    if not isinstance(value, str):
        _fail(field, f"{label} must be text.")
    value = " ".join(value.split()) if max_len <= 200 else value.strip()
    if len(value) < min_len:
        _fail(field, f"{label} must be at least {min_len} characters.")
    if len(value) > max_len:
        _fail(field, f"{label} must be at most {max_len} characters.")
    return value


def name(data, field="name", label="Name"):
    value = text(data, field, label, 2, 80)
    if not NAME_RE.match(value):
        _fail(field, f"{label} may contain only letters, spaces and . ' -")
    return value


def email(data, field="email"):
    value = text(data, field, "Email", 5, 120).lower()
    if not EMAIL_RE.match(value):
        _fail(field, "Enter a valid email address.")
    return value


def identifier(data, field="identifier"):
    value = text(data, field, "University Roll No / Employee ID", 3, 30)
    if not IDENT_RE.match(value):
        _fail(field, "Roll No / Employee ID must be 3-30 letters, digits, - _ or /.")
    return value


def phone(data, field="contact"):
    value = text(data, field, "Contact number", 10, 14).replace(" ", "")
    if not PHONE_RE.match(value):
        _fail(field, "Contact number must be 10-13 digits (optional leading +).")
    return value


def password(data, field="password", label="Password"):
    value = data.get(field)
    if not isinstance(value, str) or not value:
        _fail(field, f"{label} is required.")
    if len(value) < 8:
        _fail(field, f"{label} must be at least 8 characters.")
    if len(value) > 128:
        _fail(field, f"{label} must be at most 128 characters.")
    if not (re.search(r"[A-Za-z]", value) and re.search(r"\d", value)):
        _fail(field, f"{label} must contain at least one letter and one digit.")
    return value


def role(data, field="role"):
    value = text(data, field, "Role", 1, 20).lower()
    if value not in ROLES_SELF:
        _fail(field, "Role must be student, guide or examiner.")
    return value


def integer(data, field, label, minimum=None, maximum=None, required=True):
    value = data.get(field)
    if value is None or value == "":
        if required:
            _fail(field, f"{label} is required.")
        return None
    if isinstance(value, bool):
        _fail(field, f"{label} must be a whole number.")
    try:
        number = int(str(value).strip())
    except ValueError:
        _fail(field, f"{label} must be a whole number.")
    if minimum is not None and number < minimum:
        _fail(field, f"{label} must be at least {minimum}.")
    if maximum is not None and number > maximum:
        _fail(field, f"{label} must be at most {maximum}.")
    return number


def number(data, field, label, minimum=None, maximum=None, required=True):
    value = data.get(field)
    if value is None or value == "":
        if required:
            _fail(field, f"{label} is required.")
        return None
    if isinstance(value, bool):
        _fail(field, f"{label} must be a number.")
    try:
        num = float(str(value).strip())
    except ValueError:
        _fail(field, f"{label} must be a number.")
    if num != num or num in (float("inf"), float("-inf")):
        _fail(field, f"{label} must be a finite number.")
    if minimum is not None and num < minimum:
        _fail(field, f"{label} must be at least {minimum:g}.")
    if maximum is not None and num > maximum:
        _fail(field, f"{label} must be at most {maximum:g}.")
    return num


def iso_date(data, field, label):
    value = text(data, field, label, 10, 10)
    try:
        date.fromisoformat(value)
    except ValueError:
        _fail(field, f"{label} must be a valid date (YYYY-MM-DD).")
    return value


def choice(data, field, label, options):
    value = text(data, field, label, 1, 40)
    for opt in options:
        if value.lower() == opt.lower():
            return opt
    _fail(field, f"{label} must be one of: {', '.join(options)}.")


def boolean(data, field, default=False):
    value = data.get(field, default)
    if isinstance(value, bool):
        return value
    if str(value).lower() in ("1", "true", "yes", "on"):
        return True
    if str(value).lower() in ("0", "false", "no", "off", ""):
        return False
    _fail(field, f"{field} must be true or false.")


def url_optional(data, field, label):
    value = text(data, field, label, 1, 300, required=False)
    if value and not re.match(r"^https?://[^\s]+$", value):
        _fail(field, f"{label} must start with http:// or https://")
    return value
