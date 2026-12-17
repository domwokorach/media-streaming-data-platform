"""Internal REST API (/api/v1) for UK TV and streaming data."""
import logging
import uuid
from typing import Literal

from fastapi import APIRouter, FastAPI, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from . import audience
from .config import Settings
from .logging_setup import configure, log
from .ratelimit import SlidingWindowLimiter
from .security import require
from .service import TVService, get_service

logger = logging.getLogger("tv.api")
DATE = r"^\d{4}-\d{2}-\d{2}$"
CSP = ("default-src 'self'; script-src 'self'; style-src 'self' https://fonts.googleapis.com; "
       "font-src https://fonts.gstatic.com; img-src 'self' data: https://static.tvmaze.com; "
       "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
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
                 limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0)) -> dict:
    _read(request)
    response.headers["Cache-Control"] = PUBLIC_CACHE
    result = svc(request).schedule(kind="streaming", channel=platform, date_from=date_from, date_to=date_to,
                                   q=q, genre=genre, limit=limit, offset=offset)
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


@router.get("/ingestion/cron", tags=["ingestion"], include_in_schema=False)
def ingestion_cron(request: Request) -> dict:
    """GET variant for Vercel Cron, which sends `Authorization: Bearer $CRON_SECRET`."""
    require(request, cfg(request), "operator")
    return svc(request).refresh("cron", "incremental")


@router.get("/admin/logs", tags=["admin"], summary="Recent structured logs (admin only)")
def admin_logs(request: Request, limit: int = Query(100, ge=1, le=500)) -> dict:
    require(request, cfg(request), "admin")
    from .logging_setup import RING
    return {"items": list(RING)[-limit:]}


def install(app: FastAPI, service: TVService | None = None) -> None:
    """Attach the TV API, security middleware and CORS to an existing FastAPI app."""
    configure()
    app.state.tv = service or get_service()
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
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Strict-Transport-Security"] = "max-age=63072000; includeSubDomains"
        if not path.startswith(("/docs", "/redoc", "/openapi", "/snapshot", "/dashboard")):
            response.headers["Content-Security-Policy"] = CSP
        log(logger, logging.INFO, "request", method=request.method, path=path, status=response.status_code,
            request_id=rid)
        return response

    app.include_router(router)
