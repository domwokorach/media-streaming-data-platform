"""Local adapter: the SQLite event store and the ingestion API on this machine."""

import json
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from urllib.error import URLError
from urllib.request import urlopen

from dashboard.adapters import Measurement, unavailable
from dashboard.queries import quality_checks, snapshot

SOURCE_DB = "local SQLite event store"
SOURCE_API = "ingestion API /healthz probe"


@dataclass(frozen=True)
class Probe:
    reachable: bool
    latency_ms: float | None
    checked_at: datetime


def probe_api(base_url: str, timeout: float = 2.0) -> Probe:
    """One liveness probe with its round-trip time. Not an availability SLI on its own."""
    started = time.perf_counter()
    checked_at = datetime.now(timezone.utc)
    try:
        with urlopen(base_url.rstrip("/") + "/healthz", timeout=timeout) as response:
            ok = response.status == 200 and json.load(response).get("status") == "ok"
    except (OSError, URLError, ValueError, AttributeError):
        return Probe(False, None, checked_at)
    return Probe(ok, round((time.perf_counter() - started) * 1000, 1) if ok else None, checked_at)


def event_measurements(data: dict) -> dict[str, Measurement]:
    """Measurements from a dashboard.queries.snapshot() result."""
    if not data["ready"]:
        reason = "No local event store yet. Run make generate and make process."
        return {key: unavailable(label, reason, SOURCE_DB) for key, label in (
            ("received", "Events received"), ("processed", "Events processed"),
            ("pending", "Events waiting (inbox)"), ("rejected", "Rejected events"))}
    received = data["events"] + data["pending"] + data["rejected"]
    return {
        "received": Measurement("Events received", received, source=SOURCE_DB, synthetic=True,
                                note="Processed + waiting + rejected, all time."),
        "processed": Measurement("Events processed", data["events"], source=SOURCE_DB,
                                 synthetic=True),
        "pending": Measurement("Events waiting (inbox)", data["pending"], source=SOURCE_DB,
                               synthetic=True, note="The local stand-in for Pub/Sub backlog."),
        "rejected": Measurement("Rejected events", data["rejected"], source=SOURCE_DB,
                                synthetic=True, note="Failed the event contract."),
    }


def freshness(data: dict, now: datetime | None = None) -> Measurement:
    """Age of the newest processed event, by event time."""
    latest = data.get("latest_event")
    if not latest:
        return unavailable("Data freshness", "No processed events yet.", SOURCE_DB)
    now = now or datetime.now(timezone.utc)
    age = (now - datetime.fromisoformat(latest.replace("Z", "+00:00"))).total_seconds() / 60
    return Measurement("Data freshness", round(max(age, 0.0), 1), unit="min", source=SOURCE_DB,
                       synthetic=True, note="Minutes since the newest processed event time.")


def api_measurements(probe: Probe) -> dict[str, Measurement]:
    note = "A single probe from the dashboard server, not a measured availability SLI."
    return {
        "liveness": Measurement("API liveness", "Reachable" if probe.reachable else "Unreachable",
                                source=SOURCE_API, note=note),
        "latency": (Measurement("API probe latency", probe.latency_ms, unit="ms",
                                source=SOURCE_API, note=note) if probe.latency_ms is not None
                    else unavailable("API probe latency", "The API did not respond.", SOURCE_API)),
    }


def load(db_path: str, region: str | None = None, device: str | None = None) -> dict:
    return snapshot(db_path, region, device)


def quality(db_path: str) -> list[dict]:
    return quality_checks(db_path)
