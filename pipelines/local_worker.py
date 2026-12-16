"""Local batch worker: atomic inbox drain and idempotent insert."""
import argparse
import os

from pydantic import ValidationError

from services.ingestion.contracts import ViewingEvent
from services.ingestion.store import connect


def drain(path: str, limit: int = 1000) -> tuple[int, int]:
    if limit < 1:
        raise ValueError("limit must be positive")
    db = connect(path)
    accepted = rejected = 0
    try:
        with db:
            db.execute("BEGIN IMMEDIATE")
            rows = db.execute("SELECT event_id, payload FROM inbox LIMIT ?", (limit,)).fetchall()
            for event_id, payload in rows:
                try:
                    event = ViewingEvent.model_validate_json(payload).model_dump(mode="json")
                    if event["event_id"] != event_id:
                        raise ValueError("event ID mismatch")
                    db.execute("INSERT OR IGNORE INTO viewing_events VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                               tuple(event[k] for k in ("event_id", "event_type", "viewer_id",
                                   "programme_id", "device_type", "region", "timestamp",
                                   "watch_seconds", "schema_version")))
                    accepted += 1
                except (ValidationError, ValueError):
                    db.execute("INSERT OR IGNORE INTO rejected_events VALUES (?, ?)",
                               (event_id, "invalid event contract"))
                    rejected += 1
                db.execute("DELETE FROM inbox WHERE event_id = ?", (event_id,))
    finally:
        db.close()
    return accepted, rejected


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default=os.getenv("SQLITE_PATH", "var/events.db"))
    parser.add_argument("--limit", type=int, default=1000)
    args = parser.parse_args()
    accepted, rejected = drain(args.db, args.limit)
    print(f"processed={accepted} rejected={rejected}")


if __name__ == "__main__":
    main()
