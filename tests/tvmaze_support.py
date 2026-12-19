"""Mocked TVmaze payloads for the catalogue, sync and API tests (shapes copied from live responses)."""
from tests.tv_support import SHOW_BBC, Transport, make_service

IMG = {"medium": "https://static.tvmaze.com/m.jpg", "original": "https://static.tvmaze.com/o.jpg"}
PERSON = {"id": 7, "name": "Ada Actor", "url": "https://www.tvmaze.com/people/7/ada-actor", "country": {"name": "United Kingdom", "code": "GB"},
          "birthday": "1980-02-03", "deathday": None, "gender": "Female", "image": IMG, "updated": 1_700_000_000}
SHOW = {**SHOW_BBC, "ended": None, "officialSite": "https://www.bbc.co.uk/x", "image": IMG,
        "externals": {"tvrage": 1234, "thetvdb": 5678, "imdb": "tt0000001"}}
EPISODES = [
    {"id": 100, "name": "Pilot", "season": 1, "number": 1, "type": "regular", "airdate": "2020-01-01", "airtime": "21:00",
     "airstamp": "2020-01-01T21:00:00+00:00", "runtime": 60, "rating": {"average": 8.0}, "image": IMG, "summary": "<p>First.</p>",
     "url": "https://www.tvmaze.com/episodes/100/pilot"},
    {"id": 101, "name": "Future", "season": 9, "number": 1, "type": "regular", "airdate": "2999-01-01", "airtime": "21:00",
     "airstamp": "2999-01-01T21:00:00+00:00", "runtime": 60, "rating": {"average": None}, "image": None, "summary": None,
     "url": "https://www.tvmaze.com/episodes/101/future"},
    {"id": 102, "name": "Special", "season": 1, "number": None, "type": "significant_special", "airdate": "2020-02-01",
     "airtime": "", "airstamp": "2020-02-01T21:00:00+00:00", "runtime": None, "rating": {"average": None}, "image": None,
     "summary": None, "url": "https://www.tvmaze.com/episodes/102/special"},
]
SEASONS = [{"id": 55, "number": 1, "name": "", "episodeOrder": 10, "premiereDate": "2020-01-01", "endDate": "2020-03-01",
            "network": {"id": 12, "name": "BBC One", "country": {"code": "GB"}}, "webChannel": None, "image": IMG,
            "summary": "<p>S1</p>", "url": "https://www.tvmaze.com/seasons/55/x-1"}]
CAST = [{"person": PERSON, "character": {"id": 900, "name": "Hero", "image": IMG}, "self": False, "voice": False}]
CREW = [{"type": "Creator", "person": {**PERSON, "id": 8, "name": "Cy Creator"}}]
AKAS = [{"name": "Mock Drama UK", "country": {"name": "United Kingdom", "code": "GB"}}, {"name": "Drame", "country": None}]
IMAGES = [{"id": 1, "type": "poster", "main": True, "resolutions": {"original": {"url": "https://static.tvmaze.com/p.jpg", "width": 680, "height": 1000},
                                                                   "medium": {"url": "https://static.tvmaze.com/pm.jpg"}}},
          {"id": 2, "type": "background", "main": False, "resolutions": {"original": {"url": "https://evil.example/b.jpg", "width": 1, "height": 1}}}]
SHOW_EMBEDDED = {**SHOW, "_embedded": {"episodes": EPISODES, "seasons": SEASONS, "cast": CAST, "crew": CREW, "akas": AKAS, "images": IMAGES}}
EPISODE = {**EPISODES[0], "_links": {"show": {"href": "https://api.tvmaze.com/shows/1"}}}
CREDITS = [{"self": False, "voice": False, "_links": {"show": {"href": "https://api.tvmaze.com/shows/1", "name": "Mock Drama"},
                                                       "character": {"href": "https://api.tvmaze.com/characters/900", "name": "Hero"}}},
           {"self": False, "voice": True, "_links": {"show": {"href": "https://evil.example/shows/2"}}}]


def show(i: int, **kw) -> dict:
    return {**SHOW, "id": i, "name": f"Show {i}", "updated": 1_000 + i, **kw}


def hit(i: int, name: str, score: float = 0.9, **kw) -> dict:
    return {"score": score, "show": show(i, name=name, **kw)}


def make(tmp_path, routes: dict, **kw):
    """Service wired to a scripted transport. Routes are path -> payload (or a list of (status, body[, headers]))."""
    return make_service(tmp_path, routes, **kw)


__all__ = ["Transport", "make", "show", "hit", "SHOW", "SHOW_EMBEDDED", "EPISODES", "PERSON", "CAST", "CREW", "AKAS", "IMAGES",
           "EPISODE", "CREDITS", "SEASONS", "IMG"]
