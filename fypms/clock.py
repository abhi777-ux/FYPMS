"""Single source of time for the application (easy to freeze in tests)."""
from datetime import datetime, timezone, date


def now() -> datetime:
    return datetime.now(timezone.utc)


def now_iso() -> str:
    return now().strftime("%Y-%m-%d %H:%M:%S")


def today() -> date:
    return now().date()
