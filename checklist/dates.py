"""Date and time handling (Korea time)."""
import re
from datetime import date, datetime
from zoneinfo import ZoneInfo

KST = ZoneInfo("Asia/Seoul")
_TIME = re.compile(r"(\d{1,2}):(\d{2})")


def now_kst() -> datetime:
    return datetime.now(KST)


def today_kst() -> date:
    return now_kst().date()


def parse_date(text: str) -> date | None:
    """Only 'YYYY-MM-DD' counts as a date. None for any other format."""
    try:
        return date.fromisoformat((text or "").strip())
    except ValueError:
        return None


def parse_time(text: str) -> tuple[int, int] | None:
    """'HH:MM' → (hour, minute). '24:00', common in notices, is treated as 23:59 that day."""
    match = _TIME.fullmatch((text or "").strip())
    if not match:
        return None
    hour, minute = int(match[1]), int(match[2])
    if (hour, minute) == (24, 0):
        return 23, 59
    if hour > 23 or minute > 59:
        return None
    return hour, minute


def dday(target: date, today: date) -> str:
    diff = (target - today).days
    if diff > 0:
        return f"D-{diff}"
    if diff == 0:
        return "D-day"
    return f"지남(D+{-diff})"
