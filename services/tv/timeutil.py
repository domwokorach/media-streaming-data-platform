"""UTC storage, Europe/London display."""
from datetime import datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except ZoneInfoNotFoundError:
        return ZoneInfo("Europe/London")


def to_local(airstamp: str | None, tz: str) -> tuple[str | None, str | None]:
    """Convert an ISO airstamp to (local date, local HH:MM) in the display timezone."""
    if not airstamp:
        return None, None
    try:
        dt = datetime.fromisoformat(airstamp.replace("Z", "+00:00"))
    except ValueError:
        return None, None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    local = dt.astimezone(zone(tz))
    return local.strftime("%Y-%m-%d"), local.strftime("%H:%M")
