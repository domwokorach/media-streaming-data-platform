"""S3 ingestion status (Barb + Ofcom) and the operator-triggered Barb import. Mounted under /api/v1."""
import logging
from datetime import date

from fastapi import APIRouter, HTTPException, Query, Request, Response

from services.tv.logging_setup import log
from services.tv.security import require

from .barb_s3 import Rejected, inspect
from .datasets import DATASETS
from .s3 import OfcomSourceError

logger = logging.getLogger("ofcom.barb_api")
router = APIRouter(prefix="/ingestion/s3", tags=["ingestion"])


@router.get("/status", summary="Status of every S3 source: Barb import and the five Ofcom datasets")
def s3_status(request: Request, response: Response) -> dict:
    response.headers["Cache-Control"] = "no-store"
    ofcom, barb = request.app.state.ofcom, request.app.state.barb_s3
    return {"region": ofcom.settings.region, "access": "iam-role" if not ofcom.settings.profile else "named-profile",
            "private_bucket": True, "check_interval_seconds": ofcom.settings.check_interval,
            "sources": [barb.status(), *[{**ofcom.summary(d), "kind": "industry-statistics"} for d in DATASETS]],
            "notice": "Barb figures are historical reporting periods imported from files, never real-time. Ofcom figures are annual industry statistics."}


@router.get("/barb/inspect", summary="Verify the Barb file's units, universe and definitions without importing (operator)")
def barb_inspect(request: Request) -> dict:
    require(request, request.app.state.tv.settings, "operator")
    barb = request.app.state.barb_s3
    try:
        data = barb.source.read_bytes(barb.settings.barb_object, 2_000_000)
        return inspect(data.decode("utf-8-sig"))
    except Rejected as exc:
        raise HTTPException(422, f"{exc.code}: {exc}") from None
    except OfcomSourceError as exc:
        raise HTTPException(503, f"S3 unavailable ({exc.code})") from None


@router.post("/barb/import", summary="Import the Barb CSV from S3 (operator). Reporting dates must be supplied")
def barb_import(request: Request, period_start: date | None = Query(None, description="Monday the reporting period starts; the file states none"),
                replace: bool = Query(False, description="Record a revision when a different file exists for the same period")) -> dict:
    principal = require(request, request.app.state.tv.settings, "operator")
    log(logger, logging.INFO, "barb_s3_import_requested", role=principal.role, via=principal.via, replace=replace)
    result = request.app.state.barb_s3.import_now(period_start, replace)
    if result["status"] in ("rejected", "conflict"):
        raise HTTPException(422 if result["status"] == "rejected" else 409, result["message"])
    if result["status"] == "source_unavailable":
        raise HTTPException(503, result["message"])
    return result
