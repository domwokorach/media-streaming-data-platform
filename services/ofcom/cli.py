"""`python -m services.ofcom <command>`: run the pipeline from a terminal (uses your local AWS profile, e.g. OFCOM_AWS_PROFILE)."""
import argparse
import json
import sys

from .config import OfcomSettings
from .datasets import BY_ID
from .s3 import OfcomSourceError
from .service import OfcomService


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m services.ofcom", description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    for name, text in (("validate", "stat and schema-validate every dataset (re-reads the files; caches the result)"),
                       ("ingest", "re-ingest changed datasets (use --force for all)"), ("status", "show the cached state")):
        c = sub.add_parser(name, help=text)
        c.add_argument("--dataset", choices=sorted(BY_ID))
        if name == "ingest":
            c.add_argument("--force", action="store_true")
    b = sub.add_parser("barb-inspect", help="verify the Barb file's units, universe and definitions (no import)")
    b = sub.add_parser("barb-import", help="import the Barb CSV from S3; the reporting dates must be given")
    b.add_argument("--period-start", help="Monday the reporting period starts (YYYY-MM-DD); the file states none")
    b.add_argument("--replace", action="store_true", help="record a revision when a different file exists for that period")
    sub.add_parser("barb-status", help="Barb import ledger and S3 object state")
    args = p.parse_args(argv)
    service = OfcomService(OfcomSettings.from_env())
    if args.cmd.startswith("barb-"):
        return _barb(args, service)
    if args.cmd == "status":
        print(json.dumps([service.summary(service.spec(i)) for i in ([args.dataset] if args.dataset else BY_ID)], indent=2, default=str))
        return 0
    try:
        results = service.refresh(args.dataset, force=args.cmd == "validate" or getattr(args, "force", False))
    except OfcomSourceError as exc:
        print(f"S3 error: {exc.code}", file=sys.stderr)
        return 2
    code = 0
    for r in results:
        rec = service.cache.get(r["id"])
        if r["result"] == "error":
            print(f"{r['id']:<22} ERROR  {r['error']}")
            code = 2
            continue
        sch = rec["schema"]
        counts = {lvl: sum(i["level"] == lvl for i in sch["issues"]) for lvl in ("error", "warning", "info")}
        period = (rec["reporting_period"] or {}).get("label") or "-"
        print(f"{r['id']:<22} {rec['status']:<20} {r['result']:<9} rows={sch['rows']:<7} period={period:<10} "
              f"errors={counts['error']} warnings={counts['warning']} info={counts['info']}")
        code = code or (1 if rec["status"] == "invalid" else 0)
    return code


if __name__ == "__main__":
    raise SystemExit(main())


def _barb(args, service: OfcomService) -> int:
    from datetime import date

    from services.tv.service import get_service

    from .barb_s3 import BarbS3, Rejected, inspect
    tv = get_service()
    barb = BarbS3(service.settings, service.source, lambda: tv.ext)
    barb.ensure_hydrated()
    try:
        if args.cmd == "barb-inspect":
            print(json.dumps(inspect(service.source.read_bytes(service.settings.barb_object, 2_000_000).decode("utf-8-sig")), indent=2))
            return 0
        if args.cmd == "barb-status":
            print(json.dumps(barb.status(), indent=2, default=str))
            return 0
        result = barb.import_now(date.fromisoformat(args.period_start) if args.period_start else None, args.replace)
    except Rejected as exc:
        print(f"{exc.code}: {exc}", file=sys.stderr)
        return 1
    except OfcomSourceError as exc:
        print(f"S3 error: {exc.code}", file=sys.stderr)
        return 2
    print(json.dumps({k: v for k, v in result.items() if k != "definition"}, indent=2))
    return 0 if result["status"] in ("imported", "unchanged", "duplicate") else 1
