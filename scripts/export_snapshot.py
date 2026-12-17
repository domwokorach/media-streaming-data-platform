"""Export a read-only dashboard snapshot (JSON) from the local SQLite store.

Used by the Vercel-hosted dashboard page, which cannot read a local database.
Usage: python -m scripts.export_snapshot [--db var/events.db] [--out dashboard/snapshot.json]
"""
import argparse
import json
import os
from datetime import datetime, timezone
from pathlib import Path

from dashboard.queries import snapshot, tv_schedule


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default=os.getenv("SQLITE_PATH", "var/events.db"))
    parser.add_argument("--out", default="dashboard/snapshot.json")
    args = parser.parse_args()
    data = {"generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
            "audience": snapshot(args.db), "tv": tv_schedule(args.db)}
    Path(args.out).write_text(json.dumps(data, indent=1))
    print(f"wrote {args.out}: events={data['audience']['events']} tv_rows={len(data['tv']['rows'])}")


if __name__ == "__main__":
    main()
