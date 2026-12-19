"""Small, versioned extract of public aggregate UK viewing statistics.

Source: Barb as-viewed, published by Ofcom in Media Nations 2026, figures 11 and 21.
This is a manually verified report snapshot, not an upstream API connection.
"""
from fastapi import APIRouter, Query, Response

router = APIRouter(prefix="/audience", tags=["audience"])
REPORT_URL = (
    "https://www.ofcom.org.uk/media-use-and-attitudes/media-habits-adults/media-nations-2026"
)
PDF_URL = (
    "https://www.ofcom.org.uk/siteassets/resources/documents/research-and-data/"
    "multi-sector/media-nations/2026/media-nations-2026-uk-report.pdf"
)
YEARS = (2022, 2023, 2024, 2025)

# Each pair is (linear minutes, BVoD minutes); source figure 21, in year order.
BROADCASTERS = {
    "BBC": ((46, 8), (40, 9), (40, 11), (34, 12)),
    "ITV": ((33, 2), (30, 4), (27, 5), (24, 5)),
    "Channel 4": ((15, 2), (13, 3), (13, 3), (11, 3)),
    "Channel 5": ((11, 1), (10, 1), (9, 1), (8, 1)),
    "Sky": ((13, 2), (13, 3), (11, 4), (11, 4)),
    "Others": ((28, 1), (28, 2), (25, 2), (23, 2)),
}

# Figure 11; rounded minutes published for 2025, not derived from the broadcaster table.
CATEGORIES_2025 = (
    ("Live TV", 90),
    ("Recorded playback", 21),
    ("Broadcaster on-demand (BVoD)", 28),
    ("Subscription / ad-funded streaming", 42),
    ("Video-sharing platforms", 51),
    ("Other TV set use", 31),
)


@router.get("/reported", summary="Reported UK viewing time (annual Ofcom / Barb data)")
def reported_viewing(
    response: Response, year: int = Query(2025, ge=2022, le=2025)
) -> dict:
    # Honour the parent API's access policy and avoid sharing authenticated responses.
    response.headers["Cache-Control"] = "no-store"
    index = YEARS.index(year)
    return {
        "source": {
            "measurement_provider": "Barb",
            "publisher": "Ofcom",
            "report": "Media Nations 2026: UK report",
            "published_date": "2026-07-29",
            "url": REPORT_URL,
            "figures": {"broadcasters": PDF_URL + "#page=26", "categories": PDF_URL + "#page=19"},
        },
        "classification": "official_published_statistics",
        "is_live": False,
        "is_synthetic": False,
        "update_method": "manual_report_snapshot",
        "available_years": list(YEARS),
        "period": {"start": f"{year}-01-01", "end": f"{year}-12-31", "year": year},
        "geography": "United Kingdom",
        "population": "All individuals aged 4+",
        "unit": "average daily minutes per person",
        "scope": "In-home viewing on TV sets and other devices using home broadband",
        "notes": [
            "Linear includes live and recorded broadcast viewing; BVoD is broadcaster on-demand.",
            "Sky BVoD includes NOW because these services cannot be separated in the source.",
            "Values are rounded as reported; do not interpret minutes as viewers or sum "
            "individual rounded broadcaster entries to derive official UK-wide totals.",
            "Category data are supplied for 2025 only. Other years are unavailable in this extract.",
        ],
        "broadcasters": [
            {"name": name, "linear_minutes": values[index][0], "bvod_minutes": values[index][1]}
            for name, values in BROADCASTERS.items()
        ],
        "categories": (
            [{"name": name, "minutes": minutes} for name, minutes in CATEGORIES_2025]
            if year == 2025 else None
        ),
    }
