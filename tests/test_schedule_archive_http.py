import json

import pytest
from fastapi.testclient import TestClient

from services.ingestion.main import create_app
from services.tv.archive import HttpScheduleArchive, S3ScheduleArchive
from tests.test_schedule_archive_s3 import FakeS3, slice_
from tests.tv_support import make_service

OP = {"X-API-Key": "op-key"}
ARCH = {"X-API-Key": "archive-key"}


@pytest.fixture
def lambda_side(tmp_path):
    svc, _ = make_service(tmp_path)
    svc.pipeline.archive = S3ScheduleArchive("b", client=FakeS3())
    return TestClient(create_app(object(), svc)), svc


def test_routes_need_the_operator_key(lambda_side):
    c, _ = lambda_side
    assert c.get("/api/v1/ingestion/s3/schedule?date_from=2026-12-01&date_to=2026-12-02").status_code == 401
    assert c.post("/api/v1/ingestion/s3/schedule", json={"slices": []}).status_code == 401


def test_round_trip_through_http_client_and_window_limit(lambda_side):
    c, _ = lambda_side

    def opener(req, timeout):                 # the Vercel-side client talking to the Lambda-side app
        path = req.full_url.split("/api/v1", 1)[1]
        r = c.post("/api/v1" + path, content=req.data, headers={**req.headers, "Content-Type": "application/json"}) if req.data else c.get("/api/v1" + path, headers=req.headers)
        assert r.status_code == 200, r.text
        return r.json()
    client = HttpScheduleArchive("https://lambda.example", "op-key", opener=opener)
    client.write_schedule_slices([slice_("tv", f"2026-12-{d:02d}") for d in range(1, 21)])
    got = client.read_schedule_slices("2026-12-01", "2026-12-20")
    assert len(got) == 20 and {g["kind"] for g in got} == {"tv"}
    assert c.get("/api/v1/ingestion/s3/schedule?date_from=2026-12-01&date_to=2026-12-30", headers=OP).status_code == 422
    bad = {"slices": [{**slice_("tv", "2026-12-01"), "kind": "../x"}]}
    assert c.post("/api/v1/ingestion/s3/schedule", json=bad, headers=OP).status_code == 422


def test_dedicated_archive_key_opens_only_the_archive_routes(tmp_path):
    svc, _ = make_service(tmp_path, schedule_archive_key="archive-key")
    svc.pipeline.archive = S3ScheduleArchive("b", client=FakeS3())
    c = TestClient(create_app(object(), svc))
    assert c.get("/api/v1/ingestion/s3/schedule?date_from=2026-12-01&date_to=2026-12-02", headers=ARCH).status_code == 200
    assert c.post("/api/v1/ingestion/refresh", headers=ARCH).status_code in (401, 403)
    assert c.get("/api/v1/ingestion/s3/schedule?date_from=2026-12-01&date_to=2026-12-02", headers={"X-API-Key": "wrong"}).status_code == 401


def test_http_client_refuses_insecure_or_keyless_config():
    with pytest.raises(ValueError):
        HttpScheduleArchive("http://x", "k")
    with pytest.raises(ValueError):
        HttpScheduleArchive("https://x", "")
    assert json.dumps({}) == "{}"


def test_vercel_side_app_does_not_serve_the_archive_routes(tmp_path):
    svc, _ = make_service(tmp_path)
    svc.pipeline.archive = HttpScheduleArchive("https://lambda.example", "op-key")
    c = TestClient(create_app(object(), svc))
    assert c.get("/api/v1/ingestion/s3/schedule?date_from=2026-12-01&date_to=2026-12-02", headers=OP).status_code == 503
