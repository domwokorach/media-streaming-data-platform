"""Endpoint coverage: the single list behind /api/v1/tvmaze/endpoints and docs/TVMAZE_COVERAGE.md.

``status`` is one of implemented | deferred | unavailable. ``tests`` names the test module that exercises the endpoint;
tests/test_tvmaze_coverage.py fails if a listed endpoint has no route or an unknown test file, so the report cannot drift.
"""
P = "/api/v1/tvmaze"
T_CAT, T_SYNC, T_API = "tests/test_tvmaze_catalogue.py", "tests/test_tvmaze_sync.py", "tests/test_tvmaze_api.py"


def _e(route, tests=T_API, status="implemented", notes=""):
    return {"route": route, "tests": tests, "status": status, "notes": notes}


COVERAGE = {
    "search_shows": _e(f"GET {P}/search?type=shows", T_CAT, notes="Autocomplete uses the same route (debounced client side)."),
    "singlesearch": _e(f"GET {P}/search/resolve", T_CAT, notes="TVmaze's guess is returned unverified; resolution needs exactly one exact-title match."),
    "lookup": _e(f"GET {P}/lookup", T_CAT, notes="TVRage is a legacy id. Upstream answers with a same-host HTTPS 301."),
    "search_people": _e(f"GET {P}/search?type=people", T_CAT),
    "schedule": _e(f"GET {P}/schedule/tv", T_CAT, notes="Ingested daily by the existing pipeline; coverage per date is tracked."),
    "schedule_web": _e(f"GET {P}/schedule/streaming?scope=uk|global|all", T_CAT, notes="Global services are never reported as UK availability."),
    "schedule_full": _e(f"GET {P}/schedule/full", T_SYNC, notes="Paged and filtered server-side; POST /sync/full-schedule stores UK-relevant entries."),
    "show_index": _e(f"GET {P}/shows?page=", T_SYNC, notes="Slimmed; POST /sync/index ingests a few pages per run with a resumable cursor."),
    "show": _e(f"GET {P}/shows/{{id}}?embed=", T_CAT, notes="Embeds validated; embedded lists capped at 600 items."),
    "show_episodes": _e(f"GET {P}/shows/{{id}}/episodes?specials=1", T_CAT),
    "show_alternatelists": _e(f"GET {P}/shows/{{id}}/alternatelists", T_API, notes="On demand; not persisted."),
    "alternatelist": _e(f"GET {P}/alternatelists/{{id}}", T_API, notes="On demand; not persisted."),
    "alternateepisodes": _e(f"GET {P}/alternatelists/{{id}}/alternateepisodes", T_API, notes="On demand; embed=episodes supported."),
    "episodebynumber": _e(f"GET {P}/shows/{{id}}/episodebynumber", T_CAT),
    "episodesbydate": _e(f"GET {P}/shows/{{id}}/episodesbydate", T_API, notes="A 404 from TVmaze (nothing airs that day) is returned as an empty list."),
    "show_seasons": _e(f"GET {P}/shows/{{id}}/seasons", T_CAT),
    "season_episodes": _e(f"GET {P}/seasons/{{id}}/episodes", T_API, notes="Returned on demand; the show's own episode list is what is persisted."),
    "show_cast": _e(f"GET {P}/shows/{{id}}/cast", T_CAT),
    "show_crew": _e(f"GET {P}/shows/{{id}}/crew", T_CAT),
    "show_akas": _e(f"GET {P}/shows/{{id}}/akas", T_CAT),
    "show_images": _e(f"GET {P}/shows/{{id}}/images", T_CAT),
    "episode": _e(f"GET {P}/episodes/{{id}}?embed=", T_CAT),
    "guestcast": _e(f"GET {P}/episodes/{{id}}/guestcast", T_CAT),
    "guestcrew": _e(f"GET {P}/episodes/{{id}}/guestcrew", T_CAT),
    "person": _e(f"GET {P}/people/{{id}}?embed=", T_CAT),
    "castcredits": _e(f"GET {P}/people/{{id}}/castcredits", T_CAT),
    "crewcredits": _e(f"GET {P}/people/{{id}}/crewcredits", T_CAT),
    "guestcastcredits": _e(f"GET {P}/people/{{id}}/guestcastcredits", T_CAT),
    "people_index": _e(f"GET {P}/people?page=", T_SYNC, notes="Slimmed; POST /sync/index?resource=people ingests resumably."),
    "updates_shows": _e(f"GET {P}/updates/{{resource}}?since=", T_SYNC, notes="POST /sync/updates compares timestamps and refreshes only held, changed shows."),
    "updates_people": _e(f"GET {P}/updates/{{resource}}?since=", T_SYNC),
}
DEFERRED = [
    {"feature": "Character resources (/characters/:id)", "status": "deferred", "reason": "Not in the requested scope; character data arrives embedded in credits."},
    {"feature": "Show/person image galleries for people (/people/:id/images)", "status": "deferred", "reason": "Not part of the requested endpoint list."},
    {"feature": "TVmaze Enterprise API", "status": "unavailable", "reason": "Optional commercial integration; no credentials are configured or invented."},
    {"feature": "BigQuery sync of catalogue entities", "status": "deferred", "reason": "Schedule facts and dimensions are already sunk; catalogue tables are SQLite-only until the warehouse schema is extended."},
]
