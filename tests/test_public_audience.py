"""Contract tests for the versioned Ofcom/Barb published data extract."""
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from services.tv.public_audience import router


def test_reported_viewing_snapshot():
    app = FastAPI()
    app.include_router(router, prefix="/api/v1")
    client = TestClient(app)
    response = client.get("/api/v1/audience/reported")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    data = response.json()
    assert data["is_live"] is False
    assert data["is_synthetic"] is False
    assert data["period"]["year"] == 2025
    assert data["source"]["measurement_provider"] == "Barb"
    assert data["source"]["publisher"] == "Ofcom"
    assert data["unit"] == "average daily minutes per person"
    assert data["broadcasters"][0] == {"name": "BBC", "linear_minutes": 34, "bvod_minutes": 12}
    assert sum(row["minutes"] for row in data["categories"]) == 263


def test_reported_years_and_missing_breakdown():
    app = FastAPI()
    app.include_router(router)
    client = TestClient(app)
    for year in (2022, 2023, 2024, 2025):
        response = client.get("/audience/reported", params={"year": year})
        assert response.status_code == 200
        assert response.json()["period"]["year"] == year
        assert len(response.json()["broadcasters"]) == 6
        assert (response.json()["categories"] is None) == (year != 2025)
    assert client.get("/audience/reported?year=2022").json()["broadcasters"][0]["linear_minutes"] == 46
    for invalid in ("2021", "2026", "abc"):
        assert client.get("/audience/reported", params={"year": invalid}).status_code == 422


def test_router_accepts_parent_auth_dependency():
    from fastapi import Depends

    def deny():
        raise HTTPException(403, "forbidden")

    app = FastAPI()
    app.include_router(router, dependencies=[Depends(deny)])
    assert TestClient(app).get("/audience/reported").status_code == 403
