"""Pure query functions over processed records. They filter and reshape; they never estimate, interpolate or fill gaps."""
from collections import defaultdict

PSB_SCOPES = ("First-run UK originations", "Total")
PSB_TIMES = ("All Day", "Daytime", "Peak")


class UnknownFilter(ValueError):
    """A filter value that does not exist in the data. `valid` lists what does."""

    def __init__(self, field: str, value: str, valid: list[str]):
        super().__init__(f"Unknown {field} '{value}'")
        self.field, self.valid = field, valid


def _in_range(year: int, lo: int | None, hi: int | None) -> bool:
    return (lo is None or year >= lo) and (hi is None or year <= hi)


def _pivot(rows: list[dict], key: str, lo: int | None, hi: int | None, value: str = "value") -> list[dict]:
    """[{key, year, value}] -> [{key, points: [{year, value}]}] with years ascending."""
    grouped: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        if _in_range(r["year"], lo, hi):
            grouped[r[key]].append({"year": r["year"], "value": r[value]})
    return [{key: k, "points": sorted(v, key=lambda p: p["year"])} for k, v in sorted(grouped.items())]


def radio(rec: dict, lo: int | None, hi: int | None, segment: str | None) -> dict:
    a = rec["analytics"]
    if segment and segment not in a["segments"]:
        raise UnknownFilter("segment", segment, a["segments"])
    rows = [r for r in a["series"] if segment in (None, r["segment"])]
    return {"unit": a["unit"], "unit_basis": a["unit_basis"], "price_basis": a["price_basis"], "segments": a["segments"],
            "series": _pivot(rows, "segment", lo, hi), "summary": a["summary"], "latest_year": a["latest_year"],
            "previous_year": a["previous_year"], "reconciliation": a["reconciliation"]}


def tv(rec: dict, lo: int | None, hi: int | None, chart: str | None, metric: str | None) -> dict:
    a = rec["analytics"]
    charts = a["charts"]
    if metric and metric not in {c["metric"] for c in charts}:
        raise UnknownFilter("metric", metric, sorted({c["metric"] for c in charts}))
    pool = [c for c in charts if metric in (None, c["metric"])]
    if chart is None:
        chart = next((c["chart"] for c in pool if c["chart"] == "Total revenues by type (£)"), pool[0]["chart"] if pool else None)
    chosen = next((c for c in pool if c["chart"] == chart), None)
    if chosen is None:
        raise UnknownFilter("chart", chart or "", [c["chart"] for c in pool])
    grouped: dict[tuple, list[dict]] = defaultdict(list)
    for f in a["facts"]:
        if f["chart"] == chosen["chart"] and f["metric"] == chosen["metric"] and _in_range(f["year"], lo, hi):
            grouped[(f["channel_type"], f["breakdown"])].append({"year": f["year"], "value": f["value"], "nominal": f["nominal"]})
    series = [{"channel_type": ct, "breakdown": b, "points": sorted(p, key=lambda x: x["year"])} for (ct, b), p in sorted(grouped.items())]
    note_ids = {f["note"] for f in a["facts"] if f["chart"] == chosen["chart"] and f["note"]}
    return {"kpis": a["kpis"], "charts": charts, "selected": chosen, "series": series, "latest_year": a["latest_year"],
            "price_note": "Value is CPI adjusted; the price base year is given per chart. Nominal is the unadjusted figure (blank for hours).",
            "source_notes": [a["notes"][n] for n in sorted(note_ids) if n in a["notes"]][:3]}


def psb(hours: dict | None, spend: dict | None, lo: int | None, hi: int | None, scope: str, time_of_day: str, genre: str | None) -> dict:
    if scope not in PSB_SCOPES:
        raise UnknownFilter("scope", scope, list(PSB_SCOPES))
    if time_of_day not in PSB_TIMES:
        raise UnknownFilter("time_of_day", time_of_day, list(PSB_TIMES))
    out: dict = {"scope": scope, "time_of_day": time_of_day, "available": {"hours_spend": hours is not None, "spend_by_source": spend is not None}}
    if hours is not None:
        a = hours["analytics"]
        if genre and genre not in a["genres"]:
            raise UnknownFilter("genre", genre, a["genres"])

        def view(rows: list[dict], key: str, measure: str) -> list[dict]:
            sel = [r for r in rows if r["measure"] == measure and r["scope"] == scope and r["time_of_day"] == time_of_day]
            return _pivot(sel, key, lo, hi)

        latest = a["latest_year"]
        subs = sorted(({"genre": r["genre"], "sub_genre": r["sub_genre"], "hours": r["value"]} for r in a["sub_genre_hours"]
                       if r["year"] == latest and r["scope"] == scope and (genre is None or r["genre"] == genre)),
                      key=lambda r: -r["hours"])[:15]
        out |= {"kpis": a["kpis"], "channels": a["channels"], "genres": a["genres"], "latest_year": latest,
                "units": {"hours": a["unit_hours"], "spend": a["unit_spend"], "spend_basis": a["unit_basis"], "price_basis": a["price_basis"]},
                "hours_by_channel": view(a["by_channel"], "channel", "Hours"), "spend_by_channel": view(a["by_channel"], "channel", "Spend"),
                "hours_by_genre": view(a["by_genre"], "genre", "Hours"), "spend_by_genre": view(a["by_genre"], "genre", "Spend"),
                "top_sub_genres": subs, "reconciliation": a["reconciliation"]}
    if spend is not None:
        s = spend["analytics"]
        grouped: dict[tuple, list[dict]] = defaultdict(list)
        for f in s["facts"]:
            if _in_range(f["year"], lo, hi):
                grouped[(f["chart"], f["type"])].append({"year": f["year"], "value": f["value"]})
        out["spend_by_source"] = {"unit": s["unit"], "unit_basis": s["unit_basis"], "price_basis": s["price_basis"], "kpis": s["kpis"],
                                  "series": [{"chart": c, "type": t, "points": sorted(p, key=lambda x: x["year"])}
                                             for (c, t), p in sorted(grouped.items())]}
    return out


def telecoms(rec: dict, lo: int | None, hi: int | None, sector: str | None, title: str | None) -> dict:
    a = rec["analytics"]
    if sector and sector not in a["sectors"]:
        raise UnknownFilter("sector", sector, a["sectors"])
    catalogue = [s for s in a["series"] if sector in (None, s["sector"])]
    out = {"kpis": a["kpis"], "sectors": a["sectors"], "series": catalogue, "latest_year": a["latest_year"], "selected": None, "points": [],
           "categories": []}
    if title:
        chosen = next((s for s in a["series"] if s["title"] == title), None)
        if chosen is None:
            raise UnknownFilter("title", title, [s["title"] for s in catalogue][:50])
        out["selected"] = chosen | {"source_note": a["notes"].get(chosen["note"]) if chosen["note"] else None}
        out["points"] = sorted(({"year": f["year"], "value": f["value"]} for f in a["facts"]
                                if f["title"] == title and "year" in f and _in_range(f["year"], lo, hi)), key=lambda p: p["year"])
        out["categories"] = [{"category": f["category"], "value": f["value"]} for f in a["facts"] if f["title"] == title and "category" in f]
    return out


def overview(records: dict[str, dict | None]) -> dict:
    """Headline figures: every KPI is one published row (value, year and unit as given); nothing is summed across datasets."""
    kpis = []
    for dataset_id, rec in records.items():
        if rec is None or not rec.get("analytics"):
            continue
        a = rec["analytics"]
        if "kpis" in a:
            kpis += [{**k, "dataset_id": dataset_id, "sector": rec["sector"]} for k in a["kpis"]]
        if dataset_id == "commercial-radio":
            kpis += [{"id": "commercial-radio-total", "label": "Total commercial radio revenue", "year": a["latest_year"], "value": s["value"],
                      "previous": s["previous"], "units": a["unit"], "unit_inferred": True, "change": s["change"],
                      "change_pct": s["change_pct"], "dataset_id": dataset_id, "sector": rec["sector"]}
                     for s in a["summary"] if s["segment"] == "Total commercial"]
    return {"kpis": kpis}
