"""The five Ofcom datasets: where they live, their expected schema and how to attribute them."""
from dataclasses import dataclass

PUBLISHER = "Ofcom"
LICENCE_NOTE = ("Contains data published by Ofcom. The dataset files do not state a licence: confirm Ofcom's terms of use before "
                "redistributing them.")
NOT_AUDIENCE = ("Ofcom industry statistics (revenue, spend, output hours, telecoms). These are not audience viewing figures and "
                "are never combined with Barb or YouTube audience metrics.")


@dataclass(frozen=True)
class ColumnSpec:
    name: str
    kind: str = "text"            # text | int | number (numbers may carry thousands separators)
    required: bool = True


@dataclass(frozen=True)
class DatasetSpec:
    id: str
    key: str                      # object key at the bucket root
    format: str                   # csv | xlsx
    sector: str                   # tv | radio | psb | telecoms
    title: str
    description: str
    columns: tuple[ColumnSpec, ...]
    expected_rows: tuple[int, int]    # plausible (min, max) data rows; outside it a warning is raised, not an error
    source_text: str                  # what the file itself says about its source
    period_basis: str
    unit_note: str = ""

    @property
    def required(self) -> tuple[str, ...]:
        return tuple(c.name for c in self.columns if c.required)


def _cols(*pairs: tuple[str, str]) -> tuple[ColumnSpec, ...]:
    return tuple(ColumnSpec(n, k) for n, k in pairs)


DATASETS: tuple[DatasetSpec, ...] = (
    DatasetSpec(
        id="tv-industry", key="tv-industry-revenue-output-spend.csv", format="csv", sector="tv",
        title="TV industry revenue, output and spend",
        description="Commercial broadcast TV and VoD revenues, programme spend and multichannel output hours by year.",
        columns=_cols(("Year", "int"), ("Metric", "text"), ("Chart", "text"), ("Channel type", "text"), ("Breakdown", "text"),
                      ("Nominal value", "number"), ("Value", "number"), ("Units", "text"), ("Source notes", "text")),
        expected_rows=(300, 5_000), source_text="Ofcom/broadcasters (see each row's source note)",
        period_basis="Year as published by Ofcom",
        unit_note="Value is CPI-adjusted (revenues at 2025 prices, spend at 2024 prices, as each row's source note states); "
                  "Nominal value is the unadjusted figure and is blank for output hours."),
    DatasetSpec(
        id="commercial-radio", key="commercial-radio-revenue-spend-stats-calendar.csv", format="csv", sector="radio",
        title="Commercial radio revenue",
        description="UK commercial radio revenue by segment and calendar year.",
        columns=_cols(("Year", "int"), ("Segment", "text"), ("Nominal", "number")),
        expected_rows=(30, 500), source_text="Ofcom",
        period_basis="Calendar year (per the file name)",
        unit_note="The file labels values 'Nominal' without a unit; they are read as £ million (inferred, e.g. Total commercial 674)."),
    DatasetSpec(
        id="psb-hours-spend", key="psb-hours-spend-for-website.csv", format="csv", sector="psb",
        title="PSB hours of output and spend",
        description="Public service broadcaster output hours and spend by channel, genre and sub-genre, and by time of day.",
        columns=_cols(("Legend", "text"), ("Year", "int"), ("First-run or total", "text"), ("Time of day", "text"),
                      ("Value", "number"), ("Category", "text"), ("Chart", "text"), ("Source", "text")),
        expected_rows=(100_000, 2_000_000), source_text="Ofcom/broadcasters",
        period_basis="Year as published by Ofcom",
        unit_note="Hours for 'Hours' rows. Spend rows have no unit in the file; they are read as £ thousand (inferred: 2023 total "
                  "PSB spend sums to 2,985,464). The price basis is not stated (the file contains the unresolved text 'Nominal-CPI text')."),
    DatasetSpec(
        id="psb-spend-by-source", key="psb-spend-by-source.xlsx", format="xlsx", sector="psb",
        title="PSB first-run origination spend by source",
        description="PSB investment in first-run originations: direct, third-party, external commissions and in-house.",
        columns=_cols(("Year", "int"), ("Chart title", "text"), ("Type", "text"), ("Value Type", "text"), ("Value", "number"),
                      ("Source", "text")),
        expected_rows=(30, 1_000), source_text="Ofcom/broadcasters",
        period_basis="Year as published by Ofcom",
        unit_note="Nominal terms (stated in the file). Values are whole pounds (inferred from magnitude)."),
    DatasetSpec(
        id="telecoms", key="telecoms-data.xlsx", format="xlsx", sector="telecoms",
        title="UK telecoms",
        description="Fixed and mobile telecoms revenues, connections, usage, household spend, take-up and satisfaction.",
        columns=_cols(("Title", "text"), ("Legend", "text"), ("Breakdown", "text"), ("Units", "text"), ("Sector", "text"),
                      ("Metric", "text"), ("Source", "text"), ("Notes", "text")),
        expected_rows=(50, 2_000), source_text="Ofcom / operators (see each row's source)",
        period_basis="Year as published by Ofcom (survey rows carry a category instead of a year)",
        unit_note="Each row states its own unit. Revenue figures are CPI adjusted (2025 prices) where the row's note says so."),
)
BY_ID = {d.id: d for d in DATASETS}
