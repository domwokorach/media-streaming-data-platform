"""Audience-measurement provider architecture.

Every dataset is labelled with its source, measurement type, refresh frequency and data
classification. Only TVmaze is implemented, and it carries NO viewing figures: its rating is a
community score. Other providers are declared but disabled until credentials, a licence and an
implementation exist. Nothing here fabricates, estimates or simulates audience numbers.
"""
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass

from .config import Settings


@dataclass(frozen=True)
class DatasetDescriptor:
    id: str
    provider: str
    name: str
    measurement_type: str
    refresh_frequency: str
    classification: str
    status: str  # active | disabled | enabled_not_implemented
    provides_viewing_figures: bool
    licence: str
    attribution: str
    notes: str

    def as_dict(self) -> dict:
        return asdict(self)


class AudienceProvider(ABC):
    """Contract for an audience data source. Implementations must return real source data only."""

    @abstractmethod
    def descriptors(self) -> list[DatasetDescriptor]: ...

    def fetch(self) -> list[dict]:
        """Return source records. Default: none (provider not implemented)."""
        return []


class TVmazeProvider(AudienceProvider):
    def __init__(self, enabled: bool):
        self.enabled = enabled

    def descriptors(self) -> list[DatasetDescriptor]:
        return [DatasetDescriptor(
            id="tvmaze-rating", provider="TVmaze", name="Programme rating (community score, 0-10)",
            measurement_type="Community rating - NOT audience viewing figures",
            refresh_frequency="Hourly (scheduled ingestion)", classification="Public metadata (open API)",
            status="active" if self.enabled else "disabled", provides_viewing_figures=False,
            licence="CC BY-SA 4.0 (TVmaze data licence; see https://www.tvmaze.com/api#licensing)",
            attribution="Data provided by TVmaze.com",
            notes="TVmaze supplies schedules and metadata. It does not provide audience counts.")]


class _Planned(AudienceProvider):
    ID = NAME = PROVIDER = MEASURE = FREQ = CLASS = LICENCE = ATTR = NOTES = ""

    FIGURES = True
    ON_STATUS = "enabled_not_implemented"

    def __init__(self, enabled: bool):
        self.enabled = enabled

    def descriptors(self) -> list[DatasetDescriptor]:
        return [DatasetDescriptor(
            id=self.ID, provider=self.PROVIDER, name=self.NAME, measurement_type=self.MEASURE,
            refresh_frequency=self.FREQ, classification=self.CLASS,
            status=self.ON_STATUS if self.enabled else "disabled",
            provides_viewing_figures=self.FIGURES, licence=self.LICENCE, attribution=self.ATTR, notes=self.NOTES)]


class BARBPublicProvider(_Planned):
    ON_STATUS = "enabled_import_only"
    ID, PROVIDER = "barb-public", "BARB"
    NAME = "BARB public viewing datasets (weekly top programmes)"
    MEASURE = "Panel-based measured viewing (official UK industry currency, published weekly)"
    FREQ, CLASS = "Weekly (published by BARB)", "Official published statistics"
    LICENCE = "BARB terms of use apply; review before redistributing"
    ATTR = "Source: BARB"
    NOTES = ("Import-only: an administrator can load BARB public figures as CSV (POST /api/v1/ingestion/audience/import). "
             "No automatic scraping. Weekly published data is not real-time.")


class BARBLicensedProvider(_Planned):
    ID, PROVIDER = "barb-licensed-api", "BARB"
    NAME = "BARB licensed API"
    MEASURE = "Panel-based measured viewing (official UK industry currency)"
    FREQ, CLASS = "Per BARB licence (typically daily)", "Licensed commercial data - restricted"
    LICENCE = "Requires a commercial BARB licence; do not expose raw data publicly without permission"
    ATTR = "Source: BARB (licensed)"
    NOTES = "Not implemented. Requires credentials held in a secrets manager."


class YouTubeProvider(_Planned):
    FIGURES, ON_STATUS = False, "active"
    ID, PROVIDER = "youtube-data-api", "YouTube"
    NAME = "YouTube Data API (video view counts)"
    MEASURE = "Platform-reported video views (not UK TV audience measurement)"
    FREQ, CLASS = "On demand, subject to API quota", "Public platform statistics"
    LICENCE = "YouTube API Services Terms of Service"
    ATTR = "Source: YouTube Data API"
    NOTES = "Implemented for configured video IDs (YOUTUBE_VIDEO_IDS) when YOUTUBE_API_KEY is set. Platform-reported views, not UK TV audience."


class NetflixTop10Provider(_Planned):
    FIGURES, ON_STATUS = False, "active"
    ID, PROVIDER = "netflix-top10", "Netflix"
    NAME = "Netflix Top 10 datasets"
    MEASURE = "Platform-published weekly view rankings (not UK TV audience measurement)"
    FREQ, CLASS = "Weekly (published by Netflix)", "Publicly published statistics"
    LICENCE = "Netflix published-data terms apply; review before redistributing"
    ATTR = "Source: Netflix Top 10"
    NOTES = "Implemented (UK weekly rankings TSV). Rankings are NOT viewer counts."


class ONSPopulationProvider(AudienceProvider):
    """Official population denominators (not an audience source)."""

    def descriptors(self) -> list[DatasetDescriptor]:
        return [DatasetDescriptor(
            id="ons-population", provider="Office for National Statistics",
            name="Mid-year population estimates by nation and age", measurement_type="Official population estimates",
            refresh_frequency="Annual (ONS release)", classification="Official population statistics", status="active",
            provides_viewing_figures=False, licence="Open Government Licence v3.0",
            attribution="Source: Office for National Statistics. Contains public sector information licensed under the OGL v3.0",
            notes="Used as a denominator only when the audience source uses the same nation and age bands.")]


def registry(settings: Settings) -> list[AudienceProvider]:
    return [TVmazeProvider(settings.tvmaze_enabled), ONSPopulationProvider(), BARBPublicProvider(settings.barb_enabled),
            BARBLicensedProvider(settings.barb_enabled), YouTubeProvider(settings.youtube_enabled),
            NetflixTop10Provider(settings.netflix_enabled)]


def datasets(settings: Settings) -> list[dict]:
    return [d.as_dict() for p in registry(settings) for d in p.descriptors()]
