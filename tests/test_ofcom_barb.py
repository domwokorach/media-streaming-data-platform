"""Barb from S3: verification, reporting dates, duplicate prevention, comparable periods, durability and the ingestion-status API.
Every CSV here is a TEST FIXTURE (invented numbers in Barb's layout), not Barb data."""
import json
from datetime import date

import pytest
from fastapi.testclient import TestClient

from services.ingestion.main import create_app
from services.ofcom.barb_s3 import BarbS3, Rejected, inspect
from services.ofcom.config import OfcomSettings
from services.ofcom.s3 import S3Source
from services.tv import barb_weekly
from tests.ofcom_support import BARB_KEY, BUCKET, FILES, FakeS3, barb_csv, make_ofcom
from tests.tv_support import make_service

START = date(2026, 11, 2)            # a Monday: the fixtures' invented reporting period
PREFIX = "barb/processed/"


def make_barb(tmp_path, objects=None, prefix="", name="a"):
    tv, _ = make_service(tmp_path / name)
    settings = OfcomSettings(bucket=BUCKET, cache_dir=str(tmp_path / name / "c"), barb_prefix=prefix)
    fake = FakeS3({BARB_KEY: barb_csv(), **(objects or {})})
    return BarbS3(settings, S3Source(settings, fake), lambda: tv.ext), fake, tv


def text(**kw) -> str:
    return barb_csv(**kw).decode()


# -- verification ----------------------------------------------------------------------------------------------------------
def test_inspect_reads_definitions_from_the_file_and_proves_them_against_its_numbers():
    d = inspect(text())
    assert (d["measurement"], d["universe"], d["universe_size"], d["period_type"]) == (
        "Total Four Screen Viewing (As Viewed)", "UK TV & Broadband Households", 1_000_000, "four_week")
    assert (d["reach_unit"], d["minutes_basis"]) == ("thousands", "per_person") and all(c["ok"] for c in d["checks"])
    assert "not stated in the file" in d["reporting_dates"]
    assert "far above the number of UK households" in inspect(text(universe_k=63_231))["notes"][0]       # label says households, size says people


@pytest.mark.parametrize("kwargs,code", [
    ({"units": ("000s", "%", "%", "minutes")}, "units_unconfirmed"),
    ({"units": ("people", "%", "%", "MM:SS")}, "units_unconfirmed"),
    ({"skew_share": True}, "definitions_not_verified"),                      # share no longer = minutes / total: definition contradicts the numbers
])
def test_inspect_rejects_files_whose_units_or_definitions_cannot_be_confirmed(kwargs, code):
    with pytest.raises(Rejected) as exc:
        inspect(text(**kwargs))
    assert exc.value.code == code


def test_inspect_rejects_missing_pieces():
    with pytest.raises(Rejected) as e1:
        inspect(text().replace('"Reporting Universe"', '"Something else"'))
    assert e1.value.code == "definitions_missing"
    with pytest.raises(Rejected) as e2:
        inspect(text().replace('"Total TV"', '"Grand total"'))
    assert e2.value.code == "no_total_tv"
    with pytest.raises(Rejected) as e3:
        inspect("a,b\n1,2\n")
    assert e3.value.code == "no_header"
    with pytest.raises(Rejected) as e4:
        inspect(text().replace('"Four Week Reach"', '"Reach"').replace('"Four Week Share"', '"Share"'))
    assert e4.value.code == "ambiguous_period_type"


# -- reporting dates are never invented ----------------------------------------------------------------------------------------
def test_without_reporting_dates_nothing_is_imported(tmp_path):
    b, fake, tv = make_barb(tmp_path)
    r = b.import_now()
    assert r["status"] == "needs_period" and "states no reporting dates" in r["message"]
    assert barb_weekly.audience(tv.ext, "four_week")["available"] is False and b._ledger() == []
    assert b.status()["state"] == "needs_period"
    assert fake.count("put") == 0


def test_a_fresh_instance_reports_needs_period_before_any_import_was_attempted(tmp_path):
    """A new Lambda instance has no in-memory last_run; the status must still say why nothing is imported, from the bucket alone."""
    b, fake, tv = make_barb(tmp_path)
    assert b.last_run is None
    st = b.status()
    assert st["state"] == "needs_period" and st["imports"] == [] and "Weekly-Viewing-Summary-Report.period.json" in st["awaiting"]
    assert "never inferred" in st["awaiting"] and fake.count("put") == 0


def test_status_is_not_awaiting_dates_once_a_sidecar_exists_or_the_file_is_imported(tmp_path):
    sidecar = {"barb/raw/Weekly-Viewing-Summary-Report.period.json": json.dumps({"period_start": "2026-11-02"}).encode()}
    b, *_ = make_barb(tmp_path, sidecar)
    assert b.status()["state"] == "not_imported" and "awaiting" not in b.status()
    assert b.import_now()["status"] == "imported" and b.status()["state"] == "imported"


def test_total_reach_is_the_files_total_tv_row_never_an_all_network_row(tmp_path):
    """Regression: a per-network row such as 'All A+E Networks UK (TV sets)' must not be taken as the all-TV total (it was, on the real export)."""
    csv_text = barb_csv().decode().replace('"Total TV"', '"All A+E Networks UK (TV sets)","100","10.00","1.00",="2:00"\r\n"Total TV"', 1)
    b, fake, tv = make_barb(tmp_path, {BARB_KEY: csv_text.encode()})
    assert b.import_now(START)["status"] == "imported"
    total = barb_weekly.audience(tv.ext, "four_week")["total_reach"]
    assert total["channel"] == "Total TV" and total["pct"] == 90.0 and total["thousands"] == 900.0


def test_period_start_must_be_a_monday_and_the_upload_time_is_not_a_period(tmp_path):
    b, *_ = make_barb(tmp_path)
    r = b.import_now(date(2026, 11, 3))
    assert r["status"] == "rejected" and "Monday" in r["message"]


def test_sidecar_object_can_supply_the_period(tmp_path):
    b, fake, tv = make_barb(tmp_path, {"barb/raw/Weekly-Viewing-Summary-Report.period.json": json.dumps({"period_start": "2026-11-02"}).encode()})
    r = b.import_now()
    assert r["status"] == "imported" and r["period_start"] == "2026-11-02" and r["period_end"] == "2026-11-29"
    bad, *_ = make_barb(tmp_path, {"barb/raw/Weekly-Viewing-Summary-Report.period.json": b"{}"}, name="b")
    assert bad.import_now()["code"] == "bad_sidecar"


# -- import, duplicates, revisions -----------------------------------------------------------------------------------------------
def test_import_reuses_the_existing_importer_and_stores_what_the_file_defines(tmp_path):
    b, fake, tv = make_barb(tmp_path)
    r = b.import_now(START)
    assert r["status"] == "imported" and r["channels"] == 8 and r["definition"]["minutes_basis"] == "per_person"
    a = barb_weekly.audience(tv.ext, "four_week")
    assert a["available"] and a["period"]["start"] == "2026-11-02" and a["period"]["days"] == 28
    assert a["period"]["basis"] == "Total Four Screen Viewing (As Viewed)" and a["period"]["universe_size"] == 1_000_000
    assert a["update_method"] == "authorised_import"                          # historical import, never live
    assert next(c for c in a["channels"] if c["channel"] == "BBC1")["reach_pct"] == 50.0


def test_the_same_object_is_not_downloaded_or_imported_twice(tmp_path):
    b, fake, tv = make_barb(tmp_path)
    b.import_now(START)
    gets = fake.count("get", BARB_KEY)
    r = b.import_now(START)
    assert r["status"] == "unchanged" and fake.count("get", BARB_KEY) == gets
    assert len(b._ledger()) == 1


def test_identical_content_re_uploaded_is_a_duplicate_not_a_second_import(tmp_path):
    b, fake, tv = make_barb(tmp_path)
    b.import_now(START)
    fake.set(BARB_KEY, barb_csv())                   # new ETag, same bytes
    assert b.import_now(START)["status"] == "duplicate"
    assert len(b._ledger()) == 1 and len(barb_weekly.periods(tv.ext)) == 1


def test_a_different_file_for_an_imported_period_is_a_conflict_until_replace_is_explicit(tmp_path):
    b, fake, tv = make_barb(tmp_path)
    b.import_now(START)
    fake.set(BARB_KEY, barb_csv(scale=1.1))
    r = b.import_now(START)
    assert r["status"] == "conflict" and "replace" in r["message"]
    assert next(c for c in barb_weekly.audience(tv.ext, "four_week")["channels"] if c["channel"] == "BBC1")["reach_thousands"] == 500   # untouched
    r = b.import_now(START, replace=True)
    assert r["status"] == "imported" and r["revision"] is True
    led = b._ledger()
    assert len(led) == 1 and led[0]["supersedes"]
    assert next(c for c in barb_weekly.audience(tv.ext, "four_week")["channels"] if c["channel"] == "BBC1")["reach_thousands"] == 550


def test_unverifiable_file_is_rejected_and_nothing_is_stored(tmp_path):
    b, fake, tv = make_barb(tmp_path, {BARB_KEY: barb_csv(skew_share=True)})
    r = b.import_now(START)
    assert r["status"] == "rejected" and r["code"] == "definitions_not_verified"
    assert barb_weekly.periods(tv.ext) == [] and b._ledger() == []


def test_s3_failure_is_reported_not_raised(tmp_path):
    from tests.ofcom_support import ClientError
    b, fake, _ = make_barb(tmp_path)
    fake.fail = ClientError("AccessDenied")
    r = b.import_now(START)
    assert r["status"] == "source_unavailable" and r["code"] == "access_denied"
    assert b.status()["state"] == "source_unavailable" and b.status()["error"] == "access_denied"


# -- changes only between comparable periods ----------------------------------------------------------------------------------------
def _import(b, fake, start, **kw):
    fake.set(BARB_KEY, barb_csv(**kw))
    return b.import_now(start)


def test_change_is_computed_only_against_the_immediately_preceding_comparable_period(tmp_path):
    b, fake, tv = make_barb(tmp_path)
    prev, cur = date(2026, 10, 5), date(2026, 11, 2)
    assert _import(b, fake, prev, scale=1.0)["status"] == "imported"
    assert _import(b, fake, cur, scale=1.1)["status"] == "imported"
    a = barb_weekly.audience(tv.ext, "four_week")
    bbc1 = next(c for c in a["channels"] if c["channel"] == "BBC1")["change"]["reach_thousands"]
    assert a["previous_period"]["start"] == "2026-10-05"
    assert (bbc1["previous"], bbc1["current"], bbc1["direction"]) == (500, 550, "up") and bbc1["percent_change"] == pytest.approx(10.0)


def test_no_change_is_shown_when_the_previous_period_was_not_imported_or_is_not_adjacent(tmp_path):
    b, fake, tv = make_barb(tmp_path)
    _import(b, fake, date(2026, 9, 7))                          # 8 weeks earlier: not the immediately preceding four-week period
    _import(b, fake, date(2026, 11, 2), scale=1.1)
    a = barb_weekly.audience(tv.ext, "four_week")
    ch = next(c for c in a["channels"] if c["channel"] == "BBC1")["change"]["reach_thousands"]
    assert a["previous_period"] is None and "has not been imported" in a["missing_previous"]
    assert ch["direction"] == "unavailable" and ch["percent_change"] is None
    assert a["available_periods"] and len(a["available_periods"]) == 2


def test_different_measurement_bases_are_incomparable(tmp_path):
    b, fake, tv = make_barb(tmp_path)
    _import(b, fake, date(2026, 10, 5), title="C7 TV Set (As Broadcast)")
    _import(b, fake, date(2026, 11, 2), scale=1.1)
    ch = next(c for c in barb_weekly.audience(tv.ext, "four_week")["channels"] if c["channel"] == "BBC1")["change"]["reach_thousands"]
    assert ch["direction"] == "unavailable"          # the earlier period has another basis: it is not even offered as the previous period


# -- durability (Lambda disk is ephemeral) -------------------------------------------------------------------------------------------
def test_imported_periods_survive_a_cold_start_via_s3(tmp_path):
    b, fake, tv = make_barb(tmp_path, prefix=PREFIX)
    b.import_now(START)
    assert f"{PREFIX}periods/four_week_2026-11-02.json" in fake.objects
    tv2, _ = make_service(tmp_path / "cold")                          # a new instance: empty local database
    cold = BarbS3(b.settings, S3Source(b.settings, fake), lambda: tv2.ext)
    assert barb_weekly.periods(tv2.ext) == []
    cold.ensure_hydrated()
    a = barb_weekly.audience(tv2.ext, "four_week")
    assert a["available"] and a["period"]["start"] == "2026-11-02" and len(a["channels"]) == 8
    gets = fake.count("get")
    cold.ensure_hydrated()
    assert fake.count("get") == gets                                       # hydrate once
    assert cold.status()["state"] == "imported" and fake.count("get", BARB_KEY) == 1       # the cold instance does not re-download the CSV
    assert cold.import_now(START)["status"] == "unchanged"                 # and cannot create a duplicate


def test_hydration_failure_does_not_break_reads_and_retries_later(tmp_path):
    from tests.ofcom_support import ClientError
    b, fake, tv = make_barb(tmp_path, prefix=PREFIX)
    now = [1000.0]
    b.clock = lambda: now[0]
    fake.fail = ClientError("AccessDenied")
    b.ensure_hydrated()
    assert b._hydrated is False
    fake.fail = None
    b.ensure_hydrated()                      # inside the 60 s back-off: not retried
    assert b._hydrated is False
    now[0] += 61
    b.ensure_hydrated()
    assert b._hydrated is True


def test_without_a_prefix_nothing_is_written_to_s3_and_status_says_local_only(tmp_path):
    b, fake, _ = make_barb(tmp_path)
    b.import_now(START)
    assert fake.count("put") == 0 and b.status()["persistence"] == "local-disk-only"


# -- API ---------------------------------------------------------------------------------------------------------------------------
@pytest.fixture
def client(tmp_path):
    tv, _ = make_service(tmp_path)
    ofcom, fake = make_ofcom(tmp_path, files={**FILES, BARB_KEY: barb_csv()})
    app = create_app(object(), tv)
    app.state.ofcom = ofcom
    app.state.barb_s3 = BarbS3(ofcom.settings, ofcom.source, lambda: tv.ext)
    return TestClient(app), fake, tv


OP = {"X-API-Key": "op-key"}


def test_status_lists_barb_and_the_five_ofcom_datasets_without_secrets(client):
    c, *_ = client
    body = c.get("/api/v1/ingestion/s3/status").json()
    assert [s["id"] for s in body["sources"]] == ["barb", "tv-industry", "commercial-radio", "psb-hours-spend", "psb-spend-by-source", "telecoms"]
    assert body["sources"][0]["state"] == "needs_period" and body["private_bucket"] is True and "never real-time" in body["notice"]
    text_ = json.dumps(body)
    for secret in (BUCKET, "media-platform", "AKIA", "secret_access"):
        assert secret not in text_


def test_import_requires_an_operator_and_dates_and_then_feeds_the_audience_endpoints(client):
    c, fake, tv = client
    assert c.post("/api/v1/ingestion/s3/barb/import?period_start=2026-11-02").status_code == 401 and c.get("/api/v1/ingestion/s3/barb/inspect").status_code == 401
    assert c.get("/api/v1/ingestion/s3/barb/inspect", headers=OP).json()["minutes_basis"] == "per_person"
    assert c.post("/api/v1/ingestion/s3/barb/import", headers=OP).json()["status"] == "needs_period"
    r = c.post("/api/v1/ingestion/s3/barb/import?period_start=2026-11-02", headers=OP).json()
    assert r["status"] == "imported"
    # no period_type given: the four-week data is found (the old default of "week" would have shown nothing)
    a = c.get("/api/audience").json()
    assert a["available"] and a["period"]["type"] == "four_week" and a["update_method"] == "authorised_import"
    assert c.get("/api/audience/history").json()["period_type"] == "four_week"
    assert c.get("/api/viewing-hours").json()["available"] is True
    assert c.get("/api/audience?period_type=week").json()["available"] is False         # an explicit request is honoured
    assert c.get("/api/v1/ingestion/s3/status").json()["sources"][0]["state"] == "imported"
    fake.set(BARB_KEY, barb_csv(scale=1.2))
    assert c.post("/api/v1/ingestion/s3/barb/import?period_start=2026-11-02", headers=OP).status_code == 409


def test_viewing_hours_use_per_person_minutes_and_the_files_own_universe(client):
    c, *_ = client
    c.post("/api/v1/ingestion/s3/barb/import?period_start=2026-11-02", headers=OP)
    vh = c.get("/api/viewing-hours").json()
    assert vh["minutes_basis"] == "per_person" and vh["period"]["universe_size"] == 1_000_000
    bbc1 = next(i for i in vh["channels"] if i["channel"] == "BBC1")
    assert bbc1["avg_daily_hours"] == pytest.approx(40 / 60) and bbc1["aggregate_hours"] == pytest.approx(40 * 1_000_000 * 28 / 60)


def test_cron_syncs_barb_but_cannot_import_without_dates(client):
    c, *_ = client
    r = c.get("/api/v1/ingestion/cron", headers={"Authorization": "Bearer cron-key"}).json()
    assert r["barb"] == "needs_period"
