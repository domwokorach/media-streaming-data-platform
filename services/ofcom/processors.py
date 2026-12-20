"""One processor per dataset: stream the rows once, keep only what the analytics need, and report every row that was skipped."""
import hashlib
import re
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field

from .schema import YEAR, Issues, clean, parse_number


@dataclass
class Processed:
    analytics: dict
    years: list[int]
    notes: list[str] = field(default_factory=list)       # file-level notes (footnotes) worth showing next to the data
    sample: list[dict] = field(default_factory=list)


def _year(value) -> int | None:
    text = clean(value)
    if text.endswith(".0"):
        text = text[:-2]
    return int(text) if YEAR.match(text) else None


def _change(latest: float | None, previous: float | None) -> dict:
    pct = round(100 * (latest - previous) / previous, 1) if latest is not None and previous not in (None, 0) else None
    return {"change": None if latest is None or previous is None else round(latest - previous, 3), "change_pct": pct}


def _sample(header: list[str], row, store: list[dict], limit: int = 20) -> None:
    if len(store) < limit:
        store.append({h: clean(row[i]) if i < len(row) else "" for i, h in enumerate(header)})


def _note_id(text: str, notes: dict[str, str]) -> str:
    nid = hashlib.sha1(text.encode(), usedforsecurity=False).hexdigest()[:8]
    notes.setdefault(nid, text)
    return nid


# -- commercial radio ------------------------------------------------------------------------------
def process_radio(header: list[str], rows: Iterable, issues: Issues) -> Processed:
    idx = {h: i for i, h in enumerate(header)}
    facts: dict[tuple[int, str], float] = {}
    notes: list[str] = []
    sample: list[dict] = []
    for row in rows:
        _sample(header, row, sample)
        year = _year(row[idx["Year"]]) if len(row) > idx["Year"] else None
        seg = clean(row[idx["Segment"]]) if len(row) > idx["Segment"] else ""
        if year is None:
            text = clean(row[0]) if row else ""
            if text:
                notes.append(text[:700])
                issues.add("info", "footnote_rows", "Footnote text found below the data (kept as a dataset note, not loaded as data)", text)
            else:
                issues.add("info", "blank_rows", "Blank rows skipped")
            continue
        try:
            value = parse_number(row[idx["Nominal"]])
        except (ValueError, IndexError):
            value = None
        if not seg or value is None:
            issues.add("warning", "row_skipped", "Row without a segment or a numeric value skipped", ",".join(map(clean, row)))
            continue
        if (year, seg) in facts:
            issues.add("warning", "duplicate_key", "Duplicate (year, segment): the later value is kept", f"{year} {seg}")
        facts[(year, seg)] = value
    years = sorted({y for y, _ in facts})
    total_name = "Total commercial"
    segments = sorted({s for _, s in facts}, key=lambda s: (s != total_name, s))
    series = [{"year": y, "segment": s, "value": v} for (y, s), v in sorted(facts.items())]
    latest = years[-1] if years else None
    prev = years[-2] if len(years) > 1 else None
    summary = [{"segment": s, "value": facts.get((latest, s)), "previous": facts.get((prev, s)),
                **_change(facts.get((latest, s)), facts.get((prev, s)))} for s in segments] if latest else []
    mismatched = []
    for y in years:                                 # the components published for a year should add up to its total
        parts = [v for (yy, s), v in facts.items() if yy == y and s != total_name]
        if (y, total_name) in facts and abs(sum(parts) - facts[(y, total_name)]) > 1.5:
            mismatched.append(y)
    if mismatched:
        issues.add("warning", "components_do_not_sum", "Segments do not add up to 'Total commercial' (rounding > 1.5)", str(mismatched))
    return Processed({"unit": "£m", "unit_basis": "inferred", "price_basis": "nominal", "segments": segments, "series": series,
                      "latest_year": latest, "previous_year": prev, "summary": summary,
                      "reconciliation": {"years_checked": len(years), "mismatched_years": mismatched}}, years, notes, sample)


# -- TV industry -----------------------------------------------------------------------------------
_PRICES = re.compile(r"CPI at (\d{4}) prices", re.I)
_TV_KPIS = [   # (label, metric, chart, breakdown). Each is one published row: nothing is summed.
    ("Linear TV advertising", "Revenues (£)", "Linear vs online (£)", "Linear TV"),
    ("Broadcaster VoD advertising", "Revenues (£)", "Linear vs online (£)", "Broadcaster VoD"),
    ("Subscription VoD revenue", "Revenues (£)", "Total revenues by type (£)", "Subscription VoD"),
    ("Pay TV revenue", "Revenues (£)", "Total revenues by type (£)", "Pay TV"),
    ("PSB network programme spend", "Spend (£)", "Total by channel type", "Five main PSB channels (network)"),
    ("Sports channel programme spend", "Spend (£)", "Total by channel type", "Sports channels"),
    ("News programme spend, multichannel", "Spend (£)", "Total by genre (multichannel)", "News"),
    ("News output, multichannel (hours)", "Output (hours)", "Total by genre (multichannel)", "News"),
]


def process_tv(header: list[str], rows: Iterable, issues: Issues) -> Processed:
    ix = {h: i for i, h in enumerate(header)}
    facts: list[dict] = []
    notes: dict[str, str] = {}
    sample: list[dict] = []
    seen: set[tuple] = set()
    for row in rows:
        _sample(header, row, sample)
        if len(row) < len(header):
            issues.add("warning", "short_row", "Row with fewer cells than the header skipped", ",".join(map(clean, row)))
            continue
        year = _year(row[ix["Year"]])
        try:
            value = parse_number(row[ix["Value"]])
            nominal = parse_number(row[ix["Nominal value"]])
        except ValueError:
            issues.add("warning", "non_numeric_value", "Non-numeric Value skipped", clean(row[ix["Value"]]))
            continue
        if year is None or value is None:
            issues.add("warning", "row_skipped", "Row without a year or a Value skipped", ",".join(map(clean, row))[:120])
            continue
        note = clean(row[ix["Source notes"]])
        base = _PRICES.search(note)
        key = (year, clean(row[ix["Metric"]]), clean(row[ix["Chart"]]), clean(row[ix["Channel type"]]), clean(row[ix["Breakdown"]]))
        if key in seen:
            issues.add("warning", "duplicate_key", "Duplicate (year, metric, chart, channel type, breakdown): kept", str(key))
        seen.add(key)
        facts.append({"year": year, "metric": key[1], "chart": key[2], "channel_type": key[3], "breakdown": key[4],
                      "units": clean(row[ix["Units"]]), "value": value, "nominal": nominal,
                      "price_base": int(base.group(1)) if base else None, "note": _note_id(note, notes) if note else None})
    years = sorted({f["year"] for f in facts})
    kpis = []
    for label, metric, chart, breakdown in _TV_KPIS:
        match = [f for f in facts if f["metric"] == metric and f["chart"] == chart and f["breakdown"] == breakdown]
        pts = {f["year"]: f for f in match}
        if not pts or len(pts) != len(match):         # nothing published, or the selector is ambiguous: show nothing rather than guess
            continue
        y = max(pts)
        cur, prev = pts[y], pts.get(y - 1)
        kpis.append({"id": re.sub(r"\W+", "-", label.lower()).strip("-"), "label": label, "chart": chart, "metric": cur["metric"],
                     "year": y, "value": cur["value"], "previous": prev["value"] if prev else None, "units": cur["units"],
                     "price_base": cur["price_base"], **_change(cur["value"], prev["value"] if prev else None)})
    charts = sorted({(f["metric"], f["chart"], f["units"], f["price_base"]) for f in facts})
    return Processed({"facts": facts, "notes": notes, "kpis": kpis, "latest_year": years[-1] if years else None,
                      "charts": [{"metric": m, "chart": c, "units": u, "price_base": p} for m, c, u, p in charts]}, years, [], sample)


# -- PSB hours and spend (73 MB, 308k rows: aggregated while streaming) --------------------------------
_PSB_CHANNEL, _PSB_GENRE = "PSB output and spend, by channel", "PSB output and spend, by genre"
_PSB_MATRIX, _PSB_SUB, _PSB_3P = "PSB hours of output, by genre", "PSB hours of output, by sub-genre", "PSB third party spend, by genre"


def process_psb_hours(header: list[str], rows: Iterable, issues: Issues) -> Processed:
    ix = {h: i for i, h in enumerate(header)}
    need = max(ix[h] for h in ("Legend", "Year", "First-run or total", "Time of day", "Value", "Category", "Chart"))
    by_channel: dict[tuple, float] = defaultdict(float)
    by_genre: dict[tuple, float] = defaultdict(float)
    matrix: dict[tuple, float] = defaultdict(float)
    sub: dict[tuple, float] = defaultdict(float)
    third: dict[tuple, float] = defaultdict(float)
    sample: list[dict] = []
    read = loaded = 0
    all_years: set[int] = set()
    for row in rows:
        read += 1
        _sample(header, row, sample)
        if len(row) <= need:
            issues.add("warning", "short_row", "Row with fewer cells than the header skipped", ",".join(map(clean, row))[:120])
            continue
        year = _year(row[ix["Year"]])
        try:
            value = parse_number(row[ix["Value"]])
        except ValueError:
            value = None
        if year is None or value is None:
            issues.add("warning", "row_skipped", "Row without a year or a numeric Value skipped", ",".join(map(clean, row))[:120])
            continue
        if value < 0:
            issues.add("info", "negative_value", "Negative values are kept as published", f"{clean(row[ix['Legend']])} {year} {value}")
        chart, legend, cat = clean(row[ix["Chart"]]), clean(row[ix["Legend"]]), clean(row[ix["Category"]])
        fr, tod = clean(row[ix["First-run or total"]]), clean(row[ix["Time of day"]])
        loaded += 1
        all_years.add(year)
        if chart == _PSB_CHANNEL:
            by_channel[(legend, year, cat, fr, tod)] += value
        elif chart == _PSB_GENRE:
            by_genre[(legend, year, cat, fr, tod)] += value
        elif chart == _PSB_MATRIX:
            matrix[(legend, cat, year, fr, tod)] += value                 # channel x genre hours
        elif chart == _PSB_SUB:
            if tod == "All Day":
                sub[(cat, legend, year, fr)] += value                     # genre -> sub-genre, all-day hours
        elif chart == _PSB_3P:
            third[(legend, year, fr, tod)] += value
        else:
            issues.add("warning", "unknown_chart", "Rows from an unrecognised chart were ignored", chart)
    issues.add("info", "unresolved_template_text", "The Source column contains the unresolved text 'Nominal-CPI text': the price basis of "
               "spend values is not stated, so spend is shown as published without inflation adjustment", count=1)
    years = sorted(all_years)
    rec = _psb_reconcile(by_channel, by_genre)
    latest = years[-1] if years else None
    prev = years[-2] if len(years) > 1 else None

    def total(src: dict, y: int, cat: str, fr: str) -> float | None:
        vals = [v for k, v in src.items() if k[1] == y and k[2] == cat and k[3] == fr and k[4] == "All Day"]
        return round(sum(vals), 2) if vals else None

    kpis = []
    for label, cat, fr, unit in (("PSB first-run UK originated hours", "Hours", "First-run UK originations", "hours"),
                                 ("PSB first-run UK originated spend", "Spend", "First-run UK originations", "£000"),
                                 ("PSB total hours of output", "Hours", "Total", "hours"), ("PSB total spend", "Spend", "Total", "£000")):
        cur, old = (total(by_channel, latest, cat, fr), total(by_channel, prev, cat, fr)) if latest else (None, None)
        if cur is not None:
            kpis.append({"id": re.sub(r"\W+", "-", label.lower()).strip("-"), "label": label, "year": latest, "value": cur,
                         "previous": old, "units": unit, "unit_inferred": unit == "£000", **_change(cur, old)})

    def flat(d: dict, names: tuple) -> list[dict]:
        return [dict(zip(names, k), value=round(v, 2)) for k, v in sorted(d.items())]

    return Processed({
        "unit_hours": "hours", "unit_spend": "£000", "unit_basis": "inferred", "price_basis": "unspecified",
        "channels": sorted({k[0] for k in by_channel}), "genres": sorted({k[0] for k in by_genre}), "latest_year": latest,
        "by_channel": flat(by_channel, ("channel", "year", "measure", "scope", "time_of_day")),
        "by_genre": flat(by_genre, ("genre", "year", "measure", "scope", "time_of_day")),
        "channel_genre_hours": flat(matrix, ("channel", "genre", "year", "scope", "time_of_day")),
        "sub_genre_hours": flat(sub, ("genre", "sub_genre", "year", "scope")),
        "third_party_spend": flat(third, ("genre", "year", "scope", "time_of_day")),
        "kpis": kpis, "reconciliation": rec, "rows_read": read, "rows_loaded": loaded}, years, [], sample)


def _psb_reconcile(by_channel: dict, by_genre: dict) -> dict:
    """The channel view and the genre view are the same totals sliced two ways: they must agree."""
    sums: dict[tuple, list[float]] = defaultdict(lambda: [0.0, 0.0])
    for (_, y, cat, fr, tod), v in by_channel.items():
        sums[(y, cat, fr, tod)][0] += v
    for (_, y, cat, fr, tod), v in by_genre.items():
        sums[(y, cat, fr, tod)][1] += v
    bad = [{"year": y, "measure": c, "scope": f, "time_of_day": t, "by_channel": round(a, 2), "by_genre": round(b, 2)}
           for (y, c, f, t), (a, b) in sorted(sums.items()) if abs(a - b) > max(1.0, 0.001 * max(a, b))]
    return {"groups_checked": len(sums), "mismatches": bad[:20], "mismatch_count": len(bad)}


# -- PSB spend by source (xlsx) -------------------------------------------------------------------------
def process_psb_spend(header: list[str], rows: Iterable, issues: Issues) -> Processed:
    ix = {h: i for i, h in enumerate(header)}
    facts, sample, sources = [], [], {}
    for row in rows:
        _sample(header, row, sample)
        year = _year(row[ix["Year"]])
        try:
            value = parse_number(row[ix["Value"]])
        except ValueError:
            value = None
        if year is None or value is None:
            issues.add("warning", "row_skipped", "Row without a year or a numeric Value skipped", ",".join(map(clean, row))[:120])
            continue
        facts.append({"year": year, "chart": clean(row[ix["Chart title"]]), "type": clean(row[ix["Type"]]),
                      "value_type": clean(row[ix["Value Type"]]), "value": value,
                      "note": _note_id(clean(row[ix["Source"]]), sources)})
    years = sorted({f["year"] for f in facts})
    latest = years[-1] if years else None
    by = defaultdict(dict)
    for f in facts:
        by[(f["chart"], f["type"])][f["year"]] = f["value"]
    kpis = []
    for (chart, typ), pts in sorted(by.items()):
        y = max(pts)
        kpis.append({"id": re.sub(r"\W+", "-", f"{chart} {typ}".lower()).strip("-"), "label": f"{typ}", "chart": chart, "year": y,
                     "value": pts[y], "previous": pts.get(y - 1), "units": "£", **_change(pts[y], pts.get(y - 1))})
    return Processed({"unit": "£", "unit_basis": "inferred", "price_basis": "nominal", "facts": facts, "notes": sources, "kpis": kpis,
                      "latest_year": latest}, years, [], sample)


# -- telecoms (wide xlsx -> tidy long) -------------------------------------------------------------------
_TELECOMS_FIXED = ("Title", "Legend", "Breakdown", "Units")
_TELECOMS_TAIL = ("Sector", "Metric", "Source", "Notes")
_TELECOMS_KPIS = [
    ("Retail fixed revenue", "Summary of UK telecoms revenues: Retail fixed"),
    ("Retail mobile revenue", "Summary of UK telecoms revenues: Retail mobile"),
    ("Wholesale revenue", "Summary of UK telecoms revenues: Wholesale services"),
    ("Monthly household spend, fixed", "Average monthly household spend on telecoms (£): Fixed voice and data"),
    ("Monthly household spend, mobile", "Average monthly household spend on telecoms (£): Mobile voice and data"),
]


def process_telecoms(header: list[str], rows: Iterable, issues: Issues) -> Processed:
    ix = {h: i for i, h in enumerate(header)}
    year_cols = [(h, int(h)) for h in header if YEAR.match(h)]
    category_cols = [h for h in header if h not in _TELECOMS_FIXED + _TELECOMS_TAIL and not YEAR.match(h)]
    facts: list[dict] = []
    notes: dict[str, str] = {}
    sample: list[dict] = []
    series: dict[str, dict] = {}
    placeholders = 0
    for row in rows:
        _sample(header, row, sample)
        title = clean(row[ix["Title"]]) if len(row) > ix["Title"] else ""
        if not title:
            issues.add("warning", "row_skipped", "Row without a Title skipped", ",".join(map(clean, row))[:120])
            continue
        meta = {"title": title, "legend": clean(row[ix["Legend"]]), "breakdown": clean(row[ix["Breakdown"]]),
                "unit": clean(row[ix["Units"]]) or None, "sector": clean(row[ix["Sector"]]), "metric": clean(row[ix["Metric"]])}
        src = " ".join(t for t in (clean(row[ix["Source"]]), clean(row[ix["Notes"]])) if t)
        nid = _note_id(src, notes) if src else None
        entry = series.setdefault(title, {**meta, "years": [], "categories": [], "note": nid})
        for name in [h for h, _ in year_cols] + category_cols:
            cell = row[ix[name]] if ix[name] < len(row) else None
            try:
                value = parse_number(cell)
            except ValueError:
                issues.add("warning", "non_numeric_value", "Non-numeric cell skipped", f"{title} / {name}: {clean(cell)}")
                continue
            if value is None:
                placeholders += clean(cell) != ""
                continue
            if YEAR.match(name):
                facts.append({"title": title, "year": int(name), "value": value})
                entry["years"].append(int(name))
            else:
                facts.append({"title": title, "category": name, "value": value})
                entry["categories"].append(name)
    if placeholders:
        issues.add("info", "not_published", "Cells holding '-' (not published for that year) are treated as missing, never as zero", count=placeholders)
    years = sorted({f["year"] for f in facts if "year" in f})
    index = []
    for t, e in series.items():
        index.append({**{k: e[k] for k in ("title", "legend", "breakdown", "unit", "sector", "metric", "note")},
                      "first_year": min(e["years"]) if e["years"] else None, "last_year": max(e["years"]) if e["years"] else None,
                      "categories": sorted(set(e["categories"]))})
    kpis = []
    for label, title in _TELECOMS_KPIS:
        pts = {f["year"]: f["value"] for f in facts if f["title"] == title and "year" in f}
        if pts:
            y = max(pts)
            kpis.append({"id": re.sub(r"\W+", "-", label.lower()).strip("-"), "label": label, "title": title, "year": y,
                         "value": pts[y], "previous": pts.get(y - 1), "units": series[title]["unit"], **_change(pts[y], pts.get(y - 1))})
    return Processed({"facts": facts, "series": sorted(index, key=lambda e: e["title"]), "notes": notes, "kpis": kpis,
                      "latest_year": years[-1] if years else None, "sectors": sorted({e["sector"] for e in index if e["sector"]}),
                      "year_columns": [y for _, y in year_cols], "category_columns": category_cols}, years, [], sample)


PROCESSORS = {"tv-industry": process_tv, "commercial-radio": process_radio, "psb-hours-spend": process_psb_hours,
              "psb-spend-by-source": process_psb_spend, "telecoms": process_telecoms}
