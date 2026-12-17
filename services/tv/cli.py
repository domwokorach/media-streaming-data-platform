"""Command-line ingestion entrypoint for schedulers (Cloud Run Job, GitHub Actions, cron, make).

    python -m services.tv.cli refresh [--mode incremental|full] [--loop]
    python -m services.tv.cli population | rankings | youtube
    python -m services.tv.cli backfill --start 2026-01-01 --end 2026-01-31
    python -m services.tv.cli import-audience FILE.csv --source BARB --classification "Official audience measurement" \
        --measurement-type "Panel viewing"

Exit code 0 on success/partial, 1 on a failed run, so schedulers can alert.
"""
import argparse
import json
import sys
import time

from . import service as service_mod
from .config import Settings
from .logging_setup import configure
from .service import TVService


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    refresh = sub.add_parser("refresh", help="run an ingestion pass")
    refresh.add_argument("--mode", choices=["incremental", "full"], default="incremental")
    refresh.add_argument("--loop", action="store_true", help="repeat every TVMAZE_REFRESH_INTERVAL seconds")
    for name in ("population", "rankings", "youtube"):
        sub.add_parser(name, help=f"load {name} data")
    bf = sub.add_parser("backfill", help="load historical schedule dates (max 31 days per call)")
    bf.add_argument("--start", required=True)
    bf.add_argument("--end", required=True)
    imp = sub.add_parser("import-audience", help="import real audience measurements from CSV")
    imp.add_argument("file")
    imp.add_argument("--source", required=True)
    imp.add_argument("--classification", required=True)
    imp.add_argument("--measurement-type", required=True)
    args = parser.parse_args(argv)
    configure()
    settings = Settings.from_env()
    service = TVService(settings)
    if args.cmd in ("population", "rankings", "youtube"):
        result = {"population": service_mod.refresh_population, "rankings": service_mod.refresh_rankings,
                  "youtube": service_mod.refresh_youtube}[args.cmd](service)
        print(json.dumps(result), flush=True)
        return 0
    if args.cmd == "backfill":
        from datetime import date, timedelta
        start, end = date.fromisoformat(args.start), date.fromisoformat(args.end)
        if end < start or (end - start).days > 30:
            print("range must be 1-31 days", file=sys.stderr)
            return 2
        dates = [(start + timedelta(days=i)).isoformat() for i in range((end - start).days + 1)]
        result = service.refresh("cli", "backfill", dates)
        print(json.dumps(result), flush=True)
        return 1 if result.get("status") == "failed" else 0
    if args.cmd == "import-audience":
        with open(args.file, encoding="utf-8-sig") as fh:
            result = service_mod.import_audience(service, fh.read(), args.source, args.classification, args.measurement_type)
        print(json.dumps(result), flush=True)
        return 0
    while True:
        result = service.refresh("cli", args.mode)
        print(json.dumps(result), flush=True)
        if not args.loop:
            return 1 if result.get("status") == "failed" else 0
        time.sleep(settings.refresh_interval)


if __name__ == "__main__":
    sys.exit(main())
