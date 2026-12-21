from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")


def now_ist() -> datetime:
    return datetime.now(timezone.utc).astimezone(IST)


def today_ist() -> date:
    return now_ist().date()


def financial_year(d: date) -> str:
    """'2026-27' for any date from 1 April 2026 to 31 March 2027."""
    start = d.year if d.month >= 4 else d.year - 1
    return f"{start}-{str(start + 1)[-2:]}"


def fy_bounds(fy: str) -> tuple[date, date]:
    start = int(fy[:4])
    return date(start, 4, 1), date(start + 1, 3, 31)


def series_prefix(series_code: str, fy: str) -> str:
    return f"{series_code}-{fy}-"


def format_number(prefix: str, value: int) -> str:
    return f"{prefix}{value:04d}"
