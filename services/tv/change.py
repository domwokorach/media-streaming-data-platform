"""Change-versus-previous-period maths and viewing-time conversions.

Pure functions, no I/O. Missing data stays missing: None is never coerced to zero, a zero denominator yields no
percentage (rather than infinity or 0 %), and periods of different type, length or basis are reported as incomparable.
"""
import math
from datetime import date, timedelta

# Differences smaller than this (in percent) are reported as "flat" so rounding noise is not shown as movement.
FLAT_EPSILON_PCT = 0.05
PERIOD_DAYS = {"week": 7, "four_week": 28}


def _num(v) -> float | None:
    """A finite number, or None. Booleans and non-numeric values are treated as missing."""
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        return None
    return float(v)


def pct_change(current, previous) -> float | None:
    """((current - previous) / previous) * 100, or None when either value is missing or previous is zero."""
    c, p = _num(current), _num(previous)
    if c is None or p is None or p == 0:
        return None
    return ((c - p) / p) * 100


def compare(current, previous, *, comparable: bool = True, incomparable_reason: str | None = None) -> dict:
    """Absolute and percentage change with a direction (up | down | flat | unavailable) and the reason when unavailable."""
    c, p = _num(current), _num(previous)
    out = {"current": c, "previous": p, "absolute_change": None, "percent_change": None, "direction": "unavailable", "reason": None}
    if not comparable:
        out["reason"] = incomparable_reason or "The reporting periods are not comparable."
        return out
    if c is None or p is None:
        out["reason"] = "No figure for the current period." if c is None else "No figure for the previous period."
        return out
    out["absolute_change"] = c - p
    pct = pct_change(c, p)
    out["percent_change"] = pct
    if pct is None:
        out["reason"] = "The previous period is zero, so a percentage change is undefined."
        out["direction"] = "flat" if c == p else ("up" if c > p else "down")
        return out
    out["direction"] = "flat" if abs(pct) < FLAT_EPSILON_PCT else ("up" if pct > 0 else "down")
    return out


def previous_period(start: date, end: date, period_type: str) -> tuple[date, date]:
    """The immediately preceding period of the same type. week/four_week shift by their length; month by calendar month."""
    if period_type in PERIOD_DAYS:
        n = PERIOD_DAYS[period_type]
        return start - timedelta(days=n), end - timedelta(days=n)
    if period_type == "month":
        last = start - timedelta(days=1)
        return last.replace(day=1), last
    raise ValueError(f"unsupported period type {period_type!r}")


def comparability(a: dict, b: dict) -> tuple[bool, str | None]:
    """Whether two reporting periods can be compared: same type, same length, same measurement basis and universe."""
    if a.get("period_type") != b.get("period_type"):
        return False, "The periods have different types (for example weekly versus four-weekly)."
    la = (date.fromisoformat(a["period_end"]) - date.fromisoformat(a["period_start"])).days
    lb = (date.fromisoformat(b["period_end"]) - date.fromisoformat(b["period_start"])).days
    if la != lb:
        return False, "The periods have different lengths."
    if a.get("basis") != b.get("basis"):
        return False, "The periods use different measurement bases."
    if a.get("universe") != b.get("universe"):
        return False, "The periods use different audience universes."
    return True, None


def minutes_to_hours(minutes) -> float | None:
    m = _num(minutes)
    return None if m is None or m < 0 else m / 60


def weekly_minutes(avg_daily_minutes) -> float | None:
    """Average weekly minutes per person from the published average daily minutes (7 days)."""
    m = _num(avg_daily_minutes)
    return None if m is None or m < 0 else m * 7


def aggregate_viewing_hours(avg_daily_minutes, universe_size, days: int, per_person: bool = True) -> float | None:
    """Total viewing hours over `days`, only when the minutes are per person AND the matching universe size is known.

    Per-viewer minutes cannot be scaled by the universe, and without the universe nothing can be inferred, so both give None.
    """
    m, u = _num(avg_daily_minutes), _num(universe_size)
    if not per_person or m is None or u is None or m < 0 or u <= 0 or days <= 0:
        return None
    return m * u * days / 60
