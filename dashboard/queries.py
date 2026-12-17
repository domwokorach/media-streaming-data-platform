"""Read-only local analytics queries; never initialise or modify the event store."""
import json
import sqlite3
from contextlib import closing, contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen


@contextmanager
def reader(path: str):
    file = Path(path).expanduser().resolve()
    if not file.is_file():
        yield None
        return
    with closing(sqlite3.connect(file.as_uri() + "?mode=ro", uri=True, timeout=5)) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")  # One consistent snapshot for the dashboard.
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {"inbox", "viewing_events", "rejected_events"}.issubset(tables):
            yield None
        else:
            yield db


def filters(path: str) -> dict:
    with reader(path) as db:
        if db is None:
            return {"regions": [], "devices": []}
        return {
            "regions": [r[0] for r in db.execute("SELECT DISTINCT region FROM viewing_events ORDER BY region")],
            "devices": [r[0] for r in db.execute("SELECT DISTINCT device_type FROM viewing_events ORDER BY device_type")],
        }


def snapshot(path: str, region: str | None = None, device: str | None = None) -> dict:
    """Aggregate processed events. Queue and rejection counts are always platform-wide."""
    result = {
        "ready": False, "events": 0, "viewers": 0, "watch_seconds": 0, "errors": 0,
        "ads": 0, "latest_event": None, "pending": 0, "rejected": 0,
        "programmes": [], "devices": [], "regions": [], "timeline": [], "recent": [],
    }
    clauses, params = [], []
    if region is not None:
        clauses.append("region = ?")
        params.append(region)
    if device is not None:
        clauses.append("device_type = ?")
        params.append(device)
    where = " WHERE " + " AND ".join(clauses) if clauses else ""
    with reader(path) as db:
        if db is None:
            return result
        result["ready"] = True
        result.update(dict(db.execute("""SELECT COUNT(*) AS events,
            COUNT(DISTINCT CASE WHEN event_type='playback_started' THEN viewer_id END) AS viewers,
            COALESCE(SUM(CASE WHEN event_type='playback_ended' THEN watch_seconds ELSE 0 END),0) AS watch_seconds,
            COUNT(CASE WHEN event_type='playback_error' THEN 1 END) AS errors,
            COUNT(CASE WHEN event_type='ad_impression' THEN 1 END) AS ads,
            MAX(timestamp) AS latest_event FROM viewing_events""" + where, params).fetchone()))
        result["pending"] = db.execute("SELECT COUNT(*) FROM inbox").fetchone()[0]
        result["rejected"] = db.execute("SELECT COUNT(*) FROM rejected_events").fetchone()[0]
        result["programmes"] = [dict(r) for r in db.execute("""SELECT programme_id AS programme,
            COUNT(*) AS events,
            COUNT(DISTINCT CASE WHEN event_type='playback_started' THEN viewer_id END) AS viewers,
            SUM(CASE WHEN event_type='playback_ended' THEN watch_seconds ELSE 0 END) AS watch_seconds
            FROM viewing_events""" + where + " GROUP BY programme_id ORDER BY viewers DESC, programme LIMIT 20", params)]
        for key, column in (("devices", "device_type"), ("regions", "region")):
            result[key] = [dict(r) for r in db.execute(
                f"SELECT {column} AS category, COUNT(*) AS events FROM viewing_events" + where
                + f" GROUP BY {column} ORDER BY events DESC, category LIMIT 20", params)]
        # Most recent 60 distinct event-time minute buckets, displayed chronologically.
        result["timeline"] = [dict(r) for r in db.execute("""SELECT substr(timestamp,1,16) AS minute,
            COUNT(*) AS events, COUNT(CASE WHEN event_type='playback_error' THEN 1 END) AS errors
            FROM viewing_events""" + where + " GROUP BY minute ORDER BY minute DESC LIMIT 60", params)][::-1]
        result["recent"] = [dict(r) for r in db.execute("""SELECT timestamp, programme_id, event_type,
            device_type, region, watch_seconds FROM viewing_events""" + where
            + " ORDER BY timestamp DESC, event_id DESC LIMIT 25", params)]
    return result


def tv_schedule(path: str, limit: int = 200) -> dict:
    """Read the TVmaze schedule table if present; metadata only, not audience data."""
    result = {"ready": False, "rows": [], "channels": [], "genres": [], "fetched_at": None}
    with reader(path) as db:
        if db is None:
            return result
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='tv_schedule'").fetchone():
            return result
        result["ready"] = True
        result["rows"] = [dict(r) for r in db.execute(
            """SELECT airdate, airtime, channel, programme, episode, season, number, runtime,
            genres, rating FROM tv_schedule ORDER BY airstamp, channel LIMIT ?""", (limit,))]
        result["channels"] = [dict(r) for r in db.execute(
            """SELECT COALESCE(channel,'Unknown') AS channel, COUNT(*) AS broadcasts
            FROM tv_schedule GROUP BY 1 ORDER BY broadcasts DESC, channel LIMIT 15""")]
        counts: dict[str, int] = {}
        for (genres,) in db.execute("SELECT genres FROM tv_schedule WHERE genres != ''"):
            for g in genres.split(","):
                counts[g] = counts.get(g, 0) + 1
        result["genres"] = [{"genre": g, "broadcasts": n}
                            for g, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))]
        result["fetched_at"] = db.execute("SELECT MAX(fetched_at) FROM tv_schedule").fetchone()[0]
    return result


def api_healthy(base_url: str) -> bool:
    """Probe API liveness, not pipeline health or a measured availability SLO."""
    try:
        with urlopen(base_url.rstrip("/") + "/healthz", timeout=2) as response:
            return response.status == 200 and json.load(response).get("status") == "ok"
    except (OSError, URLError, ValueError, AttributeError):
        return False


def api_json(base_url: str, path: str, timeout: float = 3) -> dict | None:
    """GET a JSON document from the platform API. Returns None when it is unreachable or invalid; never raises."""
    try:
        with urlopen(base_url.rstrip("/") + path, timeout=timeout) as response:  # noqa: S310  # nosec B310 - operator-configured http(s) URL
            data = json.load(response)
            return data if isinstance(data, dict) else None
    except (OSError, URLError, ValueError, AttributeError):
        return None


def quality_checks(path: str, now: datetime | None = None) -> list[dict]:
    """Data quality checks over processed events, read-only. Empty when there is no store."""
    now = now or datetime.now(timezone.utc)
    future = (now + timedelta(minutes=5)).isoformat()
    with reader(path) as db:
        if db is None:
            return []
        total = db.execute("SELECT COUNT(*) FROM viewing_events").fetchone()[0]
        rejected = db.execute("SELECT COUNT(*) FROM rejected_events").fetchone()[0]
        checks = [
            ("Required fields present", "viewer, programme and region are non-empty",
             "SELECT COUNT(*) FROM viewing_events WHERE COALESCE(viewer_id,'')='' "
             "OR COALESCE(programme_id,'')='' OR COALESCE(region,'')=''"),
            ("Watch time only on playback_ended", "other event types carry 0 seconds",
             "SELECT COUNT(*) FROM viewing_events WHERE event_type<>'playback_ended' "
             "AND watch_seconds<>0"),
            ("Watch time within 0-86,400 seconds", "per-event bound from the contract",
             "SELECT COUNT(*) FROM viewing_events WHERE watch_seconds<0 OR watch_seconds>86400"),
            ("Known device types", "smart_tv, mobile, web or tablet",
             "SELECT COUNT(*) FROM viewing_events WHERE device_type NOT IN "
             "('smart_tv','mobile','web','tablet')"),
        ]
        results = []
        for name, rule, sql in checks:
            failing = db.execute(sql).fetchone()[0]
            results.append({"check": name, "rule": rule, "failing_rows": failing,
                            "rows_checked": total, "passed": failing == 0})
        failing = db.execute("SELECT COUNT(*) FROM viewing_events WHERE timestamp > ?",
                             (future,)).fetchone()[0]
        results.append({"check": "No future event times", "rule": "at most 5 minutes ahead",
                        "failing_rows": failing, "rows_checked": total, "passed": failing == 0})
        share = rejected / (total + rejected) if total + rejected else 0.0
        results.append({"check": "Rejected share at most 1%", "rule": "rejected / received",
                        "failing_rows": rejected, "rows_checked": total + rejected,
                        "passed": share <= 0.01})
        return results
