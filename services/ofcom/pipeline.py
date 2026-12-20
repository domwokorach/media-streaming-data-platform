"""Ingestion: S3 object -> validated schema -> processed analytics record (JSON-serialisable)."""
import logging
import time
from datetime import UTC, datetime

from .cache import SCHEMA_VERSION
from .datasets import LICENCE_NOTE, NOT_AUDIENCE, PUBLISHER, DatasetSpec
from .processors import PROCESSORS
from .readers import SchemaError, Table, read_csv, read_xlsx
from .s3 import ObjectInfo, OfcomSourceError, S3Source
from .schema import Issues, Profiler, validate_header

log = logging.getLogger("ofcom.pipeline")


def _stamp(clock) -> str:
    return datetime.fromtimestamp(clock(), UTC).isoformat(timespec="seconds")


def _open_table(spec: DatasetSpec, source: S3Source, max_workbook_bytes: int) -> Table:
    if spec.format == "csv":
        return read_csv(source.open(spec.key))        # streamed: memory does not grow with the file
    return read_xlsx(source.read_bytes(spec.key, max_workbook_bytes))


def _base(spec: DatasetSpec, info: ObjectInfo | None, status: str, issues: Issues, columns: list, rows: int, extra: dict, clock) -> dict:
    now = _stamp(clock)
    return {
        "schema_version": SCHEMA_VERSION, "id": spec.id, "key": spec.key, "format": spec.format, "sector": spec.sector,
        "title": spec.title, "description": spec.description, "status": status,
        "source": {"etag": info.etag if info else None, "size_bytes": info.size if info else None,
                   "last_modified": info.last_modified.isoformat(timespec="seconds") if info and info.last_modified else None,
                   "fingerprint": info.fingerprint if info else None},
        "ingested_at": now, "checked_at": now,
        "schema": {"expected": [{"name": c.name, "kind": c.kind, "required": c.required} for c in spec.columns],
                   "columns": columns, "rows": rows, "issues": issues.out(), **extra},
        "attribution": {"publisher": PUBLISHER, "text": f"Source: {PUBLISHER}. {spec.source_text}.", "licence_note": LICENCE_NOTE,
                        "classification": "industry-statistics", "is_audience_measurement": False, "notice": NOT_AUDIENCE},
        "unit_note": spec.unit_note, "period_basis": spec.period_basis,
    }


def ingest(spec: DatasetSpec, source: S3Source, max_workbook_bytes: int = 25 * 1024 * 1024, clock=time.time,
           info: ObjectInfo | None = None) -> dict:
    """Stream, validate and aggregate one dataset (`info` = its already-fetched S3 HEAD, to avoid a second one). Returns a record; an invalid file yields status 'invalid' (no analytics).

    S3 failures raise OfcomSourceError: they are transient and must not overwrite a good cached record with an 'invalid' one.
    """
    started = time.monotonic()
    info = info or source.stat(spec.key)
    issues = Issues()
    try:
        table = _open_table(spec, source, max_workbook_bytes)
    except SchemaError as exc:
        issues.add("error", exc.code, str(exc))
        return _base(spec, info, "invalid", issues, [], 0, {}, clock) | {"reporting_period": None, "analytics": None, "sample": [], "notes": []}
    validate_header(spec, table.header, issues)
    if table.duplicate_headers:
        issues.add("info", "duplicate_headers", "Repeated column names were made unique with a numeric suffix",
                   ", ".join(sorted(set(table.duplicate_headers))))
    if table.extra_sheets:
        issues.add("info", "extra_sheets", f"{table.extra_sheets} further worksheet(s) ignored; only the first is read")
    if issues.has_errors():
        return _base(spec, info, "invalid", issues, [], 0, {"sheet": table.sheet}, clock) | {
            "reporting_period": None, "analytics": None, "sample": [], "notes": []}
    profiler = Profiler(table.header)

    def profiled():
        for row in table.rows:
            profiler.add(row)
            yield row

    try:
        done = PROCESSORS[spec.id](table.header, profiled(), issues)
    except SchemaError as exc:
        issues.add("error", exc.code, str(exc))
        return _base(spec, info, "invalid", issues, [], profiler.rows, {"sheet": table.sheet}, clock) | {
            "reporting_period": None, "analytics": None, "sample": [], "notes": []}
    columns = profiler.report(spec, issues, tolerated=issues.count("footnote_rows"))
    lo, hi = spec.expected_rows
    if not lo <= profiler.rows <= hi:
        issues.add("warning", "unexpected_row_count", f"{profiler.rows} data rows; expected between {lo} and {hi}")
    if not done.years:
        issues.add("error", "no_data", "No usable data rows were found")
    status = "invalid" if issues.has_errors() else ("valid_with_warnings" if any(i["level"] == "warning" for i in issues.out()) else "valid")
    first, last = (done.years[0], done.years[-1]) if done.years else (None, None)
    record = _base(spec, info, status, issues, columns, profiler.rows, {"sheet": table.sheet}, clock)
    record |= {
        "reporting_period": {"first": first, "last": last, "granularity": "year", "basis": spec.period_basis,
                             "label": None if first is None else (str(first) if first == last else f"{first}–{last}")},
        "analytics": done.analytics if status != "invalid" else None, "sample": done.sample, "notes": done.notes,
        "processing": {"seconds": round(time.monotonic() - started, 2), "rows_read": profiler.rows},
    }
    log.info("ofcom_ingested", extra={"dataset": spec.id, "rows": profiler.rows, "status": status, "seconds": record["processing"]["seconds"]})
    return record


__all__ = ["ingest", "OfcomSourceError"]
