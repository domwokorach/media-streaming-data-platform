"""Date-range presets, previous-period comparison and bucketing.

Dates are calendar dates in the display timezone (Europe/London); stored instants stay UTC.
Ranges are inclusive on both ends.
"""
import calendar
from dataclasses import dataclass
from datetime import date, datetime, timedelta

PRESETS = ["today", "yesterday", "this_week", "last_week", "this_month", "last_month", "last_30_days",
           "last_90_days", "this_year", "last_year", "custom"]
GRANULARITIES = ["day", "week", "month", "quarter", "year"]


@dataclass(frozen=True)
class Range:
    start: date
    end: date

    @property
    def days(self) -> int:
        return (self.end - self.start).days + 1

    def as_dict(self) -> dict:
        return {"start_date": self.start.isoformat(), "end_date": self.end.isoformat(), "days": self.days}


def today_in(tz_name: str, now: datetime | None = None) -> date:
    from .timeutil import utcnow, zone
    return (now or utcnow()).astimezone(zone(tz_name)).date()


def month_end(y: int, m: int) -> date:
    return date(y, m, calendar.monthrange(y, m)[1])


def resolve(preset: str, today: date, start: date | None = None, end: date | None = None) -> Range:
    """Resolve a preset (weeks run Monday-Sunday) to an inclusive date range."""
    if preset == "custom":
        if not start or not end:
            raise ValueError("custom range needs start_date and end_date")
        if end < start:
            raise ValueError("end_date is before start_date")
        if (end - start).days > 3660:
            raise ValueError("range too large (max 10 years)")
        return Range(start, end)
    monday = today - timedelta(days=today.weekday())
    first = today.replace(day=1)
    table = {
        "today": Range(today, today),
        "yesterday": Range(today - timedelta(days=1), today - timedelta(days=1)),
        "this_week": Range(monday, monday + timedelta(days=6)),
        "last_week": Range(monday - timedelta(days=7), monday - timedelta(days=1)),
        "this_month": Range(first, month_end(today.year, today.month)),
        "last_month": Range((first - timedelta(days=1)).replace(day=1), first - timedelta(days=1)),
        "last_30_days": Range(today - timedelta(days=29), today),
        "last_90_days": Range(today - timedelta(days=89), today),
        "this_year": Range(date(today.year, 1, 1), date(today.year, 12, 31)),
        "last_year": Range(date(today.year - 1, 1, 1), date(today.year - 1, 12, 31)),
    }
    if preset not in table:
        raise ValueError(f"unknown preset {preset!r}")
    return table[preset]


def _add_months(d: date, n: int) -> date:
    y, m = divmod(d.year * 12 + d.month - 1 + n, 12)
    return date(y, m + 1, 1)


def previous(r: Range) -> Range:
    """Previous comparable period: whole calendar months/years stay calendar-aligned, otherwise same length."""
    if r.start.day == 1 and r.end == month_end(r.end.year, r.end.month):
        months = (r.end.year - r.start.year) * 12 + r.end.month - r.start.month + 1
        start = _add_months(r.start, -months)
        return Range(start, r.start - timedelta(days=1))
    length = timedelta(days=r.days)
    return Range(r.start - length, r.start - timedelta(days=1))


def pct_change(current: float | None, prior: float | None) -> float | None:
    """Percentage change; None (shown as N/A) when either side is unavailable or the base is zero."""
    if current is None or prior is None or prior == 0:
        return None
    return round(100 * (current - prior) / abs(prior), 1)


def bucket_key(d: date, granularity: str) -> str:
    if granularity == "day":
        return d.isoformat()
    if granularity == "week":
        return (d - timedelta(days=d.weekday())).isoformat()  # Monday starts the week
    if granularity == "month":
        return f"{d.year}-{d.month:02d}"
    if granularity == "quarter":
        return f"{d.year}-Q{(d.month - 1) // 3 + 1}"
    if granularity == "year":
        return str(d.year)
    raise ValueError(f"unknown granularity {granularity!r}")


def buckets(r: Range, granularity: str) -> list[str]:
    """All bucket keys covering the range, in order, including empty ones."""
    seen: list[str] = []
    d = r.start
    while d <= r.end:
        k = bucket_key(d, granularity)
        if not seen or seen[-1] != k:
            seen.append(k)
        d += timedelta(days=1)
    return seen


def parse_date(value: str | None) -> date | None:
    return datetime.strptime(value, "%Y-%m-%d").date() if value else None
