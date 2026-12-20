"""Deterministic relative-date resolver anchored to a meeting date.

Only resolves concrete dates stated in text (ISO dates, month/day, today/EOD,
tomorrow, day after tomorrow, weekday names). Vague timeframes like "next week"
or "soon" intentionally return None so the system never invents due dates.
"""

from __future__ import annotations

import re
from datetime import date, timedelta

WEEKDAYS: dict[str, int] = {
    "monday": 0,
    "mon": 0,
    "tuesday": 1,
    "tue": 1,
    "tues": 1,
    "wednesday": 2,
    "wed": 2,
    "thursday": 3,
    "thu": 3,
    "thur": 3,
    "thurs": 3,
    "friday": 4,
    "fri": 4,
    "saturday": 5,
    "sat": 5,
    "sunday": 6,
    "sun": 6,
}

MONTHS: dict[str, int] = {
    "january": 1,
    "jan": 1,
    "february": 2,
    "feb": 2,
    "march": 3,
    "mar": 3,
    "april": 4,
    "apr": 4,
    "may": 5,
    "june": 6,
    "jun": 6,
    "july": 7,
    "jul": 7,
    "august": 8,
    "aug": 8,
    "september": 9,
    "sep": 9,
    "sept": 9,
    "october": 10,
    "oct": 10,
    "november": 11,
    "nov": 11,
    "december": 12,
    "dec": 12,
}

_WEEKDAY_PATTERN = "|".join(sorted(WEEKDAYS.keys(), key=len, reverse=True))
_MONTH_PATTERN = "|".join(sorted(MONTHS.keys(), key=len, reverse=True))

_ISO_RE = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")
_MONTH_DAY_RE = re.compile(
    rf"\b(?:by|on|due|before)?\s*({_MONTH_PATTERN})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?(?:,?\s*(\d{{4}}))?\b",
    re.IGNORECASE,
)
_SLASH_DATE_RE = re.compile(
    r"\b(?:by|on|due|before)\s+(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?\b",
    re.IGNORECASE,
)
_DAY_AFTER_TOMORROW_RE = re.compile(r"\bday\s+after\s+tomorrow\b", re.IGNORECASE)
_TOMORROW_RE = re.compile(r"\b(?:by\s+|on\s+|due\s+)?tomorrow\b", re.IGNORECASE)
_TODAY_RE = re.compile(
    r"\b(?:today|tonight|this\s+evening|end\s+of\s+(?:the\s+)?day|eod|close\s+of\s+business|cob)\b",
    re.IGNORECASE,
)
_NEXT_WEEKDAY_RE = re.compile(
    rf"\b(?:by\s+|on\s+|due\s+|before\s+)?next\s+({_WEEKDAY_PATTERN})\b",
    re.IGNORECASE,
)
_THIS_WEEKDAY_RE = re.compile(
    rf"\b(?:by\s+|on\s+|due\s+|before\s+)?this\s+({_WEEKDAY_PATTERN})\b",
    re.IGNORECASE,
)
_BARE_WEEKDAY_RE = re.compile(
    rf"\b(?:by|on|due|before|for)\s+(?:the\s+)?({_WEEKDAY_PATTERN})\b",
    re.IGNORECASE,
)
_VAGUE_DATE_RE = re.compile(
    r"\b(?:next\s+week|this\s+week|later\s+this\s+week|next\s+month|sometime\s+soon|soon|asap|eventually)\b",
    re.IGNORECASE,
)


def _safe_date(year: int, month: int, day: int) -> date | None:
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _next_calendar_week_weekday(anchor: date, target_weekday: int) -> date:
    """Return the given weekday inside the Monday-Sunday week following anchor."""
    days_to_next_monday = 7 - anchor.weekday()
    return anchor + timedelta(days=days_to_next_monday + target_weekday)


def _upcoming_weekday(anchor: date, target_weekday: int, *, allow_today: bool = False) -> date:
    """Return the nearest upcoming occurrence of target_weekday."""
    delta = (target_weekday - anchor.weekday()) % 7
    if delta == 0 and not allow_today:
        delta = 7
    return anchor + timedelta(days=delta)


def resolve_due_date_with_phrase(text: str, meeting_date: date) -> tuple[str | None, str | None]:
    """Resolve a concrete date expression in text against meeting_date.

    Returns (iso_date, matched_phrase). Returns (None, None) when no concrete
    date is present, leaving vague phrases like 'next week' unresolved.
    """
    if not text:
        return None, None

    # 1. Explicit ISO date: 2026-12-24
    if match := _ISO_RE.search(text):
        raw = match.group(1)
        try:
            return date.fromisoformat(raw).isoformat(), raw
        except ValueError:
            pass

    # 2. Month name + day: Dec 24, December 24th, Jan 5, 2027
    if match := _MONTH_DAY_RE.search(text):
        month_name, day_str, year_str = match.group(1), match.group(2), match.group(3)
        month = MONTHS[month_name.lower()]
        day = int(day_str)
        if year_str:
            year = int(year_str)
        else:
            year = meeting_date.year
            # Roll across year boundary (e.g. Dec meeting referencing Jan 5).
            if month < meeting_date.month and (meeting_date.month - month) >= 6:
                year += 1
        parsed = _safe_date(year, month, day)
        if parsed:
            return parsed.isoformat(), match.group(0).strip()

    # 3. Numeric slash date after preposition: by 12/24 or due 12/24/2026
    if match := _SLASH_DATE_RE.search(text):
        month, day = int(match.group(1)), int(match.group(2))
        year_str = match.group(3)
        if year_str:
            year = int(year_str)
            if year < 100:
                year += 2000
        else:
            year = meeting_date.year
            if month < meeting_date.month and (meeting_date.month - month) >= 6:
                year += 1
        parsed = _safe_date(year, month, day)
        if parsed:
            return parsed.isoformat(), match.group(0).strip()

    # 4. Relative day offsets
    if match := _DAY_AFTER_TOMORROW_RE.search(text):
        return (meeting_date + timedelta(days=2)).isoformat(), match.group(0).strip()

    if match := _TOMORROW_RE.search(text):
        return (meeting_date + timedelta(days=1)).isoformat(), match.group(0).strip()

    if match := _TODAY_RE.search(text):
        return meeting_date.isoformat(), match.group(0).strip()

    # 5. Next / this / bare weekday
    if match := _NEXT_WEEKDAY_RE.search(text):
        target = WEEKDAYS[match.group(1).lower()]
        return _next_calendar_week_weekday(meeting_date, target).isoformat(), match.group(0).strip()

    if match := _THIS_WEEKDAY_RE.search(text):
        target = WEEKDAYS[match.group(1).lower()]
        return _upcoming_weekday(meeting_date, target, allow_today=True).isoformat(), match.group(0).strip()

    if match := _BARE_WEEKDAY_RE.search(text):
        target = WEEKDAYS[match.group(1).lower()]
        return _upcoming_weekday(meeting_date, target, allow_today=False).isoformat(), match.group(0).strip()

    return None, None


def resolve_due_date(text: str, meeting_date: date) -> str | None:
    """Return resolved ISO date (YYYY-MM-DD) or None if no concrete date is stated."""
    iso_date, _ = resolve_due_date_with_phrase(text, meeting_date)
    return iso_date


def has_vague_date(text: str) -> str | None:
    """Return the matched vague date phrase (e.g. 'next week') if present."""
    if match := _VAGUE_DATE_RE.search(text):
        return match.group(0).strip()
    return None
