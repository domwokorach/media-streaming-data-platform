"""TVmaze catalogue: validated, cached, allow-listed access to every supported TVmaze resource family.

* Every endpoint is a row in ``SPECS``: a path template, the query parameters it accepts and its cache class. Nothing
  outside this table can be requested, so the backend is an adapter, not a generic proxy.
* Responses are cached for ``API_CACHE_TTL`` (standard metadata and daily schedules) or 24 h (the full schedule and the
  large paginated indexes, which TVmaze itself caches for a day). If TVmaze fails, a stale copy is served and flagged.
* Entities fetched on demand are normalised and upserted (programmes, seasons, episodes, people, credits, alternative
  titles, images) so the local store grows with use. Nothing downloads the whole global catalogue.
"""
import html
import json
import logging
import re
import threading
from collections import defaultdict

from pydantic import ValidationError

from . import validate as v
from .cache import TTLCache
from .client import NotFound, UpstreamError
from .logging_setup import log
from .timeutil import iso, utcnow

logger = logging.getLogger("tv.catalogue")
LONG_TTL = 86_400
_TAGS = re.compile(r"<[^>]+>")
ATTRIBUTION = {"provider": "TVmaze", "url": "https://www.tvmaze.com/", "licence": "CC BY-SA 4.0",
               "licence_url": "https://creativecommons.org/licenses/by-sa/4.0/",
               "notice": "Data provided by TVmaze.com under CC BY-SA 4.0"}


class RateLimited(UpstreamError):
    """TVmaze is throttling us and no cached copy exists."""


# name -> path template, accepted query params, cache class, entity kind for persistence/embedding
SPECS: dict[str, dict] = {
    "search_shows": {"path": "/search/shows", "q": ["q"], "ttl": "std"},
    "singlesearch": {"path": "/singlesearch/shows", "q": ["q"], "ttl": "std"},
    "lookup": {"path": "/lookup/shows", "q": ["imdb", "thetvdb", "tvrage"], "ttl": "std"},
    "search_people": {"path": "/search/people", "q": ["q"], "ttl": "std"},
    "schedule": {"path": "/schedule", "q": ["country", "date"], "ttl": "std"},
    "schedule_web": {"path": "/schedule/web", "q": ["country", "date"], "ttl": "std"},
    "schedule_full": {"path": "/schedule/full", "q": [], "ttl": "long"},
    "show_index": {"path": "/shows", "q": ["page"], "ttl": "long"},
    "show": {"path": "/shows/{id}", "q": ["embed"], "ttl": "std", "embed": "show"},
    "show_episodes": {"path": "/shows/{id}/episodes", "q": ["specials"], "ttl": "std"},
    "show_alternatelists": {"path": "/shows/{id}/alternatelists", "q": [], "ttl": "std"},
    "alternatelist": {"path": "/alternatelists/{id}", "q": [], "ttl": "std"},
    "alternateepisodes": {"path": "/alternatelists/{id}/alternateepisodes", "q": ["embed"], "ttl": "std"},
    "episodebynumber": {"path": "/shows/{id}/episodebynumber", "q": ["season", "number"], "ttl": "std"},
    "episodesbydate": {"path": "/shows/{id}/episodesbydate", "q": ["date"], "ttl": "std"},
    "show_seasons": {"path": "/shows/{id}/seasons", "q": [], "ttl": "std"},
    "season_episodes": {"path": "/seasons/{id}/episodes", "q": [], "ttl": "std"},
    "show_cast": {"path": "/shows/{id}/cast", "q": [], "ttl": "std"},
    "show_crew": {"path": "/shows/{id}/crew", "q": [], "ttl": "std"},
    "show_akas": {"path": "/shows/{id}/akas", "q": [], "ttl": "std"},
    "show_images": {"path": "/shows/{id}/images", "q": [], "ttl": "std"},
    "episode": {"path": "/episodes/{id}", "q": ["embed"], "ttl": "std", "embed": "episode"},
    "guestcast": {"path": "/episodes/{id}/guestcast", "q": [], "ttl": "std"},
    "guestcrew": {"path": "/episodes/{id}/guestcrew", "q": [], "ttl": "std"},
    "person": {"path": "/people/{id}", "q": ["embed"], "ttl": "std", "embed": "person"},
    "castcredits": {"path": "/people/{id}/castcredits", "q": ["embed"], "ttl": "std", "embed": "castcredits"},
    "crewcredits": {"path": "/people/{id}/crewcredits", "q": ["embed"], "ttl": "std", "embed": "crewcredits"},
    "guestcastcredits": {"path": "/people/{id}/guestcastcredits", "q": ["embed"], "ttl": "std", "embed": "guestcastcredits"},
    "people_index": {"path": "/people", "q": ["page"], "ttl": "long"},
    "updates_shows": {"path": "/updates/shows", "q": ["since"], "ttl": "std"},
    "updates_people": {"path": "/updates/people", "q": ["since"], "ttl": "std"},
}
# Which families the "every endpoint" coverage report and the API Explorer list.
ENDPOINT_GROUPS = {
    "search": ["search_shows", "singlesearch", "lookup", "search_people"],
    "schedule": ["schedule", "schedule_web", "schedule_full"],
    "shows": ["show_index", "show", "show_episodes", "show_alternatelists", "alternatelist", "alternateepisodes",
              "episodebynumber", "episodesbydate", "show_seasons", "season_episodes", "show_cast", "show_crew",
              "show_akas", "show_images"],
    "episodes": ["episode", "guestcast", "guestcrew"],
    "people": ["person", "castcredits", "crewcredits", "guestcastcredits", "people_index"],
    "updates": ["updates_shows", "updates_people"],
}


def plain(value: str | None) -> str | None:
    if not value:
        return None
    text = html.unescape(_TAGS.sub("", value)).replace("\xa0", " ").strip()
    return text or None


def clean(obj):
    """Make an upstream payload safe to render: summaries become plain text, non-TVmaze artwork URLs are dropped."""
    if isinstance(obj, list):
        return [clean(i) for i in obj]
    if not isinstance(obj, dict):
        return obj
    out = {}
    for key, val in obj.items():
        if key == "summary" and isinstance(val, str):
            out[key] = plain(val)
        elif key in ("medium", "original") and (isinstance(val, str) or val is None):
            out[key] = v.safe_image(val)
        elif key == "url" and isinstance(val, str) and "/resolutions/" not in val:
            out[key] = val if val.startswith("https://") else None
        elif key == "resolutions" and isinstance(val, dict):
            out[key] = {k: {**r, "url": v.safe_image(r.get("url"))} if isinstance(r, dict) else r for k, r in val.items()}
        else:
            out[key] = clean(val)
    return out


def norm_title(text: str | None) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]+", " ", (text or "").lower().replace("&", " and "))).strip()


def truncate_embedded(payload: dict) -> dict:
    """Bound embedded lists so a long-running show cannot produce a response of unbounded size."""
    emb = payload.get("_embedded")
    if not isinstance(emb, dict):
        return payload
    flags = {}
    for name, items in list(emb.items()):
        if isinstance(items, list) and len(items) > v.MAX_EMBEDDED_ITEMS:
            flags[name] = {"returned": v.MAX_EMBEDDED_ITEMS, "total": len(items)}
            emb[name] = items[: v.MAX_EMBEDDED_ITEMS]
    if flags:
        payload["_embedded_truncated"] = flags
    return payload


class Catalogue:
    def __init__(self, service):
        self.svc = service
        self.s = service.settings
        self.store = service.store
        self.client = service.client
        self.cache = TTLCache(self.s.cache_ttl, max_items=1500)
        self.long_cache = TTLCache(LONG_TTL, max_items=24)
        self._lock = threading.Lock()
        self.stats: dict[str, dict] = defaultdict(lambda: {"hits": 0, "misses": 0, "stale": 0, "errors": 0, "rate_limited": 0})
        from .catalogue_store import CatalogueStore
        self.db = CatalogueStore(self.store)

    # -- core ------------------------------------------------------------------------------
    def build_path(self, name: str, ident=None) -> str:
        spec = SPECS[name]
        return spec["path"].replace("{id}", str(ident)) if "{id}" in spec["path"] else spec["path"]

    def fetch(self, name: str, ident=None, **params) -> tuple[object, dict]:
        """Return ``(payload, meta)`` for an allow-listed endpoint. ``meta.state`` is live | cache | stale."""
        spec = SPECS[name]
        path = self.build_path(name, ident)
        query = {k: val for k, val in params.items() if val is not None and k in spec["q"]}
        key = path + "?" + json.dumps(query, sort_keys=True)
        if "embed" in query:                       # TVmaze's multi-embed syntax is embed[]=a&embed[]=b
            query["embed[]"] = query.pop("embed")
        cache = self.long_cache if spec["ttl"] == "long" else self.cache
        stat = self.stats[v.endpoint_template(path)]
        hit = cache.get(key)
        if hit is not None:
            stat["hits"] += 1
            return hit[0], {"state": "cache", "fetched_at": hit[1], "cache_ttl_seconds": LONG_TTL if spec["ttl"] == "long" else self.s.cache_ttl}
        stat["misses"] += 1
        try:
            payload = self.client.get(path, **query)
        except NotFound:
            raise
        except UpstreamError as exc:
            stat["errors"] += 1
            if exc.status == 429:
                stat["rate_limited"] += 1
            stale = cache.get_stale(key)
            if stale is not None:
                stat["stale"] += 1
                return stale[0], {"state": "stale", "fetched_at": stale[1], "reason": "upstream_unavailable",
                                  "cache_ttl_seconds": LONG_TTL if spec["ttl"] == "long" else self.s.cache_ttl}
            if exc.status == 429:
                raise RateLimited(str(exc), 429) from exc
            raise
        if self._persistable(name):
            self._persist(name, ident, payload, query)
        stamp = iso(utcnow())
        cache.set(key, (payload, stamp))
        return payload, {"state": "live", "fetched_at": stamp,
                         "cache_ttl_seconds": LONG_TTL if spec["ttl"] == "long" else self.s.cache_ttl}

    def get(self, name: str, ident=None, **params) -> dict:
        """Public entry: fetch, sanitise and wrap with provenance. Raises ParamError, NotFound, RateLimited, UpstreamError."""
        if not self.s.tvmaze_enabled:
            raise UpstreamError("TVmaze integration is disabled (TVMAZE_ENABLED=false)", 503)
        payload, meta = self.fetch(name, ident, **params)
        if isinstance(payload, dict):
            payload = truncate_embedded(clean(payload))
        else:
            payload = clean(payload)
        return {"data": payload, "meta": {**meta, "endpoint": self.build_path(name, ident), "source": ATTRIBUTION}}

    def follow(self, href: str) -> dict:
        """Fetch a related resource named by an upstream link, after checking host, scheme and path shape."""
        safe = v.safe_link(href)
        m = re.match(r"^https://api\.tvmaze\.com(/(?:shows|episodes|people|seasons)/\d+)$", safe or "")
        if not m:
            raise v.ParamError("link is not a recognised TVmaze resource URL")
        payload = self.client.get(m.group(1))
        return clean(payload) if isinstance(payload, (dict, list)) else payload

    # -- search -----------------------------------------------------------------------------
    def search(self, q: str, kind: str = "all", limit: int = 10) -> dict:
        q = v.search_text(q, minimum=2)
        out: dict = {"query": q, "shows": [], "people": [], "meta": {}}
        if kind in ("all", "shows"):
            res = self.get("search_shows", q=q)
            out["shows"] = [self._show_hit(h) for h in res["data"][:limit] if isinstance(h, dict) and h.get("show")]
            out["meta"]["shows"] = res["meta"]
        if kind in ("all", "people"):
            res = self.get("search_people", q=q)
            out["people"] = [self._person_hit(h) for h in res["data"][:limit] if isinstance(h, dict) and h.get("person")]
            out["meta"]["people"] = res["meta"]
        out["source"] = ATTRIBUTION
        return out

    @staticmethod
    def _show_hit(hit: dict) -> dict:
        show = hit["show"]
        ch = show.get("network") or show.get("webChannel") or {}
        return {"id": show.get("id"), "name": show.get("name"), "score": hit.get("score"), "premiered": show.get("premiered"),
                "year": (show.get("premiered") or "")[:4] or None, "status": show.get("status"), "type": show.get("type"),
                "language": show.get("language"), "genres": show.get("genres") or [], "channel": ch.get("name"),
                "channel_kind": ("network" if show.get("network") else "web") if ch else None,
                "country": (ch.get("country") or {}).get("code"), "image": (show.get("image") or {}).get("medium"),
                "url": show.get("url")}

    @staticmethod
    def _person_hit(hit: dict) -> dict:
        p = hit["person"]
        return {"id": p.get("id"), "name": p.get("name"), "score": hit.get("score"), "country": (p.get("country") or {}).get("name"),
                "birthday": p.get("birthday"), "image": (p.get("image") or {}).get("medium"), "url": p.get("url")}

    def resolve_show(self, name: str) -> dict:
        """Name -> verified TVmaze id, or an explicit ambiguity. Never silently picks one of several plausible shows.

        ``resolved`` needs exactly one show whose normalised title equals the query (or one search result in total).
        Otherwise the candidates are returned for the caller to choose; TVmaze's own best guess is offered but flagged.
        """
        name = v.search_text(name, "name", minimum=2)
        res = self.get("search_shows", q=name)
        hits = [self._show_hit(h) for h in res["data"] if isinstance(h, dict) and h.get("show")]
        exact = [h for h in hits if norm_title(h["name"]) == norm_title(name)]
        guess = None
        try:
            single = self.get("singlesearch", q=name)["data"]
            guess = {"id": single.get("id"), "name": single.get("name"), "premiered": single.get("premiered"),
                     "verified": False}
        except (NotFound, UpstreamError):
            pass
        if not hits:
            state, match = "not_found", None
        elif len(exact) == 1 or len(hits) == 1:
            state, match = "resolved", (exact or hits)[0]
        else:
            state, match = "ambiguous", None
        return {"query": name, "state": state, "match": match, "candidates": hits[:10] if state != "resolved" else [match],
                "tvmaze_best_guess": guess,
                "note": ("Several shows share or resemble this title. Choose a candidate by its TVmaze id." if state == "ambiguous"
                         else "TVmaze best guess is unverified and is never used automatically." if guess else None),
                "meta": res["meta"], "source": ATTRIBUTION}

    def lookup(self, imdb=None, thetvdb=None, tvrage=None) -> dict:
        given = {k: val for k, val in (("imdb", imdb), ("thetvdb", thetvdb), ("tvrage", tvrage)) if val not in (None, "")}
        if len(given) != 1:
            raise v.ParamError("provide exactly one of imdb, thetvdb or tvrage")
        kind, value = next(iter(given.items()))
        value = v.external_id(kind, value)
        res = self.get("lookup", **{kind: value})
        return {**res, "lookup": {"type": kind, "value": value,
                                  "legacy": kind == "tvrage", "note": "TVRage ids are a legacy identifier." if kind == "tvrage" else None}}

    # -- schedules --------------------------------------------------------------------------
    def schedule_tv(self, date: str, country: str | None = None) -> dict:
        return self.get("schedule", country=v.country_code(country or self.s.country), date=v.iso_date(date))

    def schedule_streaming(self, date: str, scope: str = "uk", country: str | None = None) -> dict:
        """scope: uk (GB local services) | country (given code) | global (country=) | all (no country parameter)."""
        d = v.iso_date(date)
        if scope == "all":
            res = self.get("schedule_web", date=d)
        elif scope == "global":
            res = self.get("schedule_web", country="", date=d)
        else:
            code = v.country_code(country or self.s.country) if scope in ("uk", "country") else v.country_code(country)
            res = self.get("schedule_web", country=code, date=d)
        res["meta"]["scope"] = scope
        res["meta"]["scope_note"] = ("Global streaming services are not confirmed as available in the UK."
                                     if scope in ("global", "all") else None)
        return res

    # -- persistence hooks --------------------------------------------------------------------
    def _persistable(self, name: str) -> bool:
        return name in {"show", "show_seasons", "show_episodes", "season_episodes", "show_cast", "show_crew", "show_akas",
                        "show_images", "episode", "guestcast", "guestcrew", "person", "castcredits", "crewcredits",
                        "guestcastcredits", "show_index", "people_index", "search_shows", "search_people", "episodebynumber"}

    def _persist(self, name: str, ident, payload, query: dict) -> None:
        try:
            getattr(self.db, "persist_" + name)(ident, payload, query)
        except (ValidationError, KeyError, TypeError, ValueError, AttributeError) as exc:
            log(logger, logging.WARNING, "catalogue_persist_skipped", endpoint=name, error=type(exc).__name__)
        except Exception as exc:  # a storage fault must never turn a good upstream answer into an error
            log(logger, logging.ERROR, "catalogue_persist_failed", endpoint=name, error=type(exc).__name__)

    # -- composite views --------------------------------------------------------------------
    def programme_page(self, show_id: int) -> dict:
        """Everything the programme detail page needs, in one embedded request plus on-demand sections."""
        show_id = v.positive_id(show_id, "show id")
        res = self.get("show", show_id, embed=["episodes", "seasons", "cast", "crew", "akas", "images"])
        data = res["data"]
        emb = data.get("_embedded") or {}
        episodes = emb.get("episodes") or []
        today = iso(utcnow())
        upcoming = sorted((e for e in episodes if (e.get("airstamp") or "") > today), key=lambda e: e["airstamp"])[:10]
        previous = sorted((e for e in episodes if e.get("airstamp") and e["airstamp"] <= today), key=lambda e: e["airstamp"],
                          reverse=True)[:10]
        ch = data.get("network") or data.get("webChannel") or {}
        kind = "network" if data.get("network") else "web" if data.get("webChannel") else None
        from .brands import broadcaster_for
        b = broadcaster_for(ch.get("name"), kind, ch.get("id")) if ch else None
        return {"show": {k: val for k, val in data.items() if k != "_embedded"},
                "episodes": episodes, "seasons": emb.get("seasons") or [], "cast": emb.get("cast") or [], "crew": emb.get("crew") or [],
                "images": emb.get("images") or [], "akas": emb.get("akas") or [], "upcoming": upcoming, "previous": previous,
                "broadcaster": {"id": b["id"], "name": b["name"]} if b else None,
                "channel": {"name": ch.get("name"), "id": ch.get("id"), "kind": kind,
                            "country": (ch.get("country") or {}).get("code")} if ch else None,
                "truncated": data.get("_embedded_truncated"),
                "rating_note": "The rating is a TVmaze community score (0-10). It is not an audience measurement.",
                "meta": res["meta"], "source": ATTRIBUTION}
