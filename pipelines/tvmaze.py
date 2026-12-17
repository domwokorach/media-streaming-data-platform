"""TVmaze UK schedule ingestion: fetch, normalise and idempotently upsert into SQLite.

TVmaze provides programme metadata and schedules only. It has no audience counts,
and its ratings are not viewing figures.
"""
import argparse
import json
import os
import time
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from services.ingestion.store import connect

SCHEMA = """CREATE TABLE IF NOT EXISTS tv_schedule (
    episode_id INTEGER PRIMARY KEY, show_id INTEGER, programme TEXT, episode TEXT,
    season INTEGER, number INTEGER, channel TEXT, country TEXT, airdate TEXT, airtime TEXT,
    airstamp TEXT, runtime INTEGER, genres TEXT, rating REAL, fetched_at TEXT
)"""


def _bool(value: str | None, default: bool) -> bool:
    return default if value is None else value.strip().lower() in {"1", "true", "yes", "on"}


def config() -> dict:
    return {
        "enabled": _bool(os.getenv("TVMAZE_ENABLED"), True),
        "url": os.getenv("TVMAZE_API_URL", "https://api.tvmaze.com").rstrip("/"),
        "country": os.getenv("TVMAZE_COUNTRY", "GB"),
        "interval": int(os.getenv("TVMAZE_REFRESH_INTERVAL", "3600")),
    }


def fetch_schedule(base_url: str, country: str, date: str | None = None, timeout: int = 20) -> list[dict]:
    query = {"country": country} | ({"date": date} if date else {})
    request = Request(f"{base_url}/schedule?{urlencode(query)}", headers={"User-Agent": "media-streaming-data-platform"})
    with urlopen(request, timeout=timeout) as response:  # noqa: S310  # nosec B310 - fixed https base URL from config
        data = json.load(response)
    if not isinstance(data, list):
        raise ValueError("unexpected TVmaze response shape")
    return data


def normalise(item: dict, country: str, fetched_at: str) -> dict | None:
    show = item.get("show") or {}
    if item.get("id") is None or not show.get("name"):
        return None
    channel = (show.get("network") or show.get("webChannel") or {}).get("name")
    return {
        "episode_id": item["id"], "show_id": show.get("id"), "programme": show["name"],
        "episode": item.get("name"), "season": item.get("season"), "number": item.get("number"),
        "channel": channel, "country": country, "airdate": item.get("airdate"),
        "airtime": item.get("airtime"), "airstamp": item.get("airstamp"),
        "runtime": item.get("runtime") or show.get("runtime"),
        "genres": ",".join(show.get("genres") or []),
        "rating": (show.get("rating") or {}).get("average"), "fetched_at": fetched_at,
    }


def upsert(db_path: str, rows: list[dict]) -> int:
    db = connect(db_path)
    try:
        with db:
            db.execute(SCHEMA)
            cols = list(rows[0]) if rows else []
            if rows:
                db.executemany(
                    f"INSERT OR REPLACE INTO tv_schedule ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
                    [tuple(r[c] for c in cols) for r in rows])
    finally:
        db.close()
    return len(rows)


def ingest(db_path: str, date: str | None = None) -> int:
    cfg = config()
    if not cfg["enabled"]:
        return 0
    fetched_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    items = fetch_schedule(cfg["url"], cfg["country"], date)
    rows = [r for r in (normalise(i, cfg["country"], fetched_at) for i in items) if r]
    return upsert(db_path, rows)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default=os.getenv("SQLITE_PATH", "var/events.db"))
    parser.add_argument("--date", help="YYYY-MM-DD; defaults to today")
    parser.add_argument("--loop", action="store_true", help="refresh every TVMAZE_REFRESH_INTERVAL seconds")
    args = parser.parse_args()
    while True:
        try:
            print(f"tvmaze_rows={ingest(args.db, args.date)}", flush=True)
        except (URLError, OSError, ValueError) as exc:
            print(f"tvmaze_error={exc}", flush=True)
            if not args.loop:
                raise SystemExit(1)
        if not args.loop:
            return
        time.sleep(max(config()["interval"], 60))


if __name__ == "__main__":
    main()
