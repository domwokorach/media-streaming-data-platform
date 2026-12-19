"""Pydantic models: validated TVmaze source payloads and the normalised internal record.

Source models tolerate unknown fields (TVmaze may add them) but require what we depend on.
Missing optional values stay None; nothing is invented.
"""
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class _Src(BaseModel):
    model_config = ConfigDict(extra="ignore")


class Country(_Src):
    name: str | None = None
    code: str | None = None
    timezone: str | None = None


class Channel(_Src):
    id: int | None = None
    name: str
    country: Country | None = None
    officialSite: str | None = None


class Rating(_Src):
    average: float | None = None


class Image(_Src):
    medium: str | None = None
    original: str | None = None


class Externals(_Src):
    tvrage: int | None = None
    thetvdb: int | None = None
    imdb: str | None = None


class Show(_Src):
    id: int
    name: str
    url: str | None = None
    type: str | None = None
    language: str | None = None
    genres: list[str] = Field(default_factory=list)
    status: str | None = None
    runtime: int | None = None
    averageRuntime: int | None = None
    premiered: str | None = None
    ended: str | None = None
    officialSite: str | None = None
    externals: Externals | None = None
    rating: Rating | None = None
    network: Channel | None = None
    webChannel: Channel | None = None
    image: Image | None = None
    summary: str | None = None
    updated: int | None = None


class Episode(_Src):
    id: int
    name: str | None = None
    url: str | None = None
    season: int | None = None
    number: int | None = None
    airdate: str | None = None
    airtime: str | None = None
    airstamp: str | None = None
    runtime: int | None = None
    image: Image | None = None
    summary: str | None = None
    show: Show | None = None
    embedded: dict[str, Any] | None = Field(default=None, alias="_embedded")


class ScheduleResult(BaseModel):
    """Validated schedule slice: episodes plus the shows they belong to."""
    episodes: list[Episode]
    rejected: int = 0
