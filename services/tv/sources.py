"""External data adapters: ONS population, Netflix Top 10, YouTube Data API, BARB CSV import.

Every adapter returns rows labelled with source and classification. None of them estimate values.
"""
import csv
import io
import logging
import urllib.request
from collections.abc import Callable, Iterable
from dataclasses import replace

from pydantic import BaseModel, ConfigDict, ValidationError, field_validator

from .client import NotFound, TVmazeClient, UpstreamError
from .config import Settings
from .logging_setup import log
from .store_ext import AGE_BANDS, MEASURES, PERIODS
from .timeutil import iso, utcnow

logger = logging.getLogger("tv.sources")
ONS_API = "https://api.beta.ons.gov.uk/v1"
ONS_DATASET = "mid-year-pop-est"
ONS_EDITION = "mid-2021-april-2022-geography"  # the edition that covers all four UK nations
ONS_GEOGRAPHIES = {"E92000001": "England", "S92000003": "Scotland", "W92000004": "Wales",
                   "N92000002": "Northern Ireland", "K02000001": "United Kingdom"}
NETFLIX_TSV = "https://www.netflix.com/tudum/top10/data/all-weeks-countries.tsv"
YOUTUBE_API = "https://www.googleapis.com"
ALLOWED_AUDIENCE_CLASSES = {"Official audience measurement", "Historical viewing data"}


def other_client(settings: Settings, base: str, transport=None, **kw) -> TVmazeClient:
    """Reuse the retrying, throttled HTTP client for another JSON API host."""
    args = {"transport": transport} if transport else {}
    return TVmazeClient(replace(settings, tvmaze_url=base), **args, **kw)


# --- ONS population ---------------------------------------------------------------------
def age_band(age_id: str) -> str | None:
    """Map an ONS single-year age code to a BARB-compatible band ('total' and 0-3 are handled elsewhere)."""
    if age_id.endswith("+"):
        return "65+"
    if not age_id.isdigit():
        return None
    a = int(age_id)
    for band, lo, hi in (("4-15", 4, 15), ("16-24", 16, 24), ("25-34", 25, 34), ("35-44", 35, 44),
                         ("45-54", 45, 54), ("55-64", 55, 64)):
        if lo <= a <= hi:
            return band
    return "65+" if a >= 65 else None


def fetch_population(client: TVmazeClient, edition: str = ONS_EDITION) -> list[dict]:
    """Official ONS mid-year estimates for the four nations and the UK, aggregated to BARB age bands."""
    base = f"/datasets/{ONS_DATASET}/editions/{edition}"
    edition_meta = client.get(base)
    version = edition_meta["links"]["latest_version"]["id"]
    vpath = f"{base}/versions/{version}"
    years = [int(i["label"]) for i in client.get(f"{vpath}/dimensions/time/options")["items"] if i["label"].isdigit()]
    if not years:
        raise UpstreamError("ONS dataset has no reference years")
    year = max(years)
    now = iso(utcnow())
    rows = []
    for code, name in ONS_GEOGRAPHIES.items():
        data = client.get(f"{vpath}/observations", time=year, geography=code, sex="all", age="*")
        bands: dict[str, int] = {}
        total = None
        for obs in data.get("observations", []):
            age = obs["dimensions"]["Age"]["id"]
            value = int(float(obs["observation"]))
            if age == "total":
                total = value
            elif (band := age_band(age)):
                bands[band] = bands.get(band, 0) + value
        if total is None:
            raise UpstreamError(f"ONS total missing for {code}")
        for band, value in {"all": total, **bands}.items():
            rows.append({"geography_code": code, "geography": name, "age_group": band, "year": year, "value": value,
                         "source": "Office for National Statistics", "dataset": ONS_DATASET, "edition": edition,
                         "fetched_at": now})
    return rows


# --- Netflix Top 10 ------------------------------------------------------------------------
def _open_lines(url: str) -> Iterable[str]:
    if not url.startswith("https://"):
        raise OSError("refusing non-HTTPS URL")
    req = urllib.request.Request(url, headers={"User-Agent": "media-streaming-data-platform"})
    with urllib.request.urlopen(req, timeout=120) as resp:  # noqa: S310  # nosec B310 - https enforced above
        for raw in resp:
            yield raw.decode("utf-8", "replace")


def fetch_netflix_uk(open_lines: Callable[[str], Iterable[str]] = _open_lines, weeks: int = 4) -> list[dict]:
    """Published UK weekly Top 10 rankings. These are rankings, NOT viewer counts."""
    lines = iter(open_lines(NETFLIX_TSV))
    header = next(lines).rstrip("\n").split("\t")
    idx = {name: i for i, name in enumerate(header)}
    need = {"country_iso2", "week", "category", "weekly_rank", "show_title"}
    if not need <= set(idx):
        raise UpstreamError("unexpected Netflix Top 10 file format")
    rows = []
    for line in lines:
        parts = line.rstrip("\n").split("\t")
        if len(parts) < len(header) or parts[idx["country_iso2"]] != "GB":
            continue
        rows.append(parts)
    recent = sorted({p[idx["week"]] for p in rows}, reverse=True)[:weeks]
    now = iso(utcnow())
    out = []
    for p in rows:
        if p[idx["week"]] not in recent:
            continue
        season = p[idx.get("season_title", 0)] if "season_title" in idx else None
        cum = p[idx["cumulative_weeks_in_top_10"]] if "cumulative_weeks_in_top_10" in idx else None
        out.append({"week": p[idx["week"]], "country": "GB", "category": p[idx["category"]],
                    "rank": int(p[idx["weekly_rank"]]), "title": p[idx["show_title"]],
                    "season_title": None if season in (None, "N/A", "") else season,
                    "weeks_in_top10": int(cum) if cum and cum.isdigit() else None,
                    "source": "Netflix Top 10", "ingested_at": now})
    return out


# --- YouTube ------------------------------------------------------------------------------
def fetch_youtube(client: TVmazeClient, api_key: str, video_ids: list[str]) -> list[dict]:
    """Platform-reported video views and concurrent livestream viewers for configured video IDs."""
    if not api_key or not video_ids:
        return []
    today = utcnow().date().isoformat()
    out = []
    for i in range(0, len(video_ids), 50):
        data = client.get("/youtube/v3/videos", part="snippet,statistics,liveStreamingDetails",
                          id=",".join(video_ids[i:i + 50]), key=api_key)
        for item in data.get("items", []):
            snippet, stats = item.get("snippet", {}), item.get("statistics", {})
            live = item.get("liveStreamingDetails", {})
            base = {"obs_date": today, "period_type": "day", "channel": snippet.get("channelTitle", ""),
                    "programme": snippet.get("title", "")[:200], "source": "YouTube Data API",
                    "classification": "Streaming popularity rankings"}
            if stats.get("viewCount", "").isdigit():
                out.append({**base, "measure": "video_views", "value": float(stats["viewCount"]), "unit": "views",
                            "measurement_type": "Cumulative platform-reported views (not UK TV audience)"})
            if live.get("concurrentViewers", "").isdigit():
                out.append({**base, "measure": "concurrent_viewers", "value": float(live["concurrentViewers"]),
                            "unit": "viewers", "measurement_type": "Concurrent livestream viewers (platform-reported)"})
    return out


# --- BARB CSV import (public datasets or licensed extracts) -------------------------------------
class AudienceRow(BaseModel):
    model_config = ConfigDict(extra="ignore")
    date: str
    period_type: str = "day"
    channel: str = ""
    programme: str = ""
    region: str = ""
    age_group: str = ""
    measure: str
    value: float
    unit: str | None = None

    @field_validator("date")
    @classmethod
    def _date(cls, v: str) -> str:
        from datetime import datetime
        datetime.strptime(v, "%Y-%m-%d")
        return v

    @field_validator("measure")
    @classmethod
    def _measure(cls, v: str) -> str:
        if v not in MEASURES:
            raise ValueError("unknown measure")
        return v

    @field_validator("period_type")
    @classmethod
    def _period(cls, v: str) -> str:
        if v not in PERIODS:
            raise ValueError("unknown period_type")
        return v

    @field_validator("value")
    @classmethod
    def _value(cls, v: float) -> float:
        if v < 0 or v != v:
            raise ValueError("value must be a non-negative number")
        return v

    @field_validator("age_group")
    @classmethod
    def _age(cls, v: str) -> str:
        if v and v not in AGE_BANDS:
            raise ValueError("age_group must be one of " + ", ".join(AGE_BANDS))
        return v


def parse_audience_csv(text: str, source: str, classification: str, measurement_type: str,
                       max_rows: int = 50_000) -> tuple[list[dict], int]:
    """Validate a CSV of real audience measurements. Returns (rows, rejected). Never invents values."""
    if classification not in ALLOWED_AUDIENCE_CLASSES:
        raise ValueError("classification must be one of: " + "; ".join(sorted(ALLOWED_AUDIENCE_CLASSES)))
    if not source.strip():
        raise ValueError("source is required")
    rows, rejected = [], 0
    for n, rec in enumerate(csv.DictReader(io.StringIO(text))):
        if n >= max_rows:
            raise ValueError(f"too many rows (max {max_rows})")
        try:
            r = AudienceRow.model_validate({k: (v or "").strip() for k, v in rec.items() if k})
        except ValidationError:
            rejected += 1
            continue
        rows.append({"obs_date": r.date, "period_type": r.period_type, "channel": r.channel, "programme": r.programme,
                     "region": r.region, "age_group": r.age_group, "measure": r.measure, "value": r.value,
                     "unit": r.unit, "source": source.strip(), "measurement_type": measurement_type,
                     "classification": classification})
    log(logger, logging.INFO, "audience_csv_parsed", rows=len(rows), rejected=rejected, source=source)
    return rows, rejected


__all__ = ["NotFound", "fetch_population", "fetch_netflix_uk", "fetch_youtube", "parse_audience_csv", "other_client"]
