"""Public audience API (/api/*): Barb weekly summary, viewing hours, ONS population, YouTube live, source status.

Every response names its source and classification. Barb audience, ONS population and YouTube concurrent viewers are
separate datasets and are never summed or presented as directly comparable.
"""
import logging
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response

from . import barb_weekly
from .logging_setup import log
from .security import require
from .timeutil import iso, utcnow

logger = logging.getLogger("tv.audience_api")
PERIOD = Literal["week", "four_week"]
router = APIRouter(prefix="/api", tags=["audience"])
CACHE = "public, max-age=30, s-maxage=60, stale-while-revalidate=300"


def _svc(request: Request):
    return request.app.state.tv


def _read(request: Request) -> None:
    require(request, _svc(request).settings, "public")
    barb = getattr(request.app.state, "barb_s3", None)
    if barb is not None:
        barb.ensure_hydrated()      # a cold instance restores previously imported Barb periods from S3 (no-op once done / when not configured)


router_dep = [Depends(_read)]


@router.get("/audience", dependencies=router_dep, summary="Barb weekly viewing summary with change versus the previous period")
def audience(request: Request, response: Response, period_type: PERIOD | None = None,
             start: date | None = Query(None, description="Period start (Monday); default latest")) -> dict:
    response.headers["Cache-Control"] = CACHE
    ext = _svc(request).ext
    return barb_weekly.audience(ext, barb_weekly.resolve_type(ext, period_type), start.isoformat() if start else None)


@router.get("/audience/history", dependencies=router_dep, summary="Historical Barb share and reach per broadcaster")
def audience_history(request: Request, response: Response, period_type: PERIOD | None = None, limit: int = Query(52, ge=2, le=260)) -> dict:
    response.headers["Cache-Control"] = CACHE
    ext = _svc(request).ext
    return barb_weekly.history(ext, barb_weekly.resolve_type(ext, period_type), limit)


@router.get("/viewing-hours", dependencies=router_dep, summary="Barb viewing time in hours (daily, weekly, by broadcaster)")
def viewing_hours(request: Request, response: Response, period_type: PERIOD | None = None) -> dict:
    response.headers["Cache-Control"] = CACHE
    ext = _svc(request).ext
    return barb_weekly.viewing_hours(ext, barb_weekly.resolve_type(ext, period_type))


@router.get("/population", dependencies=router_dep, summary="ONS population and the Barb measured audience, kept separate")
def population(request: Request, response: Response) -> dict:
    """UK population (ONS) and Barb's audience universe are different populations. Reach % is always reported against the
    universe Barb itself published, never against the ONS total."""
    response.headers["Cache-Control"] = CACHE
    svc = _svc(request)
    svc.ensure_population()
    rows = svc.ext.population("K02000001")
    total = next((r for r in rows if r["age_group"] == "all"), None)
    aud = barb_weekly.audience(svc.ext, barb_weekly.resolve_type(svc.ext))
    pop = ({"available": True, "name": "United Kingdom", "total": total["value"], "year": total["year"],
            "reference_date": f"{total['year']}-06-30", "source": total["source"], "dataset": total["dataset"], "edition": total["edition"],
            "fetched_at": total["fetched_at"], "licence": "Open Government Licence v3.0",
            "source_url": "https://www.ons.gov.uk/peoplepopulationandcommunity/populationandmigration/populationestimates"}
           if total else {"available": False, "reason": "ONS population has not been loaded yet."})
    measured = None
    universe = None
    if aud["available"]:
        p, tr = aud["period"], aud["total_reach"]
        universe = {"label": p["universe"], "size": p["universe_size"], "basis": p["basis"]}
        measured = {"period": {"start": p["start"], "end": p["end"], "type": p["type"]}, "source": "Barb",
                    "reach_thousands": tr["thousands"] if tr else None, "reach_pct": tr["pct"] if tr else None,
                    "reach_pct_basis": "Share of the Barb universe above, as published or derived from it",
                    "channel": tr["channel"] if tr else None}
    return {"classification": "Official statistics, two separate populations", "population": pop, "audience_universe": universe,
            "measured_audience": measured,
            "comparison": {"comparable": False,
                           "note": "ONS counts everyone usually resident in the UK; Barb measures individuals in its own universe "
                                   "(for example UK TV households), which has a different definition and size. They are shown side by "
                                   "side but are not divided into each other."},
            "last_updated": {"population": pop.get("fetched_at"), "audience": aud.get("last_updated")}}


@router.get("/youtube/live", dependencies=router_dep, summary="Live status and concurrent viewers on UK news YouTube channels")
def youtube_live(request: Request, response: Response) -> dict:
    svc = _svc(request)
    svc.youtube.ensure_polled()
    # Only a settled, successful result may be cached; "checking" and failure states must never be frozen at the edge.
    response.headers["Cache-Control"] = "public, max-age=15, s-maxage=15" if svc.youtube.is_settled() else "no-store"
    out = svc.youtube.live()
    out["provider"] = next(p for p in svc.provider_status()["providers"] if p["id"] == "youtube-live")
    return out


@router.get("/sources/status", dependencies=router_dep, summary="Freshness and health of every upstream data source")
def sources_status(request: Request, response: Response) -> dict:
    response.headers["Cache-Control"] = "no-store"
    svc = _svc(request)
    now = utcnow()
    providers = svc.provider_status()["providers"]
    barb = barb_weekly.audience(svc.ext, barb_weekly.resolve_type(svc.ext))
    sources = []
    for p in providers:
        if p["id"] == "barb":
            p = {**p, "state": "connected" if barb["available"] else p["state"],
                 "message": ("Barb weekly summary imported." if barb["available"] else
                             "No Barb weekly summary imported yet (no public API; authorised CSV import).")}
        sources.append({"id": p["id"], "name": p["name"], "state": p["state"], "state_label": p.get("state_label"),
                        "severity": p.get("severity"), "message": p["message"], "last_attempt_at": p.get("last_attempt_at"),
                        "last_success_at": p.get("last_success_at"), "age_seconds": p.get("age_seconds"),
                        "refresh_frequency": p["refresh_frequency"], "classification": p["classification"]})
    if barb["available"] and not any(s["id"] == "barb" for s in sources):
        sources.append({"id": "barb", "name": "Barb weekly viewing summary", "state": "connected", "message": "Imported",
                        "last_success_at": barb["last_updated"], "refresh_frequency": "Weekly (authorised import)",
                        "classification": barb["classification"]})
    log(logger, logging.INFO, "sources_status", sources=len(sources))
    return {"generated_at": iso(now), "sources": sources, "upstream": svc.status().get("upstream"),
            "barb": {"imported": barb["available"], "last_updated": barb.get("last_updated"),
                     "latest_period": barb["period"]["end"] if barb.get("period") else None,
                     "source_url": barb_weekly.SOURCE_URL}}


@router.post("/audience/import", summary="Import the Barb weekly viewing summary CSV (admin only)")
async def import_barb(request: Request,
                      period_type: PERIOD = Query(...), period_start: date = Query(..., description="Monday the period starts"),
                      basis: str = Query(..., min_length=3, max_length=120, description="e.g. 'C7 TV Set (As Broadcast)'"),
                      universe: str = Query(..., min_length=3, max_length=120, description="e.g. 'UK TV Households'"),
                      reach_unit: Literal["thousands", "percent", "people"] = Query(...),
                      minutes_basis: Literal["per_person", "per_viewer"] = Query(...),
                      universe_size: int | None = Query(None, gt=0, le=10_000_000_000)) -> dict:
    require(request, _svc(request).settings, "admin")
    body = await request.body()
    if len(body) > 2_000_000:
        raise HTTPException(413, "CSV too large (max 2 MB)")
    try:
        result = barb_weekly.import_summary(_svc(request).ext, body.decode("utf-8-sig"), period_type=period_type,
                                            period_start=period_start, basis=basis, universe=universe, reach_unit=reach_unit,
                                            minutes_basis=minutes_basis, universe_size=universe_size)
    except (barb_weekly.BarbImportError, UnicodeDecodeError) as exc:
        raise HTTPException(422, str(exc)) from None
    log(logger, logging.INFO, "barb_import", period_type=period_type, imported=result["imported"])
    return result
