"""Change maths, viewing-time conversion and the Barb weekly summary import. CSV rows are TEST FIXTURES, not Barb figures."""
import math
from datetime import date

import pytest
from fastapi.testclient import TestClient

from services.ingestion.main import create_app
from services.tv import barb_weekly, change
from tests.test_tv_youtube_providers import OP
from tests.tv_support import make_service

# Header layout mirrors the published table: a weekly group then a four-week group (repeated 'Average Daily Minutes').
CSV = """Channel,Weekly Reach,Weekly Share,Average Daily Minutes,Four Week Reach,Four Week Share,Average Daily Minutes
BBC One,1000,10.0,20,2000,11.0,22
BBC Two,500,4.0,8,900,4.5,9
ITV,800,8.0,15,1500,8.5,16
Channel 4,,3.0,,,3.2,
Channel 5,300,*,5,600,2.0,6
"""
MON = date(2026, 12, 7)


# --- change maths -------------------------------------------------------------------------------------------------------
def test_pct_change_formula_and_safety():
    assert change.pct_change(110, 100) == pytest.approx(10.0)
    assert change.pct_change(90, 100) == pytest.approx(-10.0)
    assert change.pct_change(5, 0) is None
    assert change.pct_change(None, 10) is None and change.pct_change(10, None) is None
    assert change.pct_change(math.nan, 10) is None and change.pct_change(True, 10) is None


def test_compare_directions_and_reasons():
    assert change.compare(110, 100)["direction"] == "up"
    assert change.compare(90, 100)["direction"] == "down"
    assert change.compare(100, 100)["direction"] == "flat"
    assert change.compare(100.01, 100)["direction"] == "flat"           # below the rounding threshold
    z = change.compare(5, 0)
    assert z["absolute_change"] == 5 and z["percent_change"] is None and "zero" in z["reason"]
    m = change.compare(5, None)
    assert m["direction"] == "unavailable" and m["absolute_change"] is None            # missing is not zero
    assert change.compare(5, 4, comparable=False, incomparable_reason="x")["reason"] == "x"


def test_previous_period_and_comparability():
    assert change.previous_period(date(2026, 12, 7), date(2026, 12, 13), "week") == (date(2026, 11, 30), date(2026, 12, 6))
    assert change.previous_period(date(2026, 1, 1), date(2026, 1, 31), "month") == (date(2025, 12, 1), date(2025, 12, 31))
    a = {"period_type": "week", "period_start": "2026-12-07", "period_end": "2026-12-13", "basis": "b", "universe": "u"}
    assert change.comparability(a, {**a, "period_start": "2026-11-30", "period_end": "2026-12-06"})[0]
    assert not change.comparability(a, {**a, "period_type": "four_week"})[0]
    assert not change.comparability(a, {**a, "period_end": "2026-12-20"})[0]
    assert not change.comparability(a, {**a, "basis": "other"})[0]
    assert not change.comparability(a, {**a, "universe": "other"})[0]


def test_viewing_time_conversions():
    assert change.minutes_to_hours(90) == 1.5 and change.minutes_to_hours(None) is None and change.minutes_to_hours(-1) is None
    assert change.weekly_minutes(30) == 210
    assert change.aggregate_viewing_hours(60, 1000, 7) == 7000
    assert change.aggregate_viewing_hours(60, None, 7) is None            # no universe -> no aggregate
    assert change.aggregate_viewing_hours(60, 1000, 7, per_person=False) is None


# --- import + reads -----------------------------------------------------------------------------------------------------
def load(ext, start=MON, text=CSV, ptype="week", **kw):
    args = dict(period_type=ptype, period_start=start, basis="C7 TV Set (As Broadcast)", universe="UK TV Households",
                reach_unit="thousands", minutes_basis="per_person", universe_size=27_000_000)
    return barb_weekly.import_summary(ext, text, **{**args, **kw})


def test_parse_keeps_blanks_as_none_and_splits_groups(tmp_path):
    g = barb_weekly.parse_csv(CSV, reach_unit="thousands", universe_size=None)
    c4 = next(r for r in g["week"] if r["channel"] == "Channel 4")
    assert c4["reach_thousands"] is None and c4["avg_daily_minutes"] is None and c4["share_pct"] == 3.0
    c5 = next(r for r in g["week"] if r["channel"] == "Channel 5")
    assert c5["share_pct"] is None                                          # '*' = suppressed, not zero
    bbc4 = next(r for r in g["four_week"] if r["channel"] == "BBC One")
    assert (bbc4["reach_thousands"], bbc4["share_pct"], bbc4["avg_daily_minutes"]) == (2000, 11.0, 22)


def test_import_validations(tmp_path):
    svc, _ = make_service(tmp_path)
    with pytest.raises(barb_weekly.BarbImportError, match="Monday"):
        load(svc.ext, start=date(2026, 12, 8))
    with pytest.raises(barb_weekly.BarbImportError):
        load(svc.ext, text="Channel\nBBC One\n")
    with pytest.raises(barb_weekly.BarbImportError):
        load(svc.ext, text="Name,Reach\nx,1\n")
    with pytest.raises(barb_weekly.BarbImportError):
        load(svc.ext, universe="")


def test_empty_state_has_no_numbers(tmp_path):
    svc, _ = make_service(tmp_path)
    a = barb_weekly.audience(svc.ext)
    assert a["available"] is False and a["channels"] == [] and "scrap" in a["reason"]
    assert barb_weekly.viewing_hours(svc.ext)["available"] is False
    assert barb_weekly.history(svc.ext)["points"] == []


def test_audience_change_week_on_week_and_broadcaster_share(tmp_path):
    svc, _ = make_service(tmp_path)
    load(svc.ext, start=date(2026, 11, 30), text=CSV.replace("1000,10.0,20", "800,8.0,16"))
    load(svc.ext)
    a = barb_weekly.audience(svc.ext)
    assert a["period"]["start"] == "2026-12-07" and a["previous_period"]["start"] == "2026-11-30"
    one = next(c for c in a["channels"] if c["channel"] == "BBC One")
    assert one["change"]["reach_thousands"]["absolute_change"] == 200
    assert one["change"]["reach_thousands"]["percent_change"] == pytest.approx(25.0)
    bbc = next(b for b in a["broadcasters"] if b["id"] == "bbc")
    assert bbc["share_pct"] == 14.0 and bbc["share_method"] == "sum_of_channels" and bbc["reach_thousands"] is None  # reach never summed
    c5 = next(b for b in a["broadcasters"] if b["id"] == "channel-5")
    assert c5["share_pct"] is None                                          # a suppressed channel share leaves the sum unknown


def test_missing_previous_period_is_reported_not_zeroed(tmp_path):
    svc, _ = make_service(tmp_path)
    load(svc.ext)
    a = barb_weekly.audience(svc.ext)
    assert a["previous_period"] is None and "not been imported" in a["missing_previous"]
    ch = a["channels"][0]["change"]["share_pct"]
    assert ch["direction"] == "unavailable" and ch["absolute_change"] is None


def test_incompatible_basis_not_compared(tmp_path):
    svc, _ = make_service(tmp_path)
    load(svc.ext, start=date(2026, 11, 30), universe="UK TV & Broadband Households")
    load(svc.ext)
    a = barb_weekly.audience(svc.ext)
    assert a["previous_period"] is not None and a["comparison_note"]
    assert all(c["change"]["share_pct"]["direction"] == "unavailable" for c in a["channels"])


def test_history_marks_gaps(tmp_path):
    svc, _ = make_service(tmp_path)
    load(svc.ext, start=date(2026, 11, 16))
    load(svc.ext, start=date(2026, 12, 7))
    h = barb_weekly.history(svc.ext)
    assert h["labels"] == ["2026-11-16", "2026-12-07"] and h["gaps"] == ["2026-11-23", "2026-11-30"]


def test_viewing_hours_conversion_and_aggregate_rules(tmp_path):
    svc, _ = make_service(tmp_path)
    load(svc.ext)
    v = barb_weekly.viewing_hours(svc.ext)
    one = next(c for c in v["channels"] if c["channel"] == "BBC One")
    assert one["avg_daily_hours"] == pytest.approx(20 / 60) and one["avg_weekly_hours"] == pytest.approx(140 / 60)
    assert one["aggregate_hours"] == pytest.approx(20 * 27_000_000 * 7 / 60)
    c4 = next(c for c in v["channels"] if c["channel"] == "Channel 4")
    assert c4["avg_daily_hours"] is None and c4["aggregate_hours"] is None
    load(svc.ext, start=date(2026, 12, 14), universe_size=None)
    assert all(c["aggregate_hours"] is None for c in barb_weekly.viewing_hours(svc.ext)["channels"])
    load(svc.ext, start=date(2026, 12, 21), minutes_basis="per_viewer")
    assert all(c["aggregate_hours"] is None for c in barb_weekly.viewing_hours(svc.ext)["channels"])


def test_reach_percentage_derived_only_from_supplied_universe(tmp_path):
    svc, _ = make_service(tmp_path)
    load(svc.ext, universe_size=10_000_000)
    one = next(c for c in barb_weekly.audience(svc.ext)["channels"] if c["channel"] == "BBC One")
    assert one["reach_pct"] == 10.0                                          # 1,000k of 10m
    load(svc.ext, start=date(2026, 12, 14), universe_size=None)
    a = barb_weekly.audience(svc.ext, start="2026-12-14")
    assert next(c for c in a["channels"] if c["channel"] == "BBC One")["reach_pct"] is None


# --- HTTP ---------------------------------------------------------------------------------------------------------------
def client(tmp_path):
    svc, _ = make_service(tmp_path, admin_api_key="admin-key", operator_api_key="op-key", dashboard_public=True)
    return TestClient(create_app(object(), svc)), svc


PARAMS = {"period_type": "week", "period_start": "2026-12-07", "basis": "C7 TV Set (As Broadcast)", "universe": "UK TV Households",
          "reach_unit": "thousands", "minutes_basis": "per_person", "universe_size": 27_000_000}


def test_api_import_requires_admin_and_serves_data(tmp_path):
    c, _ = client(tmp_path)
    assert c.post("/api/audience/import", params=PARAMS, content=CSV).status_code in (401, 403)
    assert c.post("/api/audience/import", params=PARAMS, content=CSV, headers=OP).status_code == 403
    ok = c.post("/api/audience/import", params=PARAMS, content=CSV, headers={"X-API-Key": "admin-key"})
    assert ok.status_code == 200 and ok.json()["imported"] == 5
    a = c.get("/api/audience").json()
    assert a["available"] and a["source"] == "Barb" and a["update_method"] == "authorised_import"
    assert c.get("/api/audience/history").json()["available"]
    assert c.get("/api/viewing-hours").json()["available"]
    bad = c.post("/api/audience/import", params={**PARAMS, "period_start": "2026-12-08"}, content=CSV, headers={"X-API-Key": "admin-key"})
    assert bad.status_code == 422


def test_population_keeps_universes_separate(tmp_path):
    c, svc = client(tmp_path)
    body = c.get("/api/population").json()
    assert body["comparison"]["comparable"] is False and body["measured_audience"] is None
    c.post("/api/audience/import", params=PARAMS, content=CSV, headers={"X-API-Key": "admin-key"})
    body = c.get("/api/population").json()
    assert body["audience_universe"]["size"] == 27_000_000 and body["measured_audience"]["reach_pct"] is None
    pop = body["population"]
    assert "total" not in (body["audience_universe"] or {}) and (pop.get("total") is None or pop["total"] != 27_000_000)


def test_sources_status_and_youtube_routes(tmp_path):
    c, _ = client(tmp_path)
    s = c.get("/api/sources/status").json()
    assert {x["id"] for x in s["sources"]} >= {"tvmaze", "ons", "youtube-live", "barb"} and s["barb"]["imported"] is False
    y = c.get("/api/youtube/live").json()
    assert {ch["status"] for ch in y["channels"]} <= {"disabled", "api_key_missing"}
    assert c.get("/healthz").json() == {"status": "ok"}


def test_parse_real_export_layout():
    """Title rows above the header, a units row, an unlabelled % column, MM:SS minutes written as ="38:56" (fixture values)."""
    text = ('"","Total Four Screen Viewing (As Viewed)","", , ,\n"", , ,"Universe: UK TV & Broadband Households",\n'
            '"Channel","Four Week Reach","","Four Week Share","Average Daily Minutes",\n"   ","000s","%","%","MM:SS",\n'
            '"Reporting Universe","60,000","","",=""\n"Chan A","30,000","50.00","10.50",="01:30"\n"Chan B","0","0.00","-",="-"\n')
    out = barb_weekly.parse_csv(text, reach_unit="thousands", universe_size=60_000_000)
    assert out["week"] == []
    a, b = out["four_week"]
    assert a == {"channel": "Chan A", "reach_thousands": 30000, "reach_pct": 50.0, "share_pct": 10.5, "avg_daily_minutes": 1.5}
    assert b["share_pct"] is None and b["avg_daily_minutes"] is None and b["reach_thousands"] == 0


def test_provider_book_and_sources_status_agree_on_barb(tmp_path):
    svc, _ = make_service(tmp_path)
    c = TestClient(create_app(object(), svc))
    assert next(p for p in svc.provider_status()["providers"] if p["id"] == "barb")["state"] == "provider_disabled"
    load(svc.ext)
    book = next(p for p in svc.provider_status()["providers"] if p["id"] == "barb")
    health = next(s for s in c.get("/api/sources/status").json()["sources"] if s["id"] == "barb")
    assert book["state"] == health["state"] == "connected"
    assert book["last_success_at"] == health["last_success_at"] and book["published_at"]
