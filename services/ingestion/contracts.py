"""Versioned event contract shared by ingestion and stream processing."""
from datetime import datetime, timezone
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ViewingEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schema_version: Literal[1] = 1
    event_id: UUID
    event_type: Literal["playback_started", "playback_ended", "playback_error", "ad_impression"]
    viewer_id: str = Field(min_length=1, max_length=100)
    programme_id: str = Field(min_length=1, max_length=100)
    device_type: Literal["smart_tv", "mobile", "web", "tablet"]
    region: str = Field(min_length=1, max_length=100)
    timestamp: datetime
    watch_seconds: int = Field(default=0, ge=0, le=86400)

    @field_validator("timestamp")
    @classmethod
    def utc_timestamp(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError("timestamp must include a timezone")
        return value.astimezone(timezone.utc)
