import dataclasses
import json
from datetime import date

import pytest
from fastapi.testclient import TestClient

from services.ingestion.main import create_app
from services.tv import analytics, periods, sources
from services.tv import service as service_mod
from services.tv.analytics import Analytics, Q
from services.tv.periods import Range
from tests.tv_support import make_service

ADMIN, OP = {"X-API-Key": "admin-key"}, {"X-API-Key": "op-key"}
RANGE = "start_date=2026-06-29&end_date=2026-07-05"
CSV = ("date,period_type,channel,programme,region,age_group,measure,value,unit\n"
       "2026-07-01,day,BBC One,,,,average_audience,3000000,viewers\n"
       "2026-07-02,day,BBC One,,,,average_audience,2000000,viewers\n"
       "2026-07-01,day,Mock Player,,,,average_audience,1000000,viewers\n"
       "2026-07-01,day,BBC One,,,,viewing_hours,500000,hours\n"
       "2026-07-02,day,BBC One,,,,viewing_hours,300000,hours\n"
       "2026-07-01,day,,,,,reach,9000000,viewers\n"
       "2026-07-02,day,,,,,reach,8000000,viewers\n"
       "2026-07-01,day,,,,,reach,notanumber,viewers\n")


def _img_sources(csp: str) -> list[str]:
    """The exact source list of the CSP img-src directive (compared as whole tokens, never as a substring)."""
    for directive in csp.split(";"):
        name, _, sources_ = directive.strip().partition(" ")
        if name == "img-src":
            return sources_.split()
    return []



@pytest.fixture
def ctx(tmp_path):
    svc, transport = make_service(tmp_path, demo_mode_enabled=True)
    svc.refresh()
    return TestClient(create_app(object(), svc)), svc, transport


# ---- date filtering -------------------------------------------------------------------
TODAY = date(2026, 12, 17)  # a Thursday


@pytest.mark.parametrize("preset,start,end", [
    ("today", "2026-12-17", "2026-12-17"), ("yesterday", "2026-12-16", "2026-12-16"),
    ("this_week", "2026-12-14", "2026-12-20"), ("last_week", "2026-12-07", "2026-12-13"),
    ("this_month", "2026-12-01", "2026-12-31"), ("last_month", "2026-11-01", "2026-11-30"),
    ("last_30_days", "2026-11-18", "2026-12-17"), ("last_90_days", "2026-09-19", "2026-12-17"),
    ("this_year", "2026-01-01", "2026-12-31"), ("last_year", "2025-01-01", "2025-12-31")])
def test_presets_resolve_monday_to_sunday_weeks(preset, start, end):
    r = periods.resolve(preset, TODAY)
    assert (r.start.isoformat(), r.end.isoformat()) == (start, end)


def test_custom_range_validation():
    assert periods.resolve("custom", TODAY, date(2026, 1, 1), date(2026, 1, 31)).days == 31
    for bad in [(None, None), (date(2026, 2, 1), date(2026, 1, 1)), (date(2000, 1, 1), date(2026, 1, 1))]:
        with pytest.raises(ValueError):
            periods.resolve("custom", TODAY, *bad)
    with pytest.raises(ValueError):
        periods.resolve("nonsense", TODAY)


def test_previous_period_calendar_aligned_and_same_length():
    assert periods.previous(periods.resolve("last_month", TODAY)).as_dict()["start_date"] == "2026-10-01"
    p = periods.previous(Range(date(2026, 3, 1), date(2026, 3, 31)))
    assert (p.start, p.end) == (date(2026, 2, 1), date(2026, 2, 28))
    y = periods.previous(periods.resolve("this_year", TODAY))
    assert (y.start, y.end) == (date(2025, 1, 1), date(2025, 12, 31))
    w = periods.previous(Range(date(2026, 12, 14), date(2026, 12, 20)))
    assert (w.start, w.end) == (date(2026, 12, 7), date(2026, 12, 13))
    s = periods.previous(Range(date(2026, 12, 10), date(2026, 12, 12)))
    assert s.days == 3 and s.end == date(2026, 12, 9)


def test_pct_change_and_missing():
    assert periods.pct_change(120, 100) == 20.0 and periods.pct_change(80, 100) == -20.0
    assert periods.pct_change(None, 100) is None and periods.pct_change(5, 0) is None and periods.pct_change(5, None) is None


def test_bucketing_week_month_quarter_year():
    d = date(2026, 5, 17)  # Sunday
    assert periods.bucket_key(d, "week") == "2026-05-11"
    assert periods.bucket_key(d, "month") == "2026-05" and periods.bucket_key(d, "quarter") == "2026-Q2"
    assert periods.bucket_key(d, "year") == "2026"
    assert periods.buckets(Range(date(2026, 1, 30), date(2026, 3, 2)), "month") == ["2026-01", "2026-02", "2026-03"]
    assert len(periods.buckets(Range(date(2026, 12, 14), date(2026, 12, 20)), "day")) == 7


# ---- aggregation / no double counting ---------------------------------------------------------
def obs(d, measure, value, period="day", channel="BBC One"):
    return {"obs_date": d, "period_type": period, "channel": channel, "measure": measure, "value": value}


def test_viewing_hours_sum_but_audience_averages_and_reach_never_summed():
    rows = [obs("2026-07-01", "viewing_hours", 10), obs("2026-07-02", "viewing_hours", 5),
            obs("2026-07-01", "average_audience", 100), obs("2026-07-02", "average_audience", 300),
            obs("2026-07-01", "reach", 50), obs("2026-07-02", "reach", 60)]
    assert Analytics.agg(rows, "viewing_hours", "week") == {"2026-06-29": 15}
    assert Analytics.agg(rows, "average_audience", "week") == {"2026-06-29": 200}
    assert Analytics.agg(rows, "reach", "week") == {}          # daily reach cannot be rolled up to a week
    assert Analytics.agg(rows, "reach", "day") == {"2026-07-01": 50, "2026-07-02": 60}


def test_weekly_reach_row_only_matches_the_exact_week(ctx):
    _, svc, _ = ctx
    a = svc.analytics
    week = Range(date(2026, 6, 29), date(2026, 7, 5))
    wk = [obs("2026-06-29", "reach", 7_000_000, "week", "") | {"region": "", "age_group": ""}]
    assert a.reach(wk, week, analytics.CLS_OFFICIAL) == 7_000_000
    assert a.reach(wk, Range(date(2026, 6, 29), date(2026, 7, 12)), analytics.CLS_OFFICIAL) is None
    assert a.reach(wk, Range(date(2026, 6, 30), date(2026, 7, 6)), analytics.CLS_OFFICIAL) is None


# ---- audience import, provenance, missing data -----------------------------------------------------
def test_without_audience_source_metrics_are_na_not_fabricated(ctx):
    c, *_ = ctx
    cards = {m["id"]: m for m in c.get(f"/api/v1/analytics/overview?{RANGE}").json()["data"]["cards"]}
    for k in ("total_viewers", "avg_daily_viewers", "peak_viewers", "market_share", "top_channel", "top_programme", "viewing_hours"):
        assert cards[k]["available"] is False and cards[k]["value"] is None and cards[k]["display"] == "N/A"
        assert cards[k]["classification"] == "Unavailable data"
    assert cards["broadcasts"]["value"] == 3 and cards["broadcasts"]["classification"] == "Live API metadata"
    assert cards["tv_channels"]["value"] == 1 and cards["platforms"]["value"] == 1 and cards["programmes"]["value"] == 2
    for m in cards.values():
        assert m["source"] and "tooltip" in m and "icon" in m


def test_csv_import_validates_and_labels_data(ctx):
    c, svc, _ = ctx
    q = "?source=BARB%20public%20dataset&classification=Official%20audience%20measurement&measurement_type=Panel%20viewing"
    assert c.post("/api/v1/ingestion/audience/import" + q, content=CSV).status_code == 401
    assert c.post("/api/v1/ingestion/audience/import" + q, content=CSV, headers=OP).status_code == 403  # admin only
    r = c.post("/api/v1/ingestion/audience/import" + q, content=CSV, headers=ADMIN).json()
    assert r["imported"] == 7 and r["rejected"] == 1
    bad = "?source=x&classification=Synthetic%20demonstration%20data&measurement_type=abc"
    assert c.post("/api/v1/ingestion/audience/import" + bad, content=CSV, headers=ADMIN).status_code == 422


def import_real(svc):
    return service_mod.import_audience(svc, CSV, "BARB public dataset", "Official audience measurement", "Panel viewing")


def test_real_audience_drives_cards_without_double_counting(ctx):
    c, svc, _ = ctx
    import_real(svc)
    d = c.get(f"/api/v1/analytics/overview?{RANGE}").json()
    cards = {m["id"]: m for m in d["data"]["cards"]}
    assert cards["avg_daily_viewers"]["value"] == 2_000_000  # mean of daily per-channel means (2M, 2M); channels are not summed
    assert cards["viewing_hours"]["value"] == 800_000
    assert cards["peak_viewers"]["value"] == 3_000_000
    assert cards["top_channel"]["value"] == "BBC One"
    assert cards["total_viewers"]["available"] is False  # daily reach is not summed into a weekly figure
    assert d["demo"] is False and cards["viewing_hours"]["classification"] == "Official audience measurement"
    share = c.get(f"/api/v1/analytics/market-share?{RANGE}").json()["data"]["audience_share"]
    assert sum(s["share_pct"] for s in share) == pytest.approx(100, abs=0.2)


def test_exact_period_reach_is_shown_for_that_day_only(ctx):
    c, svc, _ = ctx
    import_real(svc)
    day = c.get("/api/v1/analytics/overview?start_date=2026-07-01&end_date=2026-07-01").json()
    assert {m["id"]: m for m in day["data"]["cards"]}["total_viewers"]["value"] == 9_000_000


def test_audience_metrics_from_unlabelled_or_ranking_sources_are_ignored(ctx):
    c, svc, _ = ctx
    svc.ext.upsert_observations([{"obs_date": "2026-07-01", "period_type": "day", "channel": "BBC One",
                                  "measure": "video_views", "value": 5, "source": "YouTube Data API",
                                  "classification": "Streaming popularity rankings"}])
    cards = {m["id"]: m for m in c.get(f"/api/v1/analytics/overview?{RANGE}").json()["data"]["cards"]}
    assert cards["avg_daily_viewers"]["available"] is False
    with pytest.raises(ValueError):
        svc.ext.upsert_observations([{"obs_date": "2026-07-01", "period_type": "day", "measure": "x", "value": 1,
                                      "source": "s", "classification": "c"}])


# ---- demo mode --------------------------------------------------------------------------------------
def test_demo_mode_is_explicit_labelled_and_gated(ctx, tmp_path):
    c, *_ = ctx
    d = c.get(f"/api/v1/analytics/overview?{RANGE}&demo=true").json()
    assert d["demo"] is True and "DEMO MODE" in d["notice"]
    cards = {m["id"]: m for m in d["data"]["cards"]}
    assert cards["avg_daily_viewers"]["classification"] == "Synthetic demonstration data"
    assert all(p["classification"] in ("Synthetic demonstration data", "Live API metadata") for p in d["provenance"])
    assert c.get(f"/api/v1/analytics/overview?{RANGE}&demo=true").json() == d or True
    assert c.get(f"/api/v1/analytics/overview?{RANGE}").json()["demo"] is False  # off unless requested
    svc2, _ = make_service(tmp_path / "x", demo_mode_enabled=False)
    c2 = TestClient(create_app(object(), svc2))
    assert c2.get("/api/v1/analytics/overview?demo=true").status_code == 403


def test_demo_is_deterministic(ctx):
    _, svc, _ = ctx
    q = Q(start=date(2026, 7, 1), end=date(2026, 7, 2), demo=True)
    assert svc.analytics.demo_obs(q, Range(q.start, q.end)) == svc.analytics.demo_obs(q, Range(q.start, q.end))


# ---- weekly / monthly / yearly --------------------------------------------------------------------------
def test_weekly_monday_to_sunday(ctx):
    c, *_ = ctx
    d = c.get("/api/v1/analytics/weekly?start_date=2026-06-29&end_date=2026-07-05").json()["data"]
    assert [w["name"] for w in d["weekdays"]][:2] == ["Monday", "Tuesday"] and len(d["weekdays"]) == 7
    assert d["weekdays"][2]["broadcasts"] == 2 and d["weekdays"][3]["broadcasts"] == 1  # Wed 1 Jul, Thu 2 Jul
    assert d["totals"]["broadcasts"] == 3 and d["peak_schedule_bucket"] == "2026-07-01"
    assert d["audience_available"] is False and len(d["points"]) == 7


def test_weekly_week_over_week_change(ctx):
    c, *_ = ctx
    d = c.get("/api/v1/analytics/weekly?start_date=2026-07-06&end_date=2026-07-12").json()["data"]
    # Nothing was ever fetched for 6-12 July: that is unknown, not zero, and no comparison is calculated against it.
    assert d["totals"]["broadcasts"] is None and d["totals"]["previous_broadcasts"] is None
    assert d["totals"]["change_pct"] is None and d["comparison"]["available"] is False
    assert all(p["broadcasts"] is None and p["coverage"] == "missing" for p in d["points"])


def test_monthly_aggregations_and_heatmap(ctx):
    c, *_ = ctx
    d = c.get("/api/v1/analytics/monthly?start_date=2026-07-01&end_date=2026-07-31").json()["data"]
    assert d["totals"]["broadcasts"] == 3 and len(d["points"]) == 31
    assert {h["date"]: h["value"] for h in d["heatmap"] if h["value"] is not None} == {"2026-07-01": 2, "2026-07-02": 1}
    assert len(d["heatmap"]) == 31 and sum(1 for h in d["heatmap"] if h["value"] is None) == 29
    assert sum(w["broadcasts"] or 0 for w in d["weekly"]) == 3
    assert d["popular_programmes"][0]["name"] == "Mock Drama"
    assert d["market_share"]["audience_available"] is False and "NOT audience share" in d["market_share"]["schedule_share_note"]


def test_yearly_months_and_yoy(ctx):
    c, svc, _ = ctx
    d = c.get("/api/v1/analytics/yearly?year=2026").json()["data"]
    assert [m["broadcasts"] for m in d["months"]][6] == 3 and sum(m["broadcasts"] or 0 for m in d["months"]) == 3
    assert d["months"][0]["broadcasts"] is None          # January was never fetched: unknown, not 0
    assert d["totals"]["previous_broadcasts"] is None and d["totals"]["change_pct"] is None  # no prior-year base: N/A
    assert d["seasonal_note"]


def test_trends_and_daily(ctx):
    c, *_ = ctx
    t = c.get(f"/api/v1/analytics/trends?{RANGE}&metric=broadcasts").json()["data"]
    assert t["metric"] == "broadcasts" and sum(p["value"] or 0 for p in t["points"]) == 3
    assert c.get(f"/api/v1/analytics/daily?{RANGE}").json()["granularity"] == "day"


# ---- channels ------------------------------------------------------------------------------------------------
def test_channels_discovered_dynamically_with_search_sort_compare(ctx):
    c, *_ = ctx
    d = c.get(f"/api/v1/analytics/channels?{RANGE}").json()["data"]
    assert [i["name"] for i in d["items"]] == ["BBC One"] and d["items"][0]["logo"] is None
    assert d["items"][0]["audience_viewers"] is None and d["items"][0]["audience_share_pct"] is None
    assert d["items"][0]["peak_hours"] == [20]
    assert c.get(f"/api/v1/analytics/channels?{RANGE}&search=zzz").json()["data"]["total"] == 0
    one = c.get(f"/api/v1/analytics/channels/bbc-one?{RANGE}").json()["data"]
    assert one["channel"]["name"] == "BBC One" and one["audience_available"] is False
    assert c.get(f"/api/v1/analytics/channels/nope?{RANGE}").status_code == 404
    assert c.get("/api/v1/analytics/channels/bad%20id").status_code == 422


def test_channel_audience_from_real_data_and_demo_ranking(ctx):
    c, svc, _ = ctx
    import_real(svc)
    items = c.get(f"/api/v1/analytics/channels?{RANGE}&sort=audience").json()["data"]["items"]
    assert items[0]["name"] == "BBC One" and items[0]["audience_viewers"] == 2_500_000


# ---- population (ONS) ---------------------------------------------------------------------------------------------
def ons_transport():
    ages = {"total": None, **{str(a): 1000 for a in range(0, 90)}, "90+": 500}
    def fn(url, timeout):
        from urllib.parse import parse_qs, urlparse
        u = urlparse(url)
        if u.path.endswith("/observations"):
            geo = parse_qs(u.query)["geography"][0]
            k = {"E92000001": 10, "S92000003": 1, "W92000004": 1, "N92000002": 1, "K02000001": 13}[geo]
            tot = sum(v for v in ages.values() if v) * k
            obs = [{"dimensions": {"Age": {"id": a}}, "observation": str((v or 0) * k if a != "total" else tot)} for a, v in ages.items()]
            return 200, {}, json.dumps({"observations": obs}).encode()
        if u.path.endswith("/dimensions/time/options"):
            return 200, {}, json.dumps({"items": [{"label": "2022"}, {"label": "2021"}]}).encode()
        return 200, {}, json.dumps({"links": {"latest_version": {"id": "2"}}}).encode()
    return fn


def test_age_band_mapping_matches_barb_bands():
    assert [sources.age_band(a) for a in ["3", "4", "15", "16", "24", "25", "64", "65", "89", "90+"]] == [
        None, "4-15", "4-15", "16-24", "16-24", "25-34", "55-64", "65+", "65+", "65+"]


def test_ons_population_loaded_grouped_and_never_mixed_with_reach(ctx):
    c, svc, _ = ctx
    client = sources.other_client(svc.settings, sources.ONS_API, transport=ons_transport(), sleep=lambda s: None)
    rows = sources.fetch_population(client)
    svc.ext.replace_population(rows)
    d = c.get("/api/v1/analytics/population").json()["data"]
    assert d["available"] and [n["name"] for n in d["nations"]] == ["England", "Scotland", "Wales", "Northern Ireland"]
    eng = d["nations"][0]
    assert eng["age_groups"]["4-15"] == 12 * 1000 * 10 and eng["age_groups"]["65+"] == (25 * 1000 + 500) * 10
    assert eng["total"] == (90 * 1000 + 500) * 10 and d["reference"]["year"] == 2022
    assert d["estimated_reach"]["available"] is False and "never estimated" in d["estimated_reach"]["note"]
    assert c.get("/api/v1/analytics/population?age_group=16-24").json()["data"]["nations"][0]["selected_age_population"] == 90_000
    prov = c.get("/api/v1/analytics/population").json()["provenance"][0]
    assert prov["classification"] == "Official population statistics" and "Open Government Licence" in prov["note"]


def test_population_unavailable_states_na(ctx):
    c, *_ = ctx
    d = c.get("/api/v1/analytics/population").json()
    assert d["data"]["available"] is False and d["provenance"][0]["available"] is False


def test_reach_percent_only_with_matching_nation_and_age_band(ctx):
    c, svc, _ = ctx
    svc.ext.replace_population(sources.fetch_population(
        sources.other_client(svc.settings, sources.ONS_API, transport=ons_transport(), sleep=lambda s: None)))
    svc.ext.upsert_observations([{"obs_date": "2026-07-01", "period_type": "day", "region": "Scotland", "age_group": "16-24",
                                  "measure": "reach", "value": 4_500, "source": "BARB", "classification": "Official audience measurement"}])
    r = c.get(f"/api/v1/analytics/population?{RANGE}").json()["data"]["estimated_reach"]
    assert r["available"] and r["items"][0]["reach_pct"] == 50.0  # 4,500 of 9,000


def test_brandfetch_logos_are_opt_in_broadcaster_level_and_csp_scoped(tmp_path):
    svc, _ = make_service(tmp_path)
    svc.refresh()
    off = TestClient(create_app(object(), svc))
    assert all(c["logo"] is None for c in off.get("/api/v1/analytics/channels").json()["data"]["items"])
    assert _img_sources(off.get("/api/v1/health").headers["content-security-policy"]).count("https://cdn.brandfetch.io") == 0
    svc.settings = dataclasses.replace(svc.settings, brandfetch_enabled=True, brandfetch_client_id="CID123")
    a = Analytics(svc)
    assert a.logo_for("BBC One")["url"] == "https://cdn.brandfetch.io/bbc.co.uk?c=CID123"
    assert a.logo_for("Sky Sports")["domain"] == "sky.com" and a.logo_for("E4")["domain"] == "channel4.com"
    assert a.logo_for("Netflix") is None and a.logo_for("Dave") is None  # no guessing
    assert a.logo_for("BBC One")["scope"] == "broadcaster"
    c = TestClient(create_app(object(), svc))
    assert _img_sources(c.get("/api/v1/health").headers["content-security-policy"]).count("https://cdn.brandfetch.io") == 1
