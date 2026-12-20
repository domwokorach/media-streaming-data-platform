"""Barb weekly viewing summary from S3: verify the file's definitions, import once, persist durably.

The existing importer (`services.tv.barb_weekly.import_summary`) does the parsing and storage; this module adds what an unattended S3
source needs around it:

* **Verification before import.** Units, universe and measurement definitions are read from the file itself and cross-checked against its own
  numbers (reach % must equal reach / universe; share must equal minutes / total-TV minutes, which is what makes the minutes per-person).
  A file that cannot be verified is rejected, never guessed at.
* **Reporting dates are never inferred.** The CSV carries none, and the S3 upload time is not a reporting period, so the period start must be
  supplied by a person (API / CLI argument) or a sidecar object. Without it nothing is imported.
* **No duplicates.** A ledger keyed by the SHA-256 of the file content refuses a second import of the same file; a *different* file for an
  already-imported period is a conflict that needs an explicit `replace`, and the revision is recorded.
* **Durability.** Lambda's disk is ephemeral, so every imported period is also written to S3 (`barb/processed/`) and restored into the
  local SQLite store on a cold start.
"""
import csv
import hashlib
import io
import json
import logging
import re
import threading
import time
from datetime import date

from services.tv import barb_weekly
from services.tv.store_ext import Ext

from .config import OfcomSettings
from .s3 import OfcomSourceError, S3Source

log = logging.getLogger("ofcom.barb")
MAX_BYTES = 2_000_000
TOLERANCE_PP = 0.06          # percentage points: reach % and share are published to 2 dp, minutes to the second
LEDGER = """
CREATE TABLE IF NOT EXISTS barb_imports (
    content_sha256 TEXT PRIMARY KEY, s3_key TEXT NOT NULL, etag TEXT, period_type TEXT NOT NULL, period_start TEXT NOT NULL,
    period_end TEXT NOT NULL, basis TEXT NOT NULL, universe TEXT NOT NULL, channels INTEGER NOT NULL, imported_at TEXT NOT NULL,
    supersedes TEXT);
"""


class Rejected(Exception):
    """The file cannot be imported. `code` is stable; the message is safe to show an operator."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _cell(value: str) -> str:
    return (value or "").strip().lstrip("=").strip().strip('"').strip()


def _num(value: str) -> float | None:
    t = _cell(value).replace(",", "").replace("%", "")
    try:
        return float(t)
    except ValueError:
        return None


def _mins(value: str) -> float | None:
    m = re.fullmatch(r"(\d+):([0-5]\d)", _cell(value))
    return int(m.group(1)) + int(m.group(2)) / 60 if m else None


def inspect(text: str) -> dict:
    """Read the file's own definitions and verify them against its numbers. Raises Rejected if they cannot be confirmed."""
    rows = [r for r in csv.reader(io.StringIO(text.lstrip("﻿"))) if any(c.strip() for c in r)]
    head = next((i for i, r in enumerate(rows) if r and _cell(r[0]).lower() == "channel"), None)
    if head is None:
        raise Rejected("no_header", "No 'Channel' header row was found.")
    title = " ".join(_cell(c) for r in rows[:head] for c in r if _cell(c) and not _cell(c).lower().startswith("universe:"))
    universe = next((_cell(c).split(":", 1)[1].strip() for r in rows[:head] for c in r if _cell(c).lower().startswith("universe:")), "")
    header = [_cell(c).lower() for c in rows[head]]
    four = [h for h in header if re.search(r"four[\s-]*week", h)]
    weekly = [h for h in header if h.startswith("weekly") or h.startswith("week ")]
    if bool(four) == bool(weekly):
        raise Rejected("ambiguous_period_type", "Expected exactly one of 'Four Week' or 'Weekly' column groups.")
    period_type = "four_week" if four else "week"
    units = [_cell(c) for c in rows[head + 1]] if head + 1 < len(rows) else []
    if not (len(units) >= 5 and units[1] == "000s" and units[2] == "%" and units[3] == "%" and units[4] == "MM:SS"):
        raise Rejected("units_unconfirmed", f"The units row must be 000s / % / % / MM:SS; found {units[1:5]}. Units are never assumed.")
    data = [r for r in rows[head + 2:] if len(r) >= 5]
    uni_row = next((r for r in data if _cell(r[0]).lower() == "reporting universe"), None)
    universe_k = _num(uni_row[1]) if uni_row else None
    if not universe or not title or universe_k is None or universe_k <= 0:
        raise Rejected("definitions_missing", "The measurement title, universe label and 'Reporting Universe' size must all be present.")
    total = next((r for r in data if _cell(r[0]).lower() == "total tv"), None)
    total_min = _mins(total[4]) if total else None
    if not total_min:
        raise Rejected("no_total_tv", "A 'Total TV' row with average daily minutes is needed to verify the share definition.")
    reach_diffs, share_diffs = [], []
    for r in data:
        name = _cell(r[0])
        if not name or name.lower() == "reporting universe":
            continue
        reach, pct, share, mins = _num(r[1]), _num(r[2]), _num(r[3]), _mins(r[4])
        if reach is not None and pct is not None:
            reach_diffs.append(abs(reach / universe_k * 100 - pct))
        if share is not None and mins is not None:
            share_diffs.append(abs(mins / total_min * 100 - share))
    worst_reach, worst_share = max(reach_diffs, default=None), max(share_diffs, default=None)
    checks = [
        {"id": "units", "ok": True, "detail": "Header units row: reach in thousands (000s) and %, share in %, average daily minutes as MM:SS."},
        {"id": "reach_pct_matches_universe", "ok": bool(reach_diffs) and worst_reach <= TOLERANCE_PP,
         "detail": f"reach % = reach (000s) / {universe_k:,.0f}k universe on {len(reach_diffs)} rows; largest difference "
                   f"{'n/a' if worst_reach is None else f'{worst_reach:.3f}'} percentage points."},
        {"id": "share_matches_total_tv_minutes", "ok": bool(share_diffs) and worst_share <= TOLERANCE_PP,
         "detail": f"share % = channel minutes / Total TV minutes ({total_min:.2f}) on {len(share_diffs)} rows; largest difference "
                   f"{'n/a' if worst_share is None else f'{worst_share:.3f}'} percentage points."},
    ]
    failed = [c for c in checks if not c["ok"]]
    if failed:
        raise Rejected("definitions_not_verified", "The file's numbers contradict its stated definitions: " + " ".join(c["detail"] for c in failed))
    notes = []
    if "household" in universe.lower() and universe_k > 40_000:
        notes.append(f"The universe is labelled '{universe}' but its size ({universe_k:,.0f}k) is far above the number of UK households "
                     "(roughly 28 million), so it behaves like a count of individuals. It is recorded exactly as published; reach % is "
                     "measured against this universe size and is never re-based.")
    return {
        "notes": notes, "measurement": title, "universe": universe, "universe_size": int(universe_k * 1000), "period_type": period_type,
        "reach_unit": "thousands", "minutes_basis": "per_person", "minutes_unit": "average daily minutes per person (MM:SS in the file)",
        "share_definition": "share of total TV viewing time (channel minutes / Total TV minutes)",
        "rows": len([r for r in data if _cell(r[0]) and _cell(r[0]).lower() != "reporting universe"]), "checks": checks,
        "reporting_dates": "not stated in the file: supplied by an operator or sidecar, never inferred",
    }


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class BarbS3:
    def __init__(self, settings: OfcomSettings, source: S3Source, ext_provider, clock=time.time):
        self.settings, self.source, self._ext, self.clock = settings, source, ext_provider, clock
        self._lock = threading.Lock()
        self._hydrated = False
        self._hydrate_failed_at = 0.0
        self.last_run: dict | None = None

    @property
    def ext(self) -> Ext:
        return self._ext()

    # -- ledger ------------------------------------------------------------------------------------------------------------
    def _ledger(self) -> list[dict]:
        self.ext._run(LEDGER, write=True)
        return self.ext._run("SELECT * FROM barb_imports ORDER BY imported_at DESC")

    def _stamp(self) -> str:
        return time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(self.clock()))

    @staticmethod
    def sidecar_key(key: str) -> str:
        return re.sub(r"\.csv$", "", key, flags=re.I) + ".period.json"

    def sidecar_period(self, key: str) -> date | None:
        """Optional `<file>.period.json` next to the CSV: {"period_start": "YYYY-MM-DD"}. Written by a person, never by this code."""
        raw = self.source.get_json_bytes(self.sidecar_key(key))
        if not raw:
            return None
        try:
            return date.fromisoformat(str(json.loads(raw)["period_start"]))
        except (ValueError, KeyError, TypeError):
            raise Rejected("bad_sidecar", "The period sidecar is not valid JSON with an ISO 'period_start'.") from None

    # -- import ------------------------------------------------------------------------------------------------------------
    def import_now(self, period_start: date | None = None, replace: bool = False) -> dict:
        key = self.settings.barb_object
        with self._lock:
            try:
                result = self._import(key, period_start, replace)
            except Rejected as exc:
                result = {"status": exc.code if exc.code in ("needs_period", "conflict") else "rejected", "code": exc.code, "message": str(exc)}
            except OfcomSourceError as exc:
                result = {"status": "source_unavailable", "code": exc.code, "message": f"S3 could not be read ({exc.code})"}
            self.last_run = {**result, "at": self._stamp()}
            return result

    def _import(self, key: str, period_start: date | None, replace: bool) -> dict:
        info = self.source.stat(key)
        ledger = self._ledger()
        if any(r["etag"] == info.etag for r in ledger) and not replace:
            return {"status": "unchanged", "message": "This S3 object (same ETag) was already imported; nothing was downloaded."}
        data = self.source.read_bytes(key, MAX_BYTES)
        digest = _sha(data)
        if any(r["content_sha256"] == digest for r in ledger):
            return {"status": "duplicate", "sha256": digest[:12], "message": "A file with identical content was already imported; nothing changed."}
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise Rejected("invalid_encoding", "The file is not valid UTF-8.") from None
        definition = inspect(text)
        start = period_start or self.sidecar_period(key)
        if start is None:
            raise Rejected("needs_period", "The file verified (units, universe, definitions) but states no reporting dates. Supply the period "
                                           "start (a Monday) with --period-start / ?period_start=, or a .period.json sidecar. Nothing was imported.")
        existing = next((r for r in ledger if r["period_type"] == definition["period_type"] and r["period_start"] == start.isoformat()
                         and r["basis"] == definition["measurement"]), None)
        if existing and not replace:
            raise Rejected("conflict", f"A different file was already imported for the {definition['period_type'].replace('_', '-')} period starting "
                                       f"{start}. Re-run with replace to record a revision.")
        try:
            done = barb_weekly.import_summary(
                self.ext, text, period_type=definition["period_type"], period_start=start, basis=definition["measurement"],
                universe=definition["universe"], reach_unit="thousands", minutes_basis="per_person", universe_size=definition["universe_size"])
        except barb_weekly.BarbImportError as exc:
            raise Rejected("importer_rejected", str(exc)) from None
        now = self._stamp()
        if existing:
            self.ext._run("DELETE FROM barb_imports WHERE content_sha256=?", (existing["content_sha256"],), write=True)
        self.ext._run("INSERT INTO barb_imports VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                      (digest, key, info.etag, definition["period_type"], done["period_start"], done["period_end"], definition["measurement"],
                       definition["universe"], done["imported"], now, existing["content_sha256"] if existing else None), write=True)
        self._persist(definition, done, digest, info.etag, now, existing["content_sha256"] if existing else None)
        log.info("barb_imported", extra={"channels": done["imported"], "period_start": done["period_start"]})
        return {"status": "imported", "sha256": digest[:12], "channels": done["imported"], "period_type": definition["period_type"],
                "period_start": done["period_start"], "period_end": done["period_end"], "revision": bool(existing), "definition": definition}

    # -- durable copy in S3 (survives Lambda restarts) -----------------------------------------------------------------------
    def _persist(self, definition: dict, done: dict, digest: str, etag: str, now: str, supersedes: str | None) -> None:
        if not self.settings.barb_prefix:
            return
        rows = self.ext._run("SELECT * FROM barb_weekly WHERE period_type=? AND period_start=? AND basis=?",
                             (done["period_type"], done["period_start"], definition["measurement"]))
        payload = {"schema_version": 1, "sha256": digest, "etag": etag, "s3_key": self.settings.barb_object, "imported_at": now,
                   "supersedes": supersedes, "definition": definition, "period_type": done["period_type"],
                   "period_start": done["period_start"], "period_end": done["period_end"], "rows": rows}
        key = f"{self.settings.barb_prefix}periods/{done['period_type']}_{done['period_start']}.json"
        self.source.put_json_bytes(key, json.dumps(payload, separators=(",", ":")).encode())

    def ensure_hydrated(self) -> None:
        """Restore previously imported periods from S3 into the local store (cold start). Idempotent; retries after 60 s on failure."""
        if self._hydrated or not self.settings.barb_prefix or not self.settings.enabled:
            return
        if self.clock() - self._hydrate_failed_at < 60:
            return
        with self._lock:
            if self._hydrated:
                return
            try:
                self._hydrate()
                self._hydrated = True
            except OfcomSourceError as exc:
                self._hydrate_failed_at = self.clock()
                log.warning("barb_hydrate_failed", extra={"code": exc.code})

    def _hydrate(self) -> None:
        self.ext._ensure_barb()
        self._ledger()
        cols = ["period_type", "period_start", "period_end", "basis", "universe", "channel", "reach_thousands", "reach_pct", "share_pct",
                "avg_daily_minutes", "universe_size", "minutes_basis", "imported_at"]
        for key in self.source.list_keys(f"{self.settings.barb_prefix}periods/"):
            raw = self.source.get_json_bytes(key)
            try:
                p = json.loads(raw) if raw else None
            except ValueError:
                p = None
            if not p or p.get("schema_version") != 1:
                continue
            self.ext._run(f"INSERT OR REPLACE INTO barb_weekly ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",  # nosec B608 - fixed columns
                          [tuple(r[c] for c in cols) for r in p["rows"]], many=True, write=True)
            d = p["definition"]
            self.ext._run("INSERT OR REPLACE INTO barb_imports VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                          (p["sha256"], p["s3_key"], p["etag"], p["period_type"], p["period_start"], p["period_end"], d["measurement"],
                           d["universe"], len(p["rows"]), p["imported_at"], p.get("supersedes")), write=True)

    # -- status ------------------------------------------------------------------------------------------------------------
    def status(self) -> dict:
        key = self.settings.barb_object
        self.ensure_hydrated()
        ledger = self._ledger()
        out = {"id": "barb", "title": "Barb weekly viewing summary", "key": key, "format": "csv", "kind": "audience",
               "attribution": "Source: Barb. Imported from an operator-supplied export; Barb has no public API and its site is not scraped.",
               "classification": "Official audience measurement (Barb)", "persistence": "s3" if self.settings.barb_prefix else "local-disk-only",
               "imports": [{"period_type": r["period_type"], "period_start": r["period_start"], "period_end": r["period_end"], "channels": r["channels"],
                            "imported_at": r["imported_at"], "sha256": r["content_sha256"][:12], "revision": bool(r["supersedes"])} for r in ledger],
               "last_run": self.last_run, "object": None, "error": None}
        try:
            info = self.source.stat(key)
            out["object"] = {"size_bytes": info.size, "last_modified": info.last_modified.isoformat(timespec="seconds") if info.last_modified else None,
                             "imported": any(r["etag"] == info.etag for r in ledger)}
        except OfcomSourceError as exc:
            out["error"] = exc.code
        latest = barb_weekly.periods(self.ext)[:1]
        if latest:
            q = latest[0]
            out["definitions"] = {
                "measurement": q["basis"], "universe": q["universe"], "universe_size": q["universe_size"], "period_type": q["period_type"],
                "reach": "thousands (000s) and % of the universe size above", "share": "% of total TV viewing time",
                "minutes": "average daily minutes per person" if q["minutes_basis"] == "per_person" else "average daily minutes per viewer",
                "latest_period": {"start": q["period_start"], "end": q["period_end"]},
                "historical": "A reporting period published after the fact and imported from a file. It is not real-time."}
        obj, run = out["object"], out["last_run"]
        if obj is None:
            out["state"] = "imported_source_unavailable" if ledger else "source_unavailable"
        elif obj["imported"]:
            out["state"] = "imported"
        elif run and run["status"] in ("needs_period", "rejected", "conflict"):
            out["state"] = run["status"]
        else:
            out["state"] = "changed_since_import" if ledger else "not_imported"
            # The file is in S3 but nothing has been imported from it. Say why, without relying on an in-memory last_run (a fresh
            # Lambda instance has none): with no reporting-date sidecar the import cannot proceed, and that is the operator's to supply.
            try:
                if self.source.get_json_bytes(self.sidecar_key(key)) is None:
                    out["state"] = "needs_period"
                    out["awaiting"] = ("The file is present and is imported only once its reporting period is supplied: it states no dates and "
                                       f"they are never inferred. Upload {self.sidecar_key(key)} containing {{\"period_start\": \"YYYY-MM-DD\"}} "
                                       "(the Monday the period starts) or run the operator import with period_start.")
            except OfcomSourceError:
                pass
        return out
