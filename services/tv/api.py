"""Internal REST API (/api/v1) for UK TV and streaming data."""
import csv
import io
import logging
import uuid
from datetime import date, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from services.ofcom import api as ofcom_api
from services.ofcom import barb_api
from services.ofcom.barb_s3 import BarbS3

from . import archive_api, audience, audience_api, platform, public_audience, tvmaze_api
from . import brands as brand_registry
from . import service as service_mod
from .analytics import NATIONS, Q
from .config import Settings
from .logging_setup import configure, log
from .ratelimit import SlidingWindowLimiter
from .security import require
from .service import TVService, get_service

logger = logging.getLogger("tv.api")
DATE = r"^\d{4}-\d{2}-\d{2}$"
CSP_BASE = ("default-src 'self'; script-src 'self'; style-src 'self' https://fonts.googleapis.com; "
       "font-src https://fonts.gstatic.com; img-src 'self' data: https://static.tvmaze.com; "
       "connect-src 'self'; frame-ancestors 'self'; base-uri 'none'; form-action 'self'")
CSP = CSP_BASE
PUBLIC_CACHE = "public, max-age=30, s-maxage=60, stale-while-revalidate=300"


def svc(request: Request) -> TVService:
    return request.app.state.tv


def cfg(request: Request) -> Settings:
    return request.app.state.tv.settings


def client_ip(request: Request) -> str:
    return (request.headers.get("x-real-ip") or (request.client.host if request.client else "unknown"))


router = APIRouter(prefix="/api/v1")


def _read(request: Request) -> None:
    require(request, cfg(request), "public")


router.include_router(public_audience.router, dependencies=[Depends(_read)])
router.include_router(tvmaze_api.router, dependencies=[Depends(_read)])
router.include_router(ofcom_api.router, dependencies=[Depends(_read)])
router.include_router(barb_api.router, dependencies=[Depends(_read)])
router.include_router(archive_api.router)


# -- health ---------------------------------------------------------------------------------
@router.get("/health", tags=["system"], summary="Liveness probe")
def health() -> dict:
    return {"status": "ok"}


@router.get("/ready", tags=["system"], summary="Readiness probe (database reachable)")
def ready(request: Request, response: Response) -> dict:
    result = svc(request).readiness()
    if not result["ready"]:
        response.status_code = 503
    return result


@router.get("/status", tags=["system"], summary="Upstream connectivity, ingestion and cache status")
def status(request: Request, response: Response) -> dict:
    _read(request)
    response.headers["Cache-Control"] = "no-store"
    return svc(request).status()


# -- TV -------------------------------------------------------------------------------------
@router.get("/tv/schedule", tags=["tv"], summary="UK television schedule (Europe/London times)")
def tv_schedule(request: Request, response: Response, channel: str | None = Query(None, max_length=100),
                date_from: str | None = Query(None, pattern=DATE), date_to: str | None = Query(None, pattern=DATE),
                genre: str | None = Query(None, max_length=50), q: str | None = Query(None, max_length=100),
                limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0)) -> dict:
    _read(request)
    response.headers["Cache-Control"] = PUBLIC_CACHE
    return svc(request).schedule(kind="tv", channel=channel, date_from=date_from, date_to=date_to, q=q,
                                 genre=genre, limit=limit, offset=offset)


@router.get("/tv/streaming", tags=["tv"], summary="Streaming schedule and platform metadata")
def tv_streaming(request: Request, response: Response, platform: str | None = Query(None, max_length=100),
                 date_from: str | None = Query(None, pattern=DATE), date_to: str | None = Query(None, pattern=DATE),
                 genre: str | None = Query(None, max_length=50), q: str | None = Query(None, max_length=100),
                 scope: Literal["uk", "global", "other_local"] | None = Query(
                     None, description="uk = a UK service; global = a service with no country (UK availability NOT confirmed)"),
                 limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0)) -> dict:
    _read(request)
    response.headers["Cache-Control"] = PUBLIC_CACHE
    result = svc(request).schedule(kind="streaming", channel=platform, date_from=date_from, date_to=date_to,
                                   q=q, genre=genre, limit=limit, offset=offset, scope=scope)
    result["platforms"] = svc(request).streaming_platforms()
    return result


@router.get("/tv/programmes", tags=["tv"], summary="Programme catalogue")
def tv_programmes(request: Request, response: Response, q: str | None = Query(None, max_length=100),
                  genre: str | None = Query(None, max_length=50), network: str | None = Query(None, max_length=100),
                  status: str | None = Query(None, max_length=50),
                  sort: Literal["name", "rating", "updated"] = "name",
                  limit: int = Query(24, ge=1, le=100), offset: int = Query(0, ge=0)) -> dict:
    _read(request)
    response.headers["Cache-Control"] = PUBLIC_CACHE
    return svc(request).programmes(q=q, genre=genre, network=network, status=status, sort=sort,
                                   limit=limit, offset=offset)


@router.get("/tv/programmes/{programme_id}", tags=["tv"],
            summary="Programme detail with episodes, cast and images")
def tv_programme(programme_id: int, request: Request, response: Response) -> dict:
    _read(request)
    response.headers["Cache-Control"] = PUBLIC_CACHE
    result = svc(request).programme(programme_id)
    if result is None:
        raise HTTPException(404, "Programme not found")
    return result


@router.get("/tv/search", tags=["tv"], summary="Search programmes (live TVmaze search with local fallback)")
def tv_search(request: Request, q: str = Query(..., min_length=2, max_length=100)) -> dict:
    _read(request)
    return svc(request).search(q.strip())


@router.get("/tv/networks", tags=["tv"], summary="Broadcast networks and streaming platforms")
def tv_networks(request: Request, response: Response) -> dict:
    _read(request)
    response.headers["Cache-Control"] = PUBLIC_CACHE
    return svc(request).networks()


@router.get("/tv/genres", tags=["tv"], summary="Genre distribution")
def tv_genres(request: Request, response: Response) -> dict:
    _read(request)
    response.headers["Cache-Control"] = PUBLIC_CACHE
    return svc(request).genres()


# -- analytics ------------------------------------------------------------------------------
@router.get("/analytics/summary", tags=["analytics"], summary="Dashboard metrics from stored source data")
def analytics_summary(request: Request, response: Response) -> dict:
    _read(request)
    response.headers["Cache-Control"] = PUBLIC_CACHE
    return svc(request).summary()


@router.get("/analytics/audience-sources", tags=["analytics"],
            summary="Audience data sources with measurement type and classification")
def audience_sources(request: Request) -> dict:
    _read(request)
    return {"datasets": audience.datasets(cfg(request)),
            "notice": "TVmaze does not provide audience viewing figures. No estimated or simulated "
                      "viewing data is shown as official UK audience data."}


@router.get("/analytics/quality", tags=["analytics"], summary="Field completeness and integrity checks")
def analytics_quality(request: Request, response: Response) -> dict:
    _read(request)
    response.headers["Cache-Control"] = PUBLIC_CACHE
    return svc(request).store.quality()


# -- analytics (period-aware) ------------------------------------------------------------------
Preset = Literal["today", "yesterday", "this_week", "last_week", "this_month", "last_month", "last_30_days",
                 "last_90_days", "this_year", "last_year", "custom"]
AgeGroup = Literal["4-15", "16-24", "25-34", "35-44", "45-54", "55-64", "65+"]
Region = Literal["england", "scotland", "wales", "northern-ireland"]
Gran = Literal["day", "week", "month", "quarter", "year"]
Metric = Literal["broadcasts", "scheduled_hours", "average_audience", "viewing_hours"]


def _build_q(request: Request, preset: str | None, start_date, end_date, granularity, channel_id, region, age_group, platform,
             metric, limit, offset, demo, compare) -> Q:
    _read(request)
    try:
        start = date.fromisoformat(start_date) if start_date else None
        end = date.fromisoformat(end_date) if end_date else None
        if bool(start) != bool(end):
            raise ValueError("start_date and end_date must be given together")
        if start and end and (end < start or (end - start).days > 3660):
            raise ValueError("invalid date range (end before start, or longer than 10 years)")
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    if demo and not cfg(request).demo_mode_enabled:
        raise HTTPException(403, "Demo Mode is disabled on this deployment")
    return Q(preset=preset or "last_30_days", explicit=preset is not None, start=start, end=end, granularity=granularity, channel_id=channel_id,
             region=NATIONS[region][1] if region else None, age_group=age_group, platform=platform, metric=metric,
             limit=limit, offset=offset, demo=demo, compare=compare)


def query_params(request: Request, preset: Preset | None = None, start_date: str | None = Query(None, pattern=DATE),
                 end_date: str | None = Query(None, pattern=DATE), granularity: Gran = "day",
                 channel_id: str | None = Query(None, pattern=r"^[a-z0-9-]{1,80}$"), region: Region | None = None,
                 age_group: AgeGroup | None = None, platform: str | None = Query(None, max_length=100),
                 metric: Metric = "broadcasts", limit: int = Query(50, ge=1, le=500), offset: int = Query(0, ge=0),
                 demo: bool = False, compare: bool = True) -> Q:
    return _build_q(request, preset, start_date, end_date, granularity, channel_id, region, age_group, platform,
                    metric, limit, offset, demo, compare)


def query_params_path(request: Request, preset: Preset | None = None, start_date: str | None = Query(None, pattern=DATE),
                      end_date: str | None = Query(None, pattern=DATE), granularity: Gran = "day",
                      region: Region | None = None, age_group: AgeGroup | None = None,
                      platform: str | None = Query(None, max_length=100), metric: Metric = "broadcasts",
                      limit: int = Query(50, ge=1, le=500), offset: int = Query(0, ge=0), demo: bool = False,
                      compare: bool = True) -> Q:
    return _build_q(request, preset, start_date, end_date, granularity, None, region, age_group, platform, metric,
                    limit, offset, demo, compare)


def _ana(request: Request):
    return svc(request).analytics


def _out(request: Request, response: Response, result: dict, q: Q) -> dict:
    response.headers["Cache-Control"] = "no-store" if q.demo else PUBLIC_CACHE
    return result


@router.get("/analytics/range", tags=["analytics"], summary="Resolve a preset to concrete dates (Europe/London)")
def analytics_range(request: Request, q: Q = Depends(query_params)) -> dict:
    rng, prev = _ana(request).frame(q)
    return {"range": rng.as_dict(), "previous_range": prev.as_dict(), "timezone": cfg(request).timezone}


@router.get("/analytics/overview", tags=["analytics"], summary="KPI cards with comparison, change and sparkline")
def analytics_overview(request: Request, response: Response, q: Q = Depends(query_params)) -> dict:
    svc(request).ensure_fresh()
    return _out(request, response, _ana(request).overview(q), q)


@router.get("/analytics/daily", tags=["analytics"], summary="Daily series")
def analytics_daily(request: Request, response: Response, q: Q = Depends(query_params)) -> dict:
    svc(request).ensure_fresh()
    return _out(request, response, _ana(request).series(Q(**{**q.__dict__, "granularity": "day"})), q)


@router.get("/analytics/weekly", tags=["analytics"], summary="Monday-Sunday breakdown with week-over-week comparison")
def analytics_weekly(request: Request, response: Response, q: Q = Depends(query_params)) -> dict:
    svc(request).ensure_fresh()
    return _out(request, response, _ana(request).weekly(q), q)


@router.get("/analytics/monthly", tags=["analytics"], summary="Monthly analytics with calendar heatmap")
def analytics_monthly(request: Request, response: Response, q: Q = Depends(query_params)) -> dict:
    return _out(request, response, _ana(request).monthly(q), q)


@router.get("/analytics/yearly", tags=["analytics"], summary="Annual analytics with year-over-year comparison")
def analytics_yearly(request: Request, response: Response, year: int | None = Query(None, ge=2000, le=2100),
                     q: Q = Depends(query_params)) -> dict:
    return _out(request, response, _ana(request).yearly(q, year), q)


@router.get("/analytics/audience", tags=["analytics"], summary="Audience trends (real data, or N/A; labelled demo on request)")
def analytics_audience(request: Request, response: Response, q: Q = Depends(query_params)) -> dict:
    return _out(request, response, _ana(request).audience(q), q)


@router.get("/analytics/population", tags=["analytics"], summary="ONS population by UK nation and age band")
def analytics_population(request: Request, response: Response, q: Q = Depends(query_params)) -> dict:
    return _out(request, response, _ana(request).population(q), q)


@router.get("/analytics/demographics", tags=["analytics"], summary="Audience and population by age group")
def analytics_demographics(request: Request, response: Response, q: Q = Depends(query_params)) -> dict:
    return _out(request, response, _ana(request).demographics(q), q)


@router.get("/analytics/regions", tags=["analytics"], summary="Population and audience by UK nation")
def analytics_regions(request: Request, response: Response, q: Q = Depends(query_params)) -> dict:
    return _out(request, response, _ana(request).regions(q), q)


@router.get("/analytics/channels", tags=["analytics"], summary="Discovered TV channels with schedule and audience stats")
def analytics_channels(request: Request, response: Response, q: Q = Depends(query_params),
                       search: str | None = Query(None, max_length=60),
                       sort: Literal["broadcasts", "name", "programmes", "audience"] = "broadcasts") -> dict:
    svc(request).ensure_fresh()
    return _out(request, response, _ana(request).channels(q, "tv", search, sort), q)


@router.get("/analytics/channels/{channel_id}", tags=["analytics"], summary="One channel or platform in detail")
def analytics_channel(channel_id: str, request: Request, response: Response,
                      q: Q = Depends(query_params_path)) -> dict:
    if not channel_id or len(channel_id) > 80 or not all(c.isalnum() or c == "-" for c in channel_id):
        raise HTTPException(422, "invalid channel id")
    result = _ana(request).channel(q, channel_id)
    if result is None:
        raise HTTPException(404, "Channel not found in the selected period")
    return _out(request, response, result, q)


@router.get("/analytics/streaming", tags=["analytics"], summary="Streaming platforms, schedules and popularity rankings")
def analytics_streaming(request: Request, response: Response, q: Q = Depends(query_params)) -> dict:
    svc(request).ensure_fresh()
    svc(request).ensure_rankings()
    return _out(request, response, _ana(request).streaming(q), q)


@router.get("/analytics/market-share", tags=["analytics"], summary="Audience share (if measured) and schedule share")
def analytics_market_share(request: Request, response: Response, q: Q = Depends(query_params)) -> dict:
    return _out(request, response, _ana(request).market_share(q), q)


@router.get("/analytics/trends", tags=["analytics"], summary="Trend for one metric")
def analytics_trends(request: Request, response: Response, q: Q = Depends(query_params)) -> dict:
    return _out(request, response, _ana(request).trends(q), q)


def _safe_cell(v):
    if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + v  # neutralise spreadsheet formula injection
    return v


@router.get("/analytics/export", tags=["analytics"], summary="Export a dataset as CSV or JSON with provenance")
def analytics_export(request: Request, q: Q = Depends(query_params),
                     dataset: Literal["channels", "schedule", "trends"] = "channels",
                     format: Literal["csv", "json"] = "csv") -> Response:
    cols, rows, meta = _ana(request).export_rows(q, dataset)
    name = f"{dataset}-{meta['range']['start_date']}_{meta['range']['end_date']}.{format}"
    headers = {"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"}
    if format == "json":
        return JSONResponse({"dataset": dataset, **meta, "rows": rows}, headers=headers)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(cols)
    for r in rows:
        w.writerow([_safe_cell(r.get(c)) for c in cols])
    buf.write("# Source: " + "; ".join(f"{p['source']} ({p['classification']})" for p in meta["provenance"]) + "\n")
    return Response(buf.getvalue(), media_type="text/csv; charset=utf-8", headers=headers)


# -- ingestion (protected) ------------------------------------------------------------------
@router.get("/ingestion/runs", tags=["ingestion"], summary="Recent ingestion runs")
def ingestion_runs(request: Request, limit: int = Query(20, ge=1, le=100)) -> dict:
    _read(request)
    return {"items": svc(request).store.runs(limit), **svc(request).store.run_stats()}


@router.post("/ingestion/refresh", tags=["ingestion"], summary="Trigger an ingestion run (operator or admin)")
def ingestion_refresh(request: Request, mode: Literal["incremental", "full"] = "incremental") -> dict:
    principal = require(request, cfg(request), "operator")
    log(logger, logging.INFO, "refresh_requested", role=principal.role, via=principal.via, mode=mode)
    return svc(request).refresh("api", mode)


def _guard_source(call, request: Request, principal_role="operator", what=""):
    p = require(request, cfg(request), principal_role)
    log(logger, logging.INFO, "source_refresh_requested", what=what, role=p.role, via=p.via)
    try:
        return call()
    except Exception as exc:  # report upstream failures without leaking internals
        log(logger, logging.WARNING, "source_refresh_failed", what=what, error=type(exc).__name__)
        raise HTTPException(502, f"{what} refresh failed: {type(exc).__name__}") from None


@router.post("/ingestion/population/refresh", tags=["ingestion"], summary="Load ONS population (operator)")
def refresh_population(request: Request) -> dict:
    return _guard_source(lambda: service_mod.refresh_population(svc(request)), request, "operator", "ONS population")


@router.post("/ingestion/rankings/refresh", tags=["ingestion"], summary="Load Netflix UK Top 10 (operator)")
def refresh_rankings(request: Request) -> dict:
    return _guard_source(lambda: service_mod.refresh_rankings(svc(request)), request, "operator", "Netflix rankings")


@router.get("/providers", tags=["platform"], summary="Connection status of every data provider")
def providers(request: Request, response: Response) -> dict:
    """Eleven possible states with a plain-language message, last success, refresh frequency and source. Contains no secrets."""
    _read(request)
    out = svc(request).provider_status()
    # A placeholder ("connecting" / "synchronising") must not be frozen at the edge; only settled states are cacheable.
    settled = out["overall"]["state"] not in ("connecting", "synchronising")
    response.headers["Cache-Control"] = "public, max-age=10, s-maxage=10" if settled else "no-store"
    return out


@router.get("/analytics/youtube/live", tags=["analytics"], summary="Concurrent livestream viewers on official UK news channels (YouTube)")
def youtube_live(request: Request, response: Response) -> dict:
    """Platform-reported YouTube viewers. Kept separate from UK television audience figures and never added to them."""
    _read(request)
    service = svc(request)
    service.youtube.ensure_polled()           # serverless hosts poll on read (at most once per interval)
    response.headers["Cache-Control"] = "public, max-age=15, s-maxage=15"
    out = service.youtube.live()
    out["provider"] = next(p for p in service.provider_status()["providers"] if p["id"] == "youtube-live")
    return out


@router.get("/analytics/youtube/history", tags=["analytics"], summary="Stored livestream history for weekly, monthly and yearly charts")
def youtube_history(request: Request, response: Response, granularity: Literal["day", "week", "month", "quarter", "year"] = "day",
                    start_date: date | None = None, end_date: date | None = None,
                    channel: str | None = Query(None, pattern=r"^[a-z0-9-]{1,40}$")) -> dict:
    _read(request)
    response.headers["Cache-Control"] = "public, max-age=60, s-maxage=60"
    return svc(request).youtube.history(granularity, start_date.isoformat() if start_date else None,
                                        end_date.isoformat() if end_date else None, channel)


@router.post("/ingestion/youtube/poll", tags=["ingestion"], summary="Poll YouTube livestream viewers now (operator)")
def poll_youtube(request: Request) -> dict:
    return _guard_source(lambda: svc(request).youtube.poll(force=True), request, "operator", "YouTube livestream poll")


@router.post("/ingestion/youtube/refresh", tags=["ingestion"], summary="Load YouTube statistics (operator)")
def refresh_youtube(request: Request) -> dict:
    return _guard_source(lambda: service_mod.refresh_youtube(svc(request)), request, "operator", "YouTube")


@router.post("/ingestion/backfill", tags=["ingestion"], summary="Backfill historical schedule dates (operator)")
def backfill(request: Request, start_date: str = Query(..., pattern=DATE), end_date: str = Query(..., pattern=DATE)) -> dict:
    require(request, cfg(request), "operator")
    try:
        start, end = date.fromisoformat(start_date), date.fromisoformat(end_date)
    except ValueError:
        raise HTTPException(422, "invalid date") from None
    if end < start or (end - start).days > 30:
        raise HTTPException(422, "range must be 1-31 days (call repeatedly for longer history)")
    dates = [(start + timedelta(days=i)).isoformat() for i in range((end - start).days + 1)]
    return svc(request).refresh("api", "backfill", dates)


@router.post("/ingestion/audience/import", tags=["ingestion"],
             summary="Import real audience measurements as CSV (admin only)")
async def import_audience(request: Request, source: str = Query(..., min_length=2, max_length=100),
                          classification: Literal["Official audience measurement", "Historical viewing data"] = Query(...),
                          measurement_type: str = Query(..., min_length=3, max_length=200)) -> dict:
    require(request, cfg(request), "admin")
    body = await request.body()
    if len(body) > 10_000_000:
        raise HTTPException(413, "CSV too large (max 10 MB)")
    try:
        return service_mod.import_audience(svc(request), body.decode("utf-8-sig"), source, classification, measurement_type)
    except (ValueError, UnicodeDecodeError) as exc:
        raise HTTPException(422, str(exc)) from None


@router.get("/ingestion/cron", tags=["ingestion"], include_in_schema=False)
def ingestion_cron(request: Request) -> dict:
    """GET variant for Vercel Cron, which sends `Authorization: Bearer $CRON_SECRET`."""
    require(request, cfg(request), "operator")
    result = svc(request).refresh("cron", "incremental")
    try:                      # Ofcom: one S3 HEAD per dataset; a file is re-read only if it changed. Never fails the TV refresh.
        result["ofcom"] = request.app.state.ofcom.refresh() if request.app.state.ofcom.settings.enabled else "disabled"
    except Exception as exc:
        result["ofcom"] = f"error: {type(exc).__name__}"
    try:                      # Barb: only imports when a sidecar supplies the reporting dates; otherwise reports needs_period
        barb = request.app.state.barb_s3
        barb.ensure_hydrated()
        result["barb"] = barb.import_now()["status"] if request.app.state.ofcom.settings.enabled else "disabled"
    except Exception as exc:
        result["barb"] = f"error: {type(exc).__name__}"
    return result


@router.get("/admin/logs", tags=["admin"], summary="Recent structured logs (admin only)")
def admin_logs(request: Request, limit: int = Query(100, ge=1, le=500)) -> dict:
    require(request, cfg(request), "admin")
    from .logging_setup import RING
    return {"items": list(RING)[-limit:]}


# -- brands, broadcasters, news and platform views -------------------------------------------------
@router.get("/tv/brands", tags=["tv"], summary="Broadcaster brand logos (Brandfetch) for discovered channels")
def tv_brands(request: Request, response: Response,
              names: str = Query("", max_length=2000, description="Extra comma-separated channel names to resolve (max 100)")) -> dict:
    _read(request)
    response.headers["Cache-Control"] = PUBLIC_CACHE
    extra = [n.strip() for n in names.split(",") if n.strip()][:100]
    extra = [n for n in extra if len(n) <= 80]
    known = svc(request).analytics.ext.channel_names()                       # all stored channels, not just the current window
    documented = [c for b in platform.BROADCASTERS for c in b["channels"]]    # BBC iPlayer, ITVX... may never appear in a schedule
    return platform.brands(svc(request), list(dict.fromkeys([*known, *documented, *extra])))


@router.get("/analytics/broadcasters", tags=["analytics"], summary="BBC, ITV, Channel 4, Channel 5 and Sky aggregates")
def analytics_broadcasters(request: Request, response: Response, q: Q = Depends(query_params)) -> dict:
    _read(request)
    response.headers["Cache-Control"] = PUBLIC_CACHE
    return svc(request).analytics.broadcasters(q)


@router.get("/news", tags=["news"], summary="Headlines from permitted publisher RSS feeds (links to originals)")
def news(request: Request, response: Response, publisher: Literal["bbc", "sky", "channel4", "itv"] | None = None,
         category: str | None = Query(None, max_length=60), limit: int = Query(12, ge=1, le=50),
         offset: int = Query(0, ge=0)) -> dict:
    _read(request)
    if not cfg(request).news_enabled:
        raise HTTPException(404, "news is disabled")
    response.headers["Cache-Control"] = PUBLIC_CACHE
    data = svc(request).news.latest(publisher)
    items = [i for i in data["items"] if not category or (i["category"] or "").lower() == category.lower()]
    cats = sorted({i["category"] for i in data["items"] if i["category"]})
    return {"items": items[offset:offset + limit], "total": len(items), "limit": limit, "offset": offset,
            "categories": cats, "publishers": data["publishers"],
            "attribution": "Headlines and descriptions are the publishers' own, shown with a link to the original article. "
                           "Publisher images are not displayed."}


@router.get("/platform/info", tags=["platform"], summary="Version and runtime (non-sensitive)")
def platform_info(request: Request) -> dict:
    _read(request)
    return platform.public_info(svc(request))


@router.get("/platform/catalogue", tags=["platform"], summary="Data catalogue: datasets, provenance, freshness")
def platform_catalogue(request: Request, response: Response) -> dict:
    _read(request)
    response.headers["Cache-Control"] = PUBLIC_CACHE
    return platform.catalogue(svc(request))


@router.get("/platform/infrastructure", tags=["admin"], summary="Configured integrations and secret presence (admin only)")
def platform_infrastructure(request: Request) -> dict:
    require(request, cfg(request), "admin")
    return platform.infrastructure(svc(request))


@router.get("/platform/deployments", tags=["admin"], summary="Recent GitHub deployments (operator or admin)")
def platform_deployments(request: Request) -> dict:
    require(request, cfg(request), "operator")
    try:
        return platform.deployments(getattr(svc(request), "deploy_transport", platform.urllib_transport))
    except (platform.UpstreamError, OSError, ValueError) as exc:
        raise HTTPException(502, f"deployment history unavailable: {type(exc).__name__}") from exc


def install(app: FastAPI, service: TVService | None = None) -> None:
    """Attach the TV API, security middleware and CORS to an existing FastAPI app."""
    configure()
    app.state.tv = service or get_service()
    if getattr(app.state, "ofcom", None) is None:      # no network or credentials are touched until the first Ofcom request
        app.state.ofcom = ofcom_api.build_service()
    if getattr(app.state, "barb_s3", None) is None:
        o = app.state.ofcom
        app.state.barb_s3 = BarbS3(o.settings, o.source, lambda: app.state.tv.ext)
    s = app.state.tv.settings
    limiter = SlidingWindowLimiter(s.rate_limit_per_minute)
    write_limiter = SlidingWindowLimiter(10)
    auth_fail_limiter = SlidingWindowLimiter(10)
    app.state.limiters = (limiter, write_limiter, auth_fail_limiter)

    if s.cors_origins:
        app.add_middleware(CORSMiddleware, allow_origins=list(s.cors_origins), allow_methods=["GET", "POST"],
                           allow_headers=["X-API-Key", "Authorization", "Content-Type"], max_age=600)

    @app.middleware("http")
    async def guard(request: Request, call_next):
        rid = request.headers.get("x-request-id", "")[:64] or uuid.uuid4().hex[:16]
        path = request.url.path
        if path.startswith("/api/"):
            ip = client_ip(request)
            limits = [(limiter, ip)]
            if request.method not in ("GET", "HEAD", "OPTIONS") or path.startswith("/api/v1/admin"):
                limits.append((write_limiter, ip))
            for lim, key in limits:
                allowed, retry = lim.check(key)
                if not allowed:
                    return JSONResponse({"detail": "Rate limit exceeded"}, status_code=429,
                                        headers={"Retry-After": str(retry), "X-Request-ID": rid})
        response = await call_next(request)
        if path.startswith("/api/") and response.status_code in (401, 403):
            allowed, retry = auth_fail_limiter.check(client_ip(request))
            if not allowed:
                return JSONResponse({"detail": "Too many failed authentication attempts"}, status_code=429,
                                    headers={"Retry-After": str(retry), "X-Request-ID": rid})
        response.headers["X-Request-ID"] = rid
        response.headers["X-Content-Type-Options"] = "nosniff"
        # Not "no-referrer": third-party image CDNs (Brandfetch) require the request origin and treat its absence as hotlinking.
        # Cross-origin requests still receive the origin only, never a path or query. Sensitive links use rel=noreferrer.
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["X-Frame-Options"] = "SAMEORIGIN"     # same-origin only: the React shell hosts not-yet-migrated pages in a frame
        response.headers["Strict-Transport-Security"] = "max-age=63072000; includeSubDomains"
        if not path.startswith(("/docs", "/redoc", "/openapi", "/snapshot", "/dashboard")):
            response.headers["Content-Security-Policy"] = csp_for(request)
        log(logger, logging.INFO, "request", method=request.method, path=path, status=response.status_code,
            request_id=rid)
        return response

    app.include_router(router)
    app.include_router(audience_api.router)


def csp_for(request: Request) -> str:
    """CSP, widened to the YouTube thumbnail host and, only when logos are configured, the logo CDN."""
    st = getattr(request.app.state, "tv", None)
    s = getattr(st, "settings", None)
    hosts = ["https://static.tvmaze.com"]
    if s is not None and brand_registry.enabled(s):
        hosts.append(f"https://{brand_registry.api_host(s)}")
    hosts.append("https://i.ytimg.com")
    return CSP_BASE.replace("https://static.tvmaze.com", " ".join(hosts))
