"""Caching, change detection, S3 error handling and credential hygiene."""
import json

import pytest

from services.ofcom import config as ofcom_config
from services.ofcom.config import OfcomSettings
from services.ofcom.s3 import OfcomSourceError, S3Source, make_client
from services.ofcom.service import OfcomService, OfcomUnavailable
from tests.ofcom_support import BUCKET, FILES, ClientError, FakeS3, make_ofcom

TV_KEY = "tv-industry-revenue-output-spend.csv"


def test_first_read_ingests_then_serves_from_cache_without_touching_s3(tmp_path):
    svc, fake = make_ofcom(tmp_path)
    svc.record("tv-industry")
    assert fake.count("get", TV_KEY) == 1
    calls = len(fake.calls)
    for _ in range(5):
        svc.record("tv-industry")
    assert len(fake.calls) == calls                      # inside check_interval: not even a HEAD


def test_after_the_interval_one_head_and_no_download_when_the_file_is_unchanged(tmp_path):
    now = [1_000.0]
    svc, fake = make_ofcom(tmp_path, check_interval=60)
    svc.clock = lambda: now[0]
    first = svc.record("tv-industry")
    now[0] += 120
    again = svc.record("tv-industry")
    assert fake.count("get", TV_KEY) == 1 and fake.count("head", TV_KEY) == 2
    assert again["ingested_at"] == first["ingested_at"] and again["checked_at"] != first["checked_at"]


def test_changed_object_is_reingested_and_the_large_file_is_only_read_then(tmp_path):
    now = [1_000.0]
    svc, fake = make_ofcom(tmp_path, check_interval=60)
    svc.clock = lambda: now[0]
    svc.record("commercial-radio")
    key = "commercial-radio-revenue-spend-stats-calendar.csv"
    fake.set(key, FILES[key].replace(b"620", b"700"))
    now[0] += 120
    rec = svc.record("commercial-radio")
    assert fake.count("get", key) == 2
    assert next(s for s in rec["analytics"]["summary"] if s["segment"] == "Total commercial")["value"] == 700


def test_cache_survives_a_restart_via_disk(tmp_path):
    svc, fake = make_ofcom(tmp_path)
    svc.record("tv-industry")
    svc2 = OfcomService(svc.settings, S3Source(svc.settings, fake))     # new process: empty memory, same disk
    rec = svc2.record("tv-industry")
    assert rec["id"] == "tv-industry" and fake.count("get", TV_KEY) == 1


def test_corrupt_or_old_schema_cache_files_are_ignored_and_rebuilt(tmp_path):
    svc, fake = make_ofcom(tmp_path)
    svc.record("tv-industry")
    path = tmp_path / "ofcom-cache" / "tv-industry.json"
    path.write_text("{not json")
    svc2 = OfcomService(svc.settings, S3Source(svc.settings, fake))
    assert svc2.record("tv-industry")["status"] == "valid_with_warnings" or svc2.record("tv-industry")["status"] == "valid"
    assert fake.count("get", TV_KEY) == 2
    path.write_text(json.dumps({"id": "tv-industry", "schema_version": 0}))
    svc3 = OfcomService(svc.settings, S3Source(svc.settings, fake))
    svc3.record("tv-industry")
    assert fake.count("get", TV_KEY) == 3


def test_s3_outage_serves_last_good_data_flagged_stale(tmp_path):
    now = [1_000.0]
    svc, fake = make_ofcom(tmp_path, check_interval=60)
    svc.clock = lambda: now[0]
    svc.record("tv-industry")
    assert svc.freshness(svc.record("tv-industry"))["state"] == "current"
    fake.fail = ClientError("AccessDenied")
    now[0] += 500
    rec = svc.record("tv-industry")                       # no exception: the cached copy is served
    f = svc.freshness(rec)
    assert f["state"] == "stale" and f["error"] == "access_denied" and rec["analytics"]


def test_s3_outage_with_nothing_cached_is_unavailable_with_a_safe_code(tmp_path):
    svc, fake = make_ofcom(tmp_path)
    fake.fail = ClientError("AccessDenied")
    with pytest.raises(OfcomUnavailable) as exc:
        svc.record("tv-industry")
    assert exc.value.code == "access_denied"
    fake.fail = None
    assert svc.record("tv-industry")["id"] == "tv-industry"        # recovers on the next request


def test_a_failed_check_never_replaces_good_data_with_an_invalid_record(tmp_path):
    svc, fake = make_ofcom(tmp_path, check_interval=60)
    svc.record("commercial-radio")
    key = "commercial-radio-revenue-spend-stats-calendar.csv"
    fake.set(key, b"Year,Segment\n2024,x\n")              # the object is replaced by a file with the wrong schema
    out = svc.refresh("commercial-radio")
    assert out[0]["status"] == "invalid" and out[0]["result"] == "ingested"
    # the invalid record is visible (honest), but is not served as data
    assert svc.record("commercial-radio")["analytics"] is None


def test_lazy_refresh_off_never_calls_s3_on_read(tmp_path):
    svc, fake = make_ofcom(tmp_path, lazy_refresh=False)
    with pytest.raises(OfcomUnavailable) as exc:
        svc.record("tv-industry")
    assert exc.value.code == "not_ingested" and fake.calls == []
    svc.refresh("tv-industry")
    n = len(fake.calls)
    svc.clock = lambda: 10**10
    assert svc.record("tv-industry") and len(fake.calls) == n


def test_disabled_and_unknown_dataset(tmp_path):
    svc, fake = make_ofcom(tmp_path, enabled=False)
    with pytest.raises(OfcomUnavailable):
        svc.record("tv-industry")
    with pytest.raises(KeyError):
        svc.record("nope")
    assert fake.calls == []


def test_shared_processed_cache_lets_a_cold_instance_skip_the_big_download(tmp_path):
    a, fake = make_ofcom(tmp_path / "a", processed_prefix="processed/")
    a.record("psb-hours-spend")
    assert "processed/psb-hours-spend.json" in fake.objects
    settings = OfcomSettings(bucket=BUCKET, cache_dir=str(tmp_path / "b"), processed_prefix="processed/")
    b = OfcomService(settings, S3Source(settings, fake))                    # a different Lambda instance: empty /tmp
    rec = b.record("psb-hours-spend")
    assert rec["analytics"]["kpis"] and fake.count("get", "psb-hours-spend-for-website.csv") == 1


def test_processed_cache_write_failure_does_not_fail_ingestion(tmp_path):
    svc, fake = make_ofcom(tmp_path, processed_prefix="processed/")
    original = fake.put_object
    fake.put_object = lambda **kw: (_ for _ in ()).throw(ClientError("AccessDenied"))
    assert svc.record("tv-industry")["analytics"]
    fake.put_object = original


def test_freshness_reports_source_age_and_latest_reporting_year(tmp_path):
    svc, _ = make_ofcom(tmp_path, stale_after_days=30)
    rec = svc.record("tv-industry")
    f = svc.freshness(rec)
    assert f["latest_year"] == 2025 and f["source_last_modified"].startswith("2026-12-01") and f["state"] == "current"
    svc.clock = lambda: 4_000_000_000                       # decades later: verified long ago and the object is old
    assert svc.freshness(rec)["state"] == "stale" and svc.freshness(rec)["source_old"] is True


# -- S3 / credentials -------------------------------------------------------------------------------------
@pytest.mark.parametrize("raised,code", [(ClientError("NoSuchKey"), "object_not_found"), (ClientError("403"), "access_denied"),
                                         (ClientError("NoSuchBucket"), "bucket_not_found"), (ClientError("ExpiredToken"), "credentials_expired"),
                                         (type("NoCredentialsError", (Exception,), {})("secret-path"), "no_credentials"),
                                         (type("EndpointConnectionError", (Exception,), {})("x"), "s3_unreachable")])
def test_s3_errors_map_to_safe_codes_without_leaking_the_raw_message(raised, code):
    fake = FakeS3(FILES)
    fake.fail = raised
    with pytest.raises(OfcomSourceError) as exc:
        S3Source(OfcomSettings(bucket=BUCKET), fake).stat("x")
    assert exc.value.code == code and "secret-path" not in str(exc.value)


def test_named_profile_is_used_locally_but_ignored_on_lambda(monkeypatch):
    monkeypatch.setenv("OFCOM_AWS_PROFILE", "media-platform")
    monkeypatch.delenv("AWS_LAMBDA_FUNCTION_NAME", raising=False)
    assert OfcomSettings.from_env().profile == "media-platform"
    monkeypatch.setenv("AWS_LAMBDA_FUNCTION_NAME", "media-platform-api")
    s = OfcomSettings.from_env()
    assert s.profile == "" and s.cache_dir == "/tmp/ofcom-cache"           # the execution role supplies credentials; scratch is /tmp
    assert ofcom_config.on_lambda()


def test_defaults_match_the_deployment_and_env_overrides_apply(monkeypatch):
    for k in ("OFCOM_S3_BUCKET", "OFCOM_AWS_REGION", "AWS_REGION", "AWS_DEFAULT_REGION", "OFCOM_PROCESSED_PREFIX", "AWS_LAMBDA_FUNCTION_NAME"):
        monkeypatch.delenv(k, raising=False)
    s = OfcomSettings.from_env()
    assert (s.bucket, s.region, s.enabled, s.processed_prefix) == ("media-streaming-ofcom-data", "eu-west-2", True, "")
    monkeypatch.setenv("OFCOM_PROCESSED_PREFIX", "/processed")
    assert OfcomSettings.from_env().processed_prefix == "processed/"


def test_client_is_built_with_the_region_and_profile_and_no_credentials(monkeypatch):
    seen = {}

    class Session:
        def __init__(self, profile_name=None, region_name=None):
            seen.update(profile=profile_name, region=region_name)

        def client(self, name, config=None):
            seen.update(service=name, retries=config.retries, user_agent=config.user_agent_extra)
            return object()

    import boto3
    monkeypatch.setattr(boto3, "Session", Session)
    make_client(OfcomSettings(profile="media-platform"))
    assert seen["profile"] == "media-platform" and seen["region"] == "eu-west-2" and seen["service"] == "s3"
    assert seen["retries"]["max_attempts"] == 3
    make_client(OfcomSettings())
    assert seen["profile"] is None                                          # default chain: IAM role on Lambda


def test_settings_never_hold_secrets():
    fields = {f for f in OfcomSettings.__dataclass_fields__}
    assert not [f for f in fields if any(w in f for w in ("secret", "key", "token", "password"))]


@pytest.mark.parametrize("bad", ["../etc/passwd", "..", "a/b", "/abs", "tv-industry/../../x", "UPPER", "", "x" * 80, "a\\b", "a\x00b"])
def test_cache_refuses_ids_that_could_leave_the_cache_directory(tmp_path, bad):
    svc, fake = make_ofcom(tmp_path)
    assert svc.cache.get(bad) is None
    with pytest.raises(ValueError):
        svc.cache.put({"id": bad, "schema_version": 1})
    assert not any(p.name.endswith(".json") for p in tmp_path.parent.glob("*.json"))
    assert fake.calls == []
