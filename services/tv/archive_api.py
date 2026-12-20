"""Operator-only HTTP access to the S3 schedule archive, so hosts without AWS credentials (Vercel) can share it."""
import re
from datetime import date

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

from .security import _extract, _match, require

router = APIRouter(prefix="/ingestion/s3/schedule", tags=["ingestion"])
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
MAX_DAYS = 14


class Slice(BaseModel):
    model_config = {"extra": "forbid"}
    kind: str = Field(pattern=r"^[A-Za-z0-9_-]{1,16}$")
    country: str = Field(pattern=r"^[A-Za-z0-9_-]{1,16}$")
    schedule_date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    items: int = Field(ge=0)
    fetched_at: str = Field(max_length=40)
    payload: str = Field(max_length=2_000_000)


class Slices(BaseModel):
    slices: list[Slice] = Field(max_length=40)


def _authorise(request: Request) -> None:
    """The dedicated archive key opens only these routes; an operator or admin key also works."""
    settings = request.app.state.tv.settings
    if _match(_extract(request), settings.schedule_archive_key):
        return
    require(request, settings, "operator")


def _archive(request: Request):
    archive = request.app.state.tv.pipeline.archive
    if not hasattr(archive, "bucket"):          # only the host that owns the S3 role serves it; an HTTP client must not loop back
        raise HTTPException(503, "The S3 schedule archive is not configured on this host")
    return archive


@router.get("", summary="Archived schedule days in a window of at most 14 days (operator)")
def read(request: Request, response: Response, date_from: str, date_to: str) -> dict:
    _authorise(request)
    response.headers["Cache-Control"] = "no-store"
    if not (_DATE.match(date_from) and _DATE.match(date_to)):
        raise HTTPException(422, "dates must be YYYY-MM-DD")
    if not 0 <= (date.fromisoformat(date_to) - date.fromisoformat(date_from)).days < MAX_DAYS:
        raise HTTPException(422, f"window must be 1-{MAX_DAYS} days")
    return {"slices": _archive(request).read_schedule_slices(date_from, date_to)}


@router.post("", summary="Archive fetched schedule days (operator)")
def write(request: Request, body: Slices) -> dict:
    _authorise(request)
    return {"written": _archive(request).write_schedule_slices([s.model_dump() for s in body.slices])}
