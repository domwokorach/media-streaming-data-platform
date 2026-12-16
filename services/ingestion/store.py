"""Durable local inbox and managed Pub/Sub publisher behind one interface."""
import sqlite3
from pathlib import Path
from typing import Protocol

from .contracts import ViewingEvent


class Publisher(Protocol):
    def publish(self, event: ViewingEvent) -> None: ...


def connect(path: str) -> sqlite3.Connection:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=10)
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("CREATE TABLE IF NOT EXISTS inbox (event_id TEXT PRIMARY KEY, payload TEXT NOT NULL)")
    db.execute("""CREATE TABLE IF NOT EXISTS viewing_events (
        event_id TEXT PRIMARY KEY, event_type TEXT, viewer_id TEXT, programme_id TEXT,
        device_type TEXT, region TEXT, timestamp TEXT, watch_seconds INTEGER, schema_version INTEGER
    )""")
    db.execute("CREATE TABLE IF NOT EXISTS rejected_events (event_id TEXT PRIMARY KEY, reason TEXT)")
    return db


class SQLitePublisher:
    def __init__(self, path: str):
        self.path = path

    def publish(self, event: ViewingEvent) -> None:
        db = connect(self.path)
        try:
            with db:
                db.execute("INSERT OR IGNORE INTO inbox VALUES (?, ?)",
                           (str(event.event_id), event.model_dump_json()))
        finally:
            db.close()


class PubSubPublisher:
    def __init__(self, topic: str):
        from google.cloud import pubsub_v1
        self.client = pubsub_v1.PublisherClient()
        self.topic = topic

    def publish(self, event: ViewingEvent) -> None:
        self.client.publish(self.topic, event.model_dump_json().encode(),
                            event_id=str(event.event_id)).result(timeout=10)
