"""/api/v1/tvmaze/*: the TVmaze resource families as a validated, cached, read-only API.

Each route maps to exactly one allow-listed upstream endpoint (see ``catalogue.SPECS``); there is no generic pass-through.
Writes (sync) need an operator key. Errors are explicit: 422 invalid parameter, 404 unknown record, 429 upstream rate
limit (with Retry-After), 502 upstream failure, 503 integration disabled.
"""
import csv
import io
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse

from . import validate as v
from .catalogue import ATTRIBUTION, ENDPOINT_GROUPS, SPECS, RateLimited
from .client import NotFound, UpstreamError
from .security import require

router = APIRouter(prefix="/tvmaze", tags=["tvmaze"])
SHORT_CACHE = "public, max-age=60, s-maxage=300, stale-while-revalidate=600"


def _svc(request: Request):
    return request.app.state.tv


def _run(request: Request, response: Response, fn, *args, cache: str = SHORT_CACHE, **kwargs):
    """Call the catalogue and translate failures into meaningful HTTP states."""
    try:
        out = fn(*args, **kwargs)
    except v.ParamError as exc:
        raise HTTPException(422, str(exc)) from None
    except NotFound:
        raise HTTPException(404, "TVmaze has no record for this request") from None
    except RateLimited as exc:
        raise HTTPException(429, "TVmaze is rate limiting this service; try again shortly",
                            headers={"Retry-After": "10"}) from exc
    except UpstreamError as exc:
        code = 503 if exc.status == 503 and "disabled" in str(exc) else 502
        raise HTTPException(code, f"TVmaze unavailable: {exc}") from None
    meta = out.get("meta") if isinstance(out, dict) else None
    if isinstance(meta, dict) and meta.get("state") == "stale":
        response.headers["Warning"] = '110 - "Response is stale: TVmaze was unreachable"'
        response.headers["Cache-Control"] = "no-store"
    else:
        response.headers["Cache-Control"] = cache
    return out


def _cat(request: Request):
    return _svc(request).catalogue


def _embed(resource: str, value: str | None) -> list[str] | None:
    items = v.embeds(resource, value)
    return items or None


# -- search ----------------------------------------------------------------------------------------
@router.get("/search", summary="Search shows and people (/search/shows, /search/people)")
def search(request: Request, response: Response, q: str = Query(..., min_length=2, max_length=100),
           type: Literal["all", "shows", "people"] = "all", limit: int = Query(10, ge=1, le=25)) -> dict:
    return _run(request, response, _cat(request).search, q, type, limit)


@router.get("/search/resolve", summary="Resolve a show name to a verified TVmaze id (/singlesearch/shows + /search/shows)")
def resolve(request: Request, response: Response, q: str = Query(..., min_length=2, max_length=100)) -> dict:
    """Returns ``resolved`` with the match only when exactly one show carries that title; otherwise ``ambiguous`` with candidates."""
    return _run(request, response, _cat(request).resolve_show, q)


@router.get("/lookup", summary="Look a show up by IMDb, TheTVDB or (legacy) TVRage id (/lookup/shows)")
def lookup(request: Request, response: Response, imdb: str | None = Query(None, max_length=12),
           thetvdb: str | None = Query(None, max_length=10), tvrage: str | None = Query(None, max_length=10)) -> dict:
    return _run(request, response, _cat(request).lookup, imdb, thetvdb, tvrage)


# -- schedules ---------------------------------------------------------------------------------------
@router.get("/schedule/tv", summary="Linear TV schedule (/schedule?country=&date=)")
def schedule_tv(request: Request, response: Response, date: str = Query(..., pattern=r"^\d{4}-\d{2}-\d{2}$"),
                country: str | None = Query(None, max_length=2)) -> dict:
    return _run(request, response, _cat(request).schedule_tv, date, country)


@router.get("/schedule/streaming", summary="Streaming schedule (/schedule/web): UK, global or all")
def schedule_streaming(request: Request, response: Response, date: str = Query(..., pattern=r"^\d{4}-\d{2}-\d{2}$"),
                       scope: Literal["uk", "country", "global", "all"] = "uk", country: str | None = Query(None, max_length=2)) -> dict:
    """``global`` services (no country) are not confirmed as available in the UK."""
    return _run(request, response, _cat(request).schedule_streaming, date, scope, country)


@router.get("/schedule/full", summary="Upcoming schedule (/schedule/full), paged and filtered server-side")
def schedule_full(request: Request, response: Response, country: str | None = Query(None, max_length=2),
                  limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0, le=100000)) -> dict:
    def go():
        res = _cat(request).get("schedule_full")
        code = v.country_code(country) if country else None
        rows = []
        for e in res["data"]:
            show = (e.get("_embedded") or {}).get("show") or {}
            ch = show.get("network") or show.get("webChannel") or {}
            cc = (ch.get("country") or {}).get("code")
            if code and cc != code:
                continue
            rows.append({"episode_id": e.get("id"), "name": e.get("name"), "season": e.get("season"), "number": e.get("number"),
                         "airstamp": e.get("airstamp"), "show_id": show.get("id"), "show": show.get("name"),
                         "channel": ch.get("name"), "channel_kind": "network" if show.get("network") else "web" if ch else None,
                         "country": cc, "scope": "uk" if cc == "GB" else "global" if (show.get("webChannel") and not cc) else "other"})
        rows.sort(key=lambda r: r["airstamp"] or "")
        return {"data": {"items": rows[offset: offset + limit], "total": len(rows), "limit": limit, "offset": offset},
                "meta": {**res["meta"], "note": "The full schedule is cached upstream for 24 hours."}}
    return _run(request, response, go, cache="public, max-age=600, s-maxage=3600")


@router.get("/schedule/coverage", summary="Which schedule dates have actually been ingested")
def schedule_coverage(request: Request, response: Response, start: str = Query(..., pattern=r"^\d{4}-\d{2}-\d{2}$"),
                      end: str = Query(..., pattern=r"^\d{4}-\d{2}-\d{2}$")) -> dict:
    def go():
        s, e = v.iso_date(start, "start"), v.iso_date(end, "end")
        if e < s:
            raise v.ParamError("end must not be before start")
        return {"data": _svc(request).store.coverage(s, e, country=_svc(request).settings.country),
                "meta": {"note": "A day with no coverage has not been fetched. It does not mean nothing was broadcast."}}
    return _run(request, response, go, cache="no-store")


# -- shows -------------------------------------------------------------------------------------------
@router.get("/shows", summary="Paginated show index (/shows?page=), slimmed")
def show_index(request: Request, response: Response, page: int = Query(0, ge=0, le=100000)) -> dict:
    def go():
        res = _cat(request).get("show_index", page=v.page_number(page))
        items = [{"id": s.get("id"), "name": s.get("name"), "premiered": s.get("premiered"), "status": s.get("status"),
                  "type": s.get("type"), "language": s.get("language"), "genres": s.get("genres") or [],
                  "channel": (s.get("network") or s.get("webChannel") or {}).get("name"),
                  "rating": (s.get("rating") or {}).get("average"), "image": (s.get("image") or {}).get("medium"),
                  "updated": s.get("updated")} for s in res["data"] if isinstance(s, dict)]
        return {"data": {"items": items, "page": page, "page_size_max": 250, "has_more": len(items) >= 250},
                "meta": res["meta"]}
    return _run(request, response, go, cache="public, max-age=3600, s-maxage=86400")


@router.get("/shows/{show_id}", summary="Show information, optionally embedding related resources (/shows/:id?embed=)")
def show(request: Request, response: Response, show_id: int, embed: str | None = Query(
        None, description="Comma separated: episodes, seasons, cast, crew, akas, images, nextepisode, previousepisode")) -> dict:
    return _run(request, response, lambda: _cat(request).get("show", v.positive_id(show_id, "show id"), embed=_embed("show", embed)))


@router.get("/shows/{show_id}/page", summary="Everything the programme page needs, from one embedded request")
def show_page(request: Request, response: Response, show_id: int) -> dict:
    return _run(request, response, _cat(request).programme_page, show_id)


def _show_sub(name: str):
    def handler(request: Request, response: Response, show_id: int) -> dict:
        return _run(request, response, lambda: _cat(request).get(name, v.positive_id(show_id, "show id")))
    return handler


@router.get("/shows/{show_id}/episodes", summary="Episode list (/shows/:id/episodes[?specials=1])")
def show_episodes(request: Request, response: Response, show_id: int, specials: bool = False) -> dict:
    return _run(request, response, lambda: _cat(request).get("show_episodes", v.positive_id(show_id, "show id"),
                                                             specials=1 if specials else None))


@router.get("/shows/{show_id}/episodebynumber", summary="One episode by season and number")
def episode_by_number(request: Request, response: Response, show_id: int, season: int = Query(..., ge=0, le=1000),
                      number: int = Query(..., ge=0, le=100000)) -> dict:
    return _run(request, response, lambda: _cat(request).get("episodebynumber", v.positive_id(show_id, "show id"),
                                                             season=season, number=number))


@router.get("/shows/{show_id}/episodesbydate", summary="Episodes airing on a date")
def episodes_by_date(request: Request, response: Response, show_id: int, date: str = Query(..., pattern=r"^\d{4}-\d{2}-\d{2}$")) -> dict:
    def go():
        try:
            return _cat(request).get("episodesbydate", v.positive_id(show_id, "show id"), date=v.iso_date(date))
        except NotFound:                     # TVmaze answers 404 when nothing airs that day: an empty result, not an error
            return {"data": [], "meta": {"state": "live", "note": "No episode airs on this date", "source": ATTRIBUTION}}
    return _run(request, response, go)


for _name, _path, _summary in (
        ("show_alternatelists", "/shows/{show_id}/alternatelists", "Alternate episode lists"),
        ("show_seasons", "/shows/{show_id}/seasons", "Seasons"),
        ("show_cast", "/shows/{show_id}/cast", "Main cast"),
        ("show_crew", "/shows/{show_id}/crew", "Main crew"),
        ("show_akas", "/shows/{show_id}/akas", "Alternative titles"),
        ("show_images", "/shows/{show_id}/images", "Images (posters, banners, backgrounds)")):
    router.add_api_route(_path, _show_sub(_name), methods=["GET"], summary=_summary, name=_name)


@router.get("/alternatelists/{list_id}", summary="Alternate list information")
def alternate_list(request: Request, response: Response, list_id: int) -> dict:
    return _run(request, response, lambda: _cat(request).get("alternatelist", v.positive_id(list_id, "list id")))


@router.get("/alternatelists/{list_id}/alternateepisodes", summary="Alternate episodes (embed=episodes for the real episodes)")
def alternate_episodes(request: Request, response: Response, list_id: int, embed: str | None = Query(None)) -> dict:
    def go():
        return _cat(request).get("alternateepisodes", v.positive_id(list_id, "list id"), embed=_embed("season", embed))
    return _run(request, response, go)


@router.get("/seasons/{season_id}/episodes", summary="Episodes in a season")
def season_episodes(request: Request, response: Response, season_id: int) -> dict:
    return _run(request, response, lambda: _cat(request).get("season_episodes", v.positive_id(season_id, "season id")))


# -- episodes ----------------------------------------------------------------------------------------
@router.get("/episodes/{episode_id}", summary="Episode information (/episodes/:id?embed=show,guestcast,guestcrew)")
def episode(request: Request, response: Response, episode_id: int, embed: str | None = Query(None)) -> dict:
    return _run(request, response, lambda: _cat(request).get("episode", v.positive_id(episode_id, "episode id"),
                                                             embed=_embed("episode", embed)))


@router.get("/episodes/{episode_id}/guestcast", summary="Guest cast")
def guest_cast(request: Request, response: Response, episode_id: int) -> dict:
    return _run(request, response, lambda: _cat(request).get("guestcast", v.positive_id(episode_id, "episode id")))


@router.get("/episodes/{episode_id}/guestcrew", summary="Guest crew")
def guest_crew(request: Request, response: Response, episode_id: int) -> dict:
    return _run(request, response, lambda: _cat(request).get("guestcrew", v.positive_id(episode_id, "episode id")))


# -- people ------------------------------------------------------------------------------------------
@router.get("/people", summary="Paginated people index (/people?page=), slimmed")
def people_index(request: Request, response: Response, page: int = Query(0, ge=0, le=100000)) -> dict:
    def go():
        res = _cat(request).get("people_index", page=v.page_number(page))
        items = [{"id": p.get("id"), "name": p.get("name"), "country": (p.get("country") or {}).get("name"),
                  "birthday": p.get("birthday"), "image": (p.get("image") or {}).get("medium"), "updated": p.get("updated")}
                 for p in res["data"] if isinstance(p, dict)]
        return {"data": {"items": items, "page": page, "has_more": len(items) >= 1000}, "meta": res["meta"]}
    return _run(request, response, go, cache="public, max-age=3600, s-maxage=86400")


@router.get("/people/directory", summary="People Directory: locally held people, plus live TVmaze search when a query is given")
def people_directory(request: Request, response: Response, q: str | None = Query(None, max_length=100),
                     live: bool = True, limit: int = Query(24, ge=1, le=100), offset: int = Query(0, ge=0, le=100000)) -> dict:
    def go():
        cat = _cat(request)
        query = v.search_text(q, minimum=2) if q else None
        live_state = None
        if query and live and offset == 0:
            try:
                cat.get("search_people", q=query)          # persists hits so they appear in the directory below
                live_state = "live"
            except (UpstreamError, NotFound):
                live_state = "unavailable"
        rows, total = cat.db.people(query, limit, offset)
        return {"data": {"items": rows, "total": total, "limit": limit, "offset": offset},
                "meta": {"live_search": live_state, "source": ATTRIBUTION,
                         "note": "Only people already fetched from TVmaze are listed; search to add more."}}
    return _run(request, response, go, cache="no-store")


@router.get("/people/{person_id}", summary="Person information (/people/:id?embed=castcredits,...)")
def person(request: Request, response: Response, person_id: int, embed: str | None = Query(None)) -> dict:
    return _run(request, response, lambda: _cat(request).get("person", v.positive_id(person_id, "person id"),
                                                             embed=_embed("person", embed)))


def _credit(name: str, resource: str):
    def handler(request: Request, response: Response, person_id: int, embed: str | None = Query(None)) -> dict:
        return _run(request, response, lambda: _cat(request).get(name, v.positive_id(person_id, "person id"),
                                                                 embed=_embed(resource, embed)))
    return handler


for _name, _summary in (("castcredits", "Cast credits"), ("crewcredits", "Crew credits"), ("guestcastcredits", "Guest cast credits")):
    router.add_api_route(f"/people/{{person_id}}/{_name}", _credit(_name, _name), methods=["GET"], summary=_summary, name=_name)


# -- updates and sync --------------------------------------------------------------------------------
@router.get("/updates/{resource}", summary="Raw modification feed (/updates/shows|people[?since=day|week|month])")
def updates(request: Request, response: Response, resource: Literal["shows", "people"],
            since: Literal["day", "week", "month"] | None = None, limit: int = Query(25, ge=1, le=200)) -> dict:
    def go():
        res = _cat(request).get("updates_" + resource, since=v.since(since))
        feed = res["data"] if isinstance(res["data"], dict) else {}
        newest = sorted(((int(k), t) for k, t in feed.items() if str(k).isdigit() and isinstance(t, int)), key=lambda kv: -kv[1])
        return {"data": {"total": len(feed), "since": since, "newest": [{"id": i, "updated": t} for i, t in newest[:limit]]},
                "meta": res["meta"]}
    return _run(request, response, go)


@router.get("/sync/status", summary="Checkpoints, recent sync runs, change log and schedule coverage")
def sync_status(request: Request, response: Response) -> dict:
    response.headers["Cache-Control"] = "no-store"
    return _svc(request).syncer.status()


def _operator(request: Request):
    return require(request, _svc(request).settings, "operator")


@router.post("/sync/updates", summary="Incremental refresh from /updates (operator)")
def sync_updates(request: Request, response: Response, resource: Literal["shows", "people"] = "shows",
                 since: Literal["day", "week", "month"] | None = "day", max_refresh: int = Query(25, ge=1, le=200)) -> dict:
    _operator(request)
    return _run(request, response, _svc(request).syncer.updates, resource, since, max_refresh, cache="no-store")


@router.post("/sync/index", summary="Ingest a few pages of /shows or /people, resumable (operator)")
def sync_index(request: Request, response: Response, resource: Literal["shows", "people"] = "shows",
               pages: int = Query(2, ge=1, le=10)) -> dict:
    _operator(request)
    return _run(request, response, _svc(request).syncer.index, resource, pages, cache="no-store")


@router.post("/sync/full-schedule", summary="Ingest UK-relevant upcoming entries from /schedule/full (operator)")
def sync_full_schedule(request: Request, response: Response) -> dict:
    _operator(request)
    return _run(request, response, _svc(request).syncer.full_schedule, cache="no-store")


@router.post("/sync/schedule-range", summary="Fetch schedule dates not yet ingested (operator; bounded per call)")
def sync_schedule_range(request: Request, response: Response, start: str = Query(..., pattern=r"^\d{4}-\d{2}-\d{2}$"),
                        end: str = Query(..., pattern=r"^\d{4}-\d{2}-\d{2}$")) -> dict:
    _operator(request)
    return _run(request, response, _svc(request).syncer.ensure_range, start, end, cache="no-store")


# -- monitoring, endpoint catalogue, export ------------------------------------------------------------------
@router.get("/monitoring", summary="Upstream availability, latency, per-endpoint counts, cache, ingestion")
def monitoring(request: Request, response: Response) -> dict:
    response.headers["Cache-Control"] = "no-store"
    return _svc(request).syncer.monitoring()


@router.get("/endpoints", summary="Supported TVmaze endpoints, grouped, with the local route that serves each")
def endpoints(request: Request, response: Response) -> dict:
    from .tvmaze_coverage import COVERAGE
    response.headers["Cache-Control"] = SHORT_CACHE
    groups = []
    for group, names in ENDPOINT_GROUPS.items():
        groups.append({"group": group, "endpoints": [
            {"name": n, "upstream": SPECS[n]["path"], "query": SPECS[n]["q"], "cache": SPECS[n]["ttl"],
             **{k: COVERAGE[n][k] for k in ("route", "status", "tests", "notes")}} for n in names]})
    return {"groups": groups, "source": ATTRIBUTION}


def _cell(value):
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


@router.get("/export", summary="Export a stored dataset as CSV or JSON, with attribution")
def export(request: Request, dataset: Literal["programmes", "people", "schedule", "sync_log", "requests"] = "programmes",
           format: Literal["csv", "json"] = "csv", limit: int = Query(5000, ge=1, le=20000)) -> Response:
    svc = _svc(request)
    with svc.store.conn() as db:
        sql = {"programmes": "SELECT programme_id, name, network, streaming_platform, country, genres, language, status, premiered, rating, imdb_id, thetvdb_id, source_url, last_updated FROM tv_programmes ORDER BY name COLLATE NOCASE LIMIT ?",
               "people": "SELECT person_id, name, country, birthday, deathday, gender, source_url FROM tv_people ORDER BY name COLLATE NOCASE LIMIT ?",
               "schedule": "SELECT episode_id, programme_id, title, season, number, schedule_kind, network, streaming_platform, availability_scope, broadcaster_id, broadcast_date, broadcast_time, runtime FROM tv_episodes ORDER BY airstamp LIMIT ?",
               "sync_log": "SELECT * FROM tv_sync_log ORDER BY log_id DESC LIMIT ?",
               "requests": "SELECT ts, endpoint, status, latency_ms, ok FROM tv_api_requests ORDER BY id DESC LIMIT ?"}[dataset]
        cur = db.execute(sql, (limit,))
        cols = [c[0] for c in cur.description]
        rows = [dict(r) for r in cur.fetchall()]
    headers = {"Content-Disposition": f'attachment; filename="tvmaze-{dataset}.{format}"', "Cache-Control": "no-store"}
    if format == "json":
        return JSONResponse({"dataset": dataset, "source": ATTRIBUTION, "rows": rows}, headers=headers)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(cols)
    for r in rows:
        w.writerow([_cell(r.get(c)) for c in cols])
    buf.write(f"# {ATTRIBUTION['notice']} ({ATTRIBUTION['licence_url']}). Source: {ATTRIBUTION['url']}\n")
    return Response(buf.getvalue(), media_type="text/csv; charset=utf-8", headers=headers)
