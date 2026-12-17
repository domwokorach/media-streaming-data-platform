"""Command-line ingestion entrypoint for schedulers (Cloud Run Job, GitHub Actions, cron, make).

    python -m services.tv.cli refresh [--mode incremental|full] [--loop]

Exit code 0 on success/partial, 1 on a failed run, so schedulers can alert.
"""
import argparse
import json
import sys
import time

from .config import Settings
from .logging_setup import configure
from .service import TVService


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    refresh = sub.add_parser("refresh", help="run an ingestion pass")
    refresh.add_argument("--mode", choices=["incremental", "full"], default="incremental")
    refresh.add_argument("--loop", action="store_true", help="repeat every TVMAZE_REFRESH_INTERVAL seconds")
    args = parser.parse_args(argv)
    configure()
    settings = Settings.from_env()
    service = TVService(settings)
    while True:
        result = service.refresh("cli", args.mode)
        print(json.dumps(result), flush=True)
        if not args.loop:
            return 1 if result.get("status") == "failed" else 0
        time.sleep(settings.refresh_interval)


if __name__ == "__main__":
    sys.exit(main())
