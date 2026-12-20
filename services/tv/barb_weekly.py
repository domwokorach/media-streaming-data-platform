"""Barb weekly viewing summary: authorised import, storage and derived metrics.

Barb publishes its weekly viewing summary on https://www.barb.co.uk/viewing-data/weekly-viewing-summary-new/ but offers no
public API, and the table is rendered in the browser (the page itself offers "Download CSV"). This module therefore never
scrapes the site: an administrator imports the CSV that Barb provides, together with the reporting period, measurement
basis and universe, which Barb publishes beside the table. Nothing is estimated; absent values stay NULL.
"""
import csv
import io
import re
from datetime import date, timedelta

from . import change
from .store_ext import Ext
from .timeutil import iso, utcnow

SOURCE_URL = "https://www.barb.co.uk/viewing-data/weekly-viewing-summary-new/"
SOURCE = "Barb"
PERIOD_TYPES = {"week": 6, "four_week": 27}         # inclusive end - start, in days (Monday to Sunday)
REACH_UNITS = ("thousands", "percent", "people")
MINUTES_BASES = ("per_person", "per_viewer")
MAX_ROWS = 5000

SCHEMA = """
CREATE TABLE IF NOT EXISTS barb_weekly (
    period_type TEXT NOT NULL, period_start TEXT NOT NULL, period_end TEXT NOT NULL, basis TEXT NOT NULL, universe TEXT NOT NULL,
    channel TEXT NOT NULL, reach_thousands REAL, reach_pct REAL, share_pct REAL, avg_daily_minutes REAL,
    universe_size INTEGER, minutes_basis TEXT NOT NULL, imported_at TEXT NOT NULL,
    PRIMARY KEY (period_type, period_start, basis, channel));
"""

# Broadcaster families. A row belongs to a family when its channel name starts with one of the prefixes.
FAMILIES = (
    ("bbc", "BBC", "bbc.co.uk", ("bbc",)),
    ("itv", "ITV", "itv.com", ("itv",)),
    ("channel-4", "Channel 4", "channel4.com", ("channel 4", "channel4", "e4", "film4", "more4", "4seven", "all 4")),
    ("channel-5", "Channel 5", "channel5.com", ("channel 5", "channel5", "5star", "5usa", "5action", "5select", "5 ")),
)
TOTAL_ROW = re.compile(r"^(total|all)\s+(bbc|itv|channel\s*4|channel\s*5)\b|^(bbc|itv|channel\s*4|channel\s*5)\s+(total|portfolio|group)\b", re.I)


class BarbImportError(ValueError):
    """Raised for an unusable import; the message is safe to return to the (admin) caller."""


def family_of(channel: str) -> str | None:
    name = channel.strip().lower()
    for fid, _, _, prefixes in FAMILIES:
        if any(name.startswith(p) for p in prefixes):
            return fid
    return None


def _number(raw: str) -> float | None:
    """Parse '1,234', '12.5%', ' 3 ' ; blanks and 'n/a', '-', '*' stay None (never zero)."""
    t = (raw or "").strip().lstrip("=").strip().strip('"').strip().replace(",", "").replace("%", "")   # Excel text form ="1,234"
    if t in ("", "-", "--", "*", "n/a", "na", "N/A", "NA"):
        return None
    try:
        v = float(t)
    except ValueError:
        return None
    return v if v >= 0 else None


def _minutes(raw: str) -> float | None:
    """Average daily minutes: Barb exports MM:SS (often written ="38:56"); plain numbers are taken as minutes."""
    t = (raw or "").strip().lstrip("=").strip().strip('"').strip()
    if ":" in t:
        m, _, sec = t.partition(":")
        try:
            mi, se = int(m), int(sec)
        except ValueError:
            return None
        return mi + se / 60 if mi >= 0 and 0 <= se < 60 else None
    return _number(t)


def parse_csv(text: str, *, reach_unit: str, universe_size: int | None) -> dict[str, list[dict]]:
    """Parse the Barb summary CSV. Columns may carry both the weekly and the four-week group (headers repeat)."""
    rows = list(csv.reader(io.StringIO(text)))
    rows = [r for r in rows if any(c.strip() for c in r)]
    if len(rows) < 2:
        raise BarbImportError("The CSV has no data rows.")
    if len(rows) > MAX_ROWS:
        raise BarbImportError(f"The CSV has more than {MAX_ROWS} rows.")
    # Barb exports put title / universe lines above the header; the header is the first row with a 'Channel' cell.
    head = next((n for n, r in enumerate(rows) if any("channel" in c.strip().lower() for c in r)), None)
    if head is None:
        raise BarbImportError("No 'Channel' column found.")
    header = [h.strip().lower() for h in rows[head]]
    chan_idx = next(i for i, h in enumerate(header) if "channel" in h)
    rows = rows[head:]
    cols: dict[str, dict[str, int]] = {"week": {}, "four_week": {}}
    four = False
    for i, h in enumerate(header):
        if i == chan_idx:
            continue
        if re.search(r"four[\s-]*week|4[\s-]*week", h):
            four = True
        group = cols["four_week" if four else "week"]
        for key, pat in (("reach", r"reach"), ("share", r"share"), ("minutes", r"minute")):
            if re.search(pat, h) and key not in group:
                group[key] = i
                if key == "reach" and i + 1 < len(header) and not header[i + 1] and i + 1 != chan_idx:
                    group["reach_pct"] = i + 1          # unlabelled column beside reach holds the published % (units row: '%')
                break
    if not any(cols[g] for g in cols):
        raise BarbImportError("No Reach, Share or Average Daily Minutes columns found.")
    out: dict[str, list[dict]] = {"week": [], "four_week": []}
    for r in rows[1:]:
        channel = r[chan_idx].strip().rstrip("*").strip() if chan_idx < len(r) else ""
        if not channel or channel.lower() == "reporting universe":      # universe row is context, not a channel
            continue
        for ptype, group in cols.items():
            if not group:
                continue
            get = lambda k: (_minutes if k == "minutes" else _number)(r[group[k]]) if k in group and group[k] < len(r) else None  # noqa: E731
            reach = get("reach")
            thousands = pct = None
            if reach is not None:
                if reach_unit == "thousands":
                    thousands = reach
                elif reach_unit == "people":
                    thousands = reach / 1000
                else:
                    pct = reach
                if thousands is not None and universe_size:
                    pct = round(thousands * 1000 / universe_size * 100, 2)      # derived only from the supplied universe
                if reach_unit != "percent" and get("reach_pct") is not None:
                    pct = get("reach_pct")                                      # the published figure wins over a derived one
            rec = {"channel": channel, "reach_thousands": thousands, "reach_pct": pct, "share_pct": get("share"),
                   "avg_daily_minutes": get("minutes")}
            if any(rec[k] is not None for k in ("reach_thousands", "reach_pct", "share_pct", "avg_daily_minutes")):
                out[ptype].append(rec)
    return out


def import_summary(ext: Ext, text: str, *, period_type: str, period_start: date, basis: str, universe: str, reach_unit: str,
                   minutes_basis: str, universe_size: int | None = None) -> dict:
    """Validate and store one reporting period. A CSV with weekly and four-week groups stores the group for `period_type`."""
    if period_type not in PERIOD_TYPES:
        raise BarbImportError("period_type must be 'week' or 'four_week'.")
    if reach_unit not in REACH_UNITS or minutes_basis not in MINUTES_BASES:
        raise BarbImportError("Invalid reach_unit or minutes_basis.")
    if period_start.weekday() != 0:
        raise BarbImportError("Barb reporting weeks start on a Monday; period_start is not a Monday.")
    if universe_size is not None and universe_size <= 0:
        raise BarbImportError("universe_size must be positive.")
    if not (basis.strip() and universe.strip()):
        raise BarbImportError("basis and universe are required so periods are only ever compared like for like.")
    groups = parse_csv(text, reach_unit=reach_unit, universe_size=universe_size)
    recs = groups[period_type]
    if not recs:
        raise BarbImportError(f"The CSV has no {period_type.replace('_', '-')} columns with data.")
    end = period_start + timedelta(days=PERIOD_TYPES[period_type])
    now = iso(utcnow())
    cols = ["period_type", "period_start", "period_end", "basis", "universe", "channel", "reach_thousands", "reach_pct", "share_pct",
            "avg_daily_minutes", "universe_size", "minutes_basis", "imported_at"]
    ext._ensure_barb()
    ext._run(f"INSERT OR REPLACE INTO barb_weekly ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",  # nosec B608 - fixed columns
             [(period_type, period_start.isoformat(), end.isoformat(), basis.strip(), universe.strip(), r["channel"], r["reach_thousands"],
               r["reach_pct"], r["share_pct"], r["avg_daily_minutes"], universe_size, minutes_basis, now) for r in recs],
             many=True, write=True)
    return {"status": "success", "imported": len(recs), "period_type": period_type, "period_start": period_start.isoformat(),
            "period_end": end.isoformat()}


def resolve_type(ext: Ext, requested: str | None = None) -> str:
    """The period type to show: the one asked for, else whichever type holds the most recent imported period (week on a tie)."""
    if requested:
        return requested
    ext._ensure_barb()
    rows = ext._run("SELECT period_type, MAX(period_start) AS latest FROM barb_weekly GROUP BY period_type")
    best = sorted(rows, key=lambda r: (r["latest"], r["period_type"] == "week"), reverse=True)
    return best[0]["period_type"] if best else "week"


# -- reads ------------------------------------------------------------------------------------------------------------------
def periods(ext: Ext, period_type: str | None = None) -> list[dict]:
    ext._ensure_barb()
    sql = "SELECT period_type, period_start, period_end, basis, universe, MAX(universe_size) AS universe_size, MAX(imported_at) AS imported_at, " \
          "MAX(minutes_basis) AS minutes_basis, COUNT(*) AS channels FROM barb_weekly "
    args: tuple = ()
    if period_type:
        sql += "WHERE period_type=? "
        args = (period_type,)
    return ext._run(sql + "GROUP BY period_type, period_start, basis, universe ORDER BY period_start DESC", args)


def _rows(ext: Ext, p: dict) -> list[dict]:
    return ext._run("SELECT * FROM barb_weekly WHERE period_type=? AND period_start=? AND basis=? ORDER BY channel",
                    (p["period_type"], p["period_start"], p["basis"]))


def _broadcasters(rows: list[dict]) -> list[dict]:
    """BBC, ITV, Channel 4 and Channel 5. Share is additive across a family's channels; reach is not, so reach is only
    reported from an explicit total row published by Barb."""
    out = []
    for fid, name, domain, _ in FAMILIES:
        fam = [r for r in rows if family_of(r["channel"]) == fid]
        total = next((r for r in fam if TOTAL_ROW.match(r["channel"])), None)
        chans = [r for r in fam if r is not total]
        shares = [r["share_pct"] for r in chans if r["share_pct"] is not None]
        if total is not None and total["share_pct"] is not None:
            share, how = total["share_pct"], "published_total"
        elif shares and len(shares) == len(chans):
            share, how = round(sum(shares), 2), "sum_of_channels"
        else:
            share, how = None, None            # some channels have no published share: a partial sum would understate it
        out.append({"id": fid, "name": name, "domain": domain, "share_pct": share, "share_method": how,
                    "reach_thousands": total["reach_thousands"] if total else None, "reach_pct": total["reach_pct"] if total else None,
                    "avg_daily_minutes": total["avg_daily_minutes"] if total else None, "channels": [r["channel"] for r in chans]})
    return out


def _period_block(p: dict) -> dict:
    return {"type": p["period_type"], "start": p["period_start"], "end": p["period_end"], "days": 7 if p["period_type"] == "week" else 28,
            "basis": p["basis"], "universe": p["universe"], "universe_size": p["universe_size"]}


def audience(ext: Ext, period_type: str = "week", start: str | None = None) -> dict:
    """Latest (or the requested) reporting period with change versus the immediately preceding comparable period."""
    ps = periods(ext, period_type)
    base = {"source": SOURCE, "source_url": SOURCE_URL, "classification": "Official audience measurement (Barb)",
            "update_method": "authorised_import", "last_updated": max((p["imported_at"] for p in ps), default=None)}
    if not ps:
        return {**base, "available": False, "period": None, "channels": [], "broadcasters": [], "total_reach": None,
                "reason": "No Barb weekly viewing summary has been imported. Barb offers no public API and its site is not scraped; "
                          "an administrator imports the CSV downloaded from the weekly viewing summary page."}
    cur = next((p for p in ps if p["period_start"] == start), None) if start else ps[0]
    if cur is None:
        return {**base, "available": False, "period": None, "channels": [], "broadcasters": [], "total_reach": None,
                "reason": f"No {period_type} period starting {start} has been imported."}
    rows = _rows(ext, cur)
    ps_start, ps_end = change.previous_period(date.fromisoformat(cur["period_start"]), date.fromisoformat(cur["period_end"]), period_type)
    prev = next((p for p in ps if p["period_start"] == ps_start.isoformat() and p["basis"] == cur["basis"]), None)
    prev_rows = {r["channel"]: r for r in _rows(ext, prev)} if prev else {}
    ok, why = (change.comparability({**cur, "period_type": period_type}, {**prev, "period_type": period_type}) if prev else (False, None))
    if not prev:
        why = f"The previous {period_type.replace('_', '-')} period ({ps_start.isoformat()}) has not been imported."

    def delta(cur_v, key, name):
        prev_v = prev_rows.get(name, {}).get(key) if prev else None
        return change.compare(cur_v, prev_v, comparable=ok or not prev, incomparable_reason=why)

    channels = [{**{k: r[k] for k in ("channel", "reach_thousands", "reach_pct", "share_pct", "avg_daily_minutes")},
                 "family": family_of(r["channel"]),
                 "change": {"reach_thousands": delta(r["reach_thousands"], "reach_thousands", r["channel"]),
                            "share_pct": delta(r["share_pct"], "share_pct", r["channel"]),
                            "avg_daily_minutes": delta(r["avg_daily_minutes"], "avg_daily_minutes", r["channel"])}}
                for r in rows]
    prev_b = {b["id"]: b for b in _broadcasters(list(prev_rows.values()))} if prev else {}
    brs = []
    for b in _broadcasters(rows):
        pb = prev_b.get(b["id"], {})
        brs.append({**b, "change": {"share_pct": change.compare(b["share_pct"], pb.get("share_pct"), comparable=ok or not prev, incomparable_reason=why),
                                    "reach_thousands": change.compare(b["reach_thousands"], pb.get("reach_thousands"), comparable=ok or not prev, incomparable_reason=why)}})
    # The all-TV total is the file's own "Total TV" row. Never an "All <network> (TV sets)" row: those are per-network and also match a loose pattern.
    total_row = next((r for r in rows if re.fullmatch(r"total\s+tv", r["channel"].strip(), re.I)), None) \
        or next((r for r in rows if re.match(r"^total\b.*\b(tv|viewing|channels)\b", r["channel"], re.I)), None)
    return {**base, "available": True, "period": _period_block(cur),
            "previous_period": _period_block(prev) if prev else None, "comparison_note": None if (ok or not prev) else why or None,
            "missing_previous": None if prev else why, "channels": channels, "broadcasters": brs,
            "total_reach": ({"thousands": total_row["reach_thousands"], "pct": total_row["reach_pct"], "channel": total_row["channel"]}
                            if total_row else None),
            "available_periods": [{"start": p["period_start"], "end": p["period_end"], "type": p["period_type"]} for p in ps]}


def history(ext: Ext, period_type: str = "week", limit: int = 52) -> dict:
    """Per-broadcaster share and reach series across imported periods of one basis (the latest basis)."""
    ps = periods(ext, period_type)
    if not ps:
        return {"available": False, "period_type": period_type, "points": [], "series": []}
    basis = ps[0]["basis"]
    same = sorted([p for p in ps if p["basis"] == basis], key=lambda p: p["period_start"])[-limit:]
    points = [{"period_start": p["period_start"], "period_end": p["period_end"],
               "broadcasters": {b["id"]: {"share_pct": b["share_pct"], "reach_thousands": b["reach_thousands"], "reach_pct": b["reach_pct"],
                                          "avg_daily_minutes": b["avg_daily_minutes"]} for b in _broadcasters(_rows(ext, p))}} for p in same]
    series = [{"id": fid, "name": name, "share_pct": [pt["broadcasters"][fid]["share_pct"] for pt in points],
               "reach_thousands": [pt["broadcasters"][fid]["reach_thousands"] for pt in points]} for fid, name, _, _ in FAMILIES]
    return {"available": True, "period_type": period_type, "basis": basis, "labels": [p["period_start"] for p in same], "points": points,
            "series": series, "gaps": _gaps(same, period_type),
            "note": "Periods that were not imported are gaps, never interpolated or shown as zero."}


def _gaps(ps: list[dict], period_type: str) -> list[str]:
    """Start dates of periods missing between imported ones."""
    step = timedelta(days=7 if period_type == "week" else 28)
    starts = [date.fromisoformat(p["period_start"]) for p in ps]
    gaps: list[str] = []
    for a, b in zip(starts, starts[1:]):
        d = a + step
        while d < b:
            gaps.append(d.isoformat())
            d += step
    return gaps


def viewing_hours(ext: Ext, period_type: str = "week") -> dict:
    """Published average daily minutes converted to hours. Aggregate hours only with a matching universe and per-person minutes."""
    ps = periods(ext, period_type)
    base = {"source": SOURCE, "source_url": SOURCE_URL, "classification": "Official audience measurement (Barb)"}
    if not ps:
        return {**base, "available": False, "reason": "No Barb weekly viewing summary has been imported."}
    cur = ps[0]
    rows = _rows(ext, cur)
    days = 7 if period_type == "week" else 28
    per_person = cur["minutes_basis"] == "per_person"
    items = []
    for r in rows:
        m = r["avg_daily_minutes"]
        items.append({"channel": r["channel"], "family": family_of(r["channel"]), "avg_daily_minutes": m,
                      "avg_daily_hours": change.minutes_to_hours(m), "avg_weekly_hours": change.minutes_to_hours(change.weekly_minutes(m)),
                      "aggregate_hours": change.aggregate_viewing_hours(m, r["universe_size"], days, per_person)})
    by_b = []
    for fid, name, _, _ in FAMILIES:
        fam = [i for i in items if i["family"] == fid]
        total = next((i for i in fam if TOTAL_ROW.match(i["channel"])), None)
        by_b.append({"id": fid, "name": name, "avg_daily_hours": total["avg_daily_hours"] if total else None,
                     "avg_weekly_hours": total["avg_weekly_hours"] if total else None,
                     "note": None if total else "Barb publishes minutes per channel; minutes are not summed across channels because "
                                                "per-channel averages need not share one population."})
    hist_pts = []
    for p in sorted([p for p in ps if p["basis"] == cur["basis"]], key=lambda p: p["period_start"]):
        tot = next((r for r in _rows(ext, p) if re.match(r"^(total|all)\b.*\b(tv|viewing|channels)\b", r["channel"], re.I)), None)
        m = tot["avg_daily_minutes"] if tot else None
        hist_pts.append({"period_start": p["period_start"], "avg_daily_hours": change.minutes_to_hours(m),
                         "avg_weekly_hours": change.minutes_to_hours(change.weekly_minutes(m))})
    uni = cur["universe_size"]
    note = ("Aggregate viewing hours need per-person minutes and the size of the matching universe." if not (uni and per_person) else None)
    return {**base, "available": True, "period": _period_block(cur), "minutes_basis": cur["minutes_basis"], "channels": items,
            "broadcasters": by_b, "history": hist_pts, "aggregate_note": note,
            "conversion": "hours = published minutes / 60; weekly = average daily x 7"}
