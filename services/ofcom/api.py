"""REST API for the Ofcom datasets and analytics (/api/v1/ofcom/*). Read-only except the operator refresh."""
import logging

from fastapi import APIRouter, HTTPException, Query, Request, Response

from services.tv.logging_setup import log
from services.tv.security import require

from . import analytics
from .config import OfcomSettings
from .datasets import BY_ID, DATASETS, NOT_AUDIENCE
from .service import OfcomService, OfcomUnavailable

logger = logging.getLogger("ofcom.api")
# Annual statistics: a long browser/CDN lifetime is safe; the S3 fingerprint check decides when the data actually changes.
CACHE = "public, max-age=300, s-maxage=900, stale-while-revalidate=3600"
router = APIRouter(prefix="/ofcom", tags=["ofcom"])


def Year():  # noqa: N802 - a fresh Query per parameter: FastAPI binds the parameter name into the object, so one must not be shared
    return Query(None, ge=1990, le=2100)


def build_service() -> OfcomService:
    return OfcomService(OfcomSettings.from_env())


def svc(request: Request) -> OfcomService:
    return request.app.state.ofcom


def _record(request: Request, dataset_id: str) -> dict:
    try:
        rec = svc(request).record(dataset_id)
    except KeyError:
        raise HTTPException(404, f"Unknown dataset '{dataset_id}'") from None
    except OfcomUnavailable as exc:
        raise HTTPException(503, f"Ofcom data unavailable ({exc.code})", headers={"Retry-After": "60"}) from None
    if rec["status"] == "invalid":
        errors = [i["code"] for i in rec["schema"]["issues"] if i["level"] == "error"]
        raise HTTPException(502, f"Dataset '{dataset_id}' failed schema validation ({', '.join(errors)})")
    return rec


def _optional(request: Request, dataset_id: str) -> dict | None:
    try:
        return _record(request, dataset_id)
    except HTTPException:
        return None


def _filter(call, *args):
    try:
        return call(*args)
    except analytics.UnknownFilter as exc:
        raise HTTPException(422, f"{exc}. Valid values: {'; '.join(exc.valid[:40])}") from None


def _envelope(request: Request, response: Response, records: list[dict], data: dict, warnings: list[str] | None = None) -> dict:
    response.headers["Cache-Control"] = CACHE
    s = svc(request)
    return {"datasets": [s.meta(r) for r in records], "data": data, "classification": "industry-statistics",
            "is_audience_measurement": False, "notice": NOT_AUDIENCE, "warnings": warnings or []}


@router.get("/status", summary="Ofcom pipeline configuration, cache state and per-dataset freshness")
def status(request: Request, response: Response) -> dict:
    response.headers["Cache-Control"] = "no-store"
    s = svc(request)
    # The bucket name, profile and credentials are deliberately not returned.
    return {"enabled": s.settings.enabled, "region": s.settings.region, "check_interval_seconds": s.settings.check_interval,
            "lazy_refresh": s.settings.lazy_refresh, "shared_cache": bool(s.settings.processed_prefix),
            "credentials": "iam-role" if s.settings.profile == "" else "named-profile",
            "datasets": [s.summary(d) for d in DATASETS]}


@router.get("/datasets", summary="The five Ofcom datasets with schema validation status, reporting period and freshness")
def datasets(request: Request, response: Response) -> dict:
    response.headers["Cache-Control"] = "no-cache"
    s = svc(request)
    return {"items": [s.summary(d) for d in DATASETS], "notice": NOT_AUDIENCE}


@router.get("/datasets/{dataset_id}", summary="One dataset: schema report, validation issues and a row sample")
def dataset(dataset_id: str, request: Request, response: Response) -> dict:
    if dataset_id not in BY_ID:
        raise HTTPException(404, f"Unknown dataset '{dataset_id}'")
    s = svc(request)
    try:
        rec = s.record(dataset_id)
    except OfcomUnavailable as exc:
        raise HTTPException(503, f"Ofcom data unavailable ({exc.code})", headers={"Retry-After": "60"}) from None
    response.headers["Cache-Control"] = CACHE
    return {"dataset": s.meta(rec), "key": rec["key"], "format": rec["format"], "schema": rec["schema"], "sample": rec["sample"],
            "source": {k: rec["source"][k] for k in ("size_bytes", "last_modified")}, "processing": rec.get("processing")}


@router.get("/datasets/{dataset_id}/schema", summary="Expected versus observed schema and validation issues")
def dataset_schema(dataset_id: str, request: Request, response: Response) -> dict:
    return {"id": dataset_id, **dataset(dataset_id, request, response)["schema"]}


@router.get("/analytics/overview", summary="Headline Ofcom figures across all datasets")
def analytics_overview(request: Request, response: Response) -> dict:
    s = svc(request)
    recs = {d.id: _optional(request, d.id) for d in DATASETS}
    loaded = [r for r in recs.values() if r]
    if not loaded:
        raise HTTPException(503, "Ofcom data unavailable", headers={"Retry-After": "60"})
    missing = [d.title for d in DATASETS if recs[d.id] is None]
    out = _envelope(request, response, loaded, analytics.overview(recs), [f"{t} is unavailable" for t in missing])
    out["data"]["datasets"] = [s.summary(d) for d in DATASETS]
    return out


@router.get("/analytics/tv", summary="TV industry revenue, spend and output hours")
def analytics_tv(request: Request, response: Response, year_from: int | None = Year(), year_to: int | None = Year(),
                 chart: str | None = Query(None, max_length=120), metric: str | None = Query(None, max_length=40)) -> dict:
    rec = _record(request, "tv-industry")
    return _envelope(request, response, [rec], _filter(analytics.tv, rec, year_from, year_to, chart, metric))


@router.get("/analytics/radio", summary="Commercial radio revenue by segment")
def analytics_radio(request: Request, response: Response, year_from: int | None = Year(), year_to: int | None = Year(),
                    segment: str | None = Query(None, max_length=60)) -> dict:
    rec = _record(request, "commercial-radio")
    return _envelope(request, response, [rec], _filter(analytics.radio, rec, year_from, year_to, segment))


@router.get("/analytics/psb", summary="PSB output hours and spend by channel and genre, and first-run spend by source")
def analytics_psb(request: Request, response: Response, year_from: int | None = Year(), year_to: int | None = Year(),
                  scope: str = Query("Total", max_length=40), time_of_day: str = Query("All Day", max_length=20),
                  genre: str | None = Query(None, max_length=60)) -> dict:
    hours, spend = _optional(request, "psb-hours-spend"), _optional(request, "psb-spend-by-source")
    if hours is None and spend is None:
        raise HTTPException(503, "Ofcom PSB data unavailable", headers={"Retry-After": "60"})
    warnings = [f"{t} is unavailable" for t, r in (("PSB hours and spend", hours), ("PSB spend by source", spend)) if r is None]
    data = _filter(analytics.psb, hours, spend, year_from, year_to, scope, time_of_day, genre)
    return _envelope(request, response, [r for r in (hours, spend) if r], data, warnings)


@router.get("/analytics/telecoms", summary="UK telecoms revenues, usage, take-up and satisfaction")
def analytics_telecoms(request: Request, response: Response, year_from: int | None = Year(), year_to: int | None = Year(),
                       sector: str | None = Query(None, max_length=40), title: str | None = Query(None, max_length=200)) -> dict:
    rec = _record(request, "telecoms")
    return _envelope(request, response, [rec], _filter(analytics.telecoms, rec, year_from, year_to, sector, title))


@router.post("/refresh", summary="Check S3 and re-ingest changed datasets (operator)")
def refresh(request: Request, dataset_id: str | None = Query(None, max_length=40), force: bool = False) -> dict:
    principal = require(request, request.app.state.tv.settings, "operator")
    if dataset_id and dataset_id not in BY_ID:
        raise HTTPException(404, f"Unknown dataset '{dataset_id}'")
    log(logger, logging.INFO, "ofcom_refresh_requested", role=principal.role, via=principal.via, dataset=dataset_id, force=force)
    return {"results": svc(request).refresh(dataset_id, force)}
