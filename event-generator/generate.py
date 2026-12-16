"""Send deterministic-shape synthetic events; no real audience information."""
import argparse
import json
import os
import random
from datetime import datetime, timezone
from urllib.request import Request, urlopen
from uuid import uuid4


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--count", type=int, default=100)
    parser.add_argument("--token", default=None, help="optional Cloud Run identity token; prefer ID_TOKEN env")
    args = parser.parse_args()
    token = args.token or os.getenv("ID_TOKEN")
    if args.count < 1:
        parser.error("count must be positive")
    rng = random.Random(42)
    for _ in range(args.count):
        event_type = rng.choice(["playback_started", "playback_ended", "playback_error", "ad_impression"])
        event = {
            "event_id": str(uuid4()), "schema_version": 1, "event_type": event_type,
            "viewer_id": f"synthetic-{rng.randint(1, 25)}", "programme_id": f"show-{rng.randint(1, 5)}",
            "device_type": rng.choice(["smart_tv", "web", "mobile", "tablet"]),
            "region": rng.choice(["London", "Manchester", "Cardiff"]),
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "watch_seconds": rng.randint(1, 3600) if event_type == "playback_ended" else 0,
        }
        headers = {"Content-Type": "application/json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        req = Request(f"{args.url.rstrip('/')}/v1/events", json.dumps(event).encode(), headers)
        with urlopen(req, timeout=15) as response:
            if response.status != 202:
                raise RuntimeError(f"unexpected response {response.status}")
    print(f"accepted={args.count}")


if __name__ == "__main__":
    main()
