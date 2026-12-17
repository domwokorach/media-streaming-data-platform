import json

import pytest
from fastapi.testclient import TestClient

from services.ingestion.main import create_app
from services.tv import platform
from services.tv.client import UpstreamError
from tests.tv_support import make_service

ADMIN, OP = {"X-API-Key": "admin-key"}, {"X-API-Key": "op-key"}
FEED = b"""<?xml version="1.0"?><rss version="2.0"><channel><title>T</title>
<item><title>Headline one</title><link>https://www.bbc.co.uk/news/a</link><description>&lt;p&gt;Hello &lt;b&gt;world&lt;/b&gt;&lt;script&gt;x()&lt;/script&gt;&lt;/p&gt;</description>
<pubDate>Wed, 16 Dec 2026 10:00:00 GMT</pubDate><category>UK</category></item>
<item><title>Evil link</title><link>javascript:alert(1)</link></item>
<item><title>Off-site</title><link>https://evil.example/x</link></item>
<item><title>Future</title><link>https://www.bbc.co.uk/news/f</link><pubDate>Wed, 16 Dec 2099 10:00:00 GMT</pubDate></item>
<item><title></title><link>https://www.bbc.co.uk/news/empty</link></item>
</channel></rss>"""
BBC = platform.NEWS_FEEDS[0]


def test_feed_parsing_sanitises_and_never_invents():
    items = platform.parse_feed(FEED, BBC)
    assert [i["headline"] for i in items] == ["Headline one", "Future"]  # unsafe/foreign/empty entries skipped
    first = items[0]
    assert first["description"] == "Hello worldx()" or "<" not in first["description"]
    assert first["published_at"] == "2026-12-16T10:00:00Z" and first["category"] == "UK" and first["thumbnail"] is None
    assert items[1]["published_at"] is None  # future dates are dropped, not shown


@pytest.mark.parametrize("body", [b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]><rss><channel/></rss>',
                                  b"<rss><channel><item>", b"x" * 2_100_000])
def test_hostile_or_broken_feeds_are_rejected(body):
    with pytest.raises(UpstreamError):
        platform.parse_feed(body, BBC)


def make_news(responses):
    calls = []

    def transport(url, timeout):
        calls.append(url)
        r = responses[url] if not isinstance(responses[url], list) else responses[url].pop(0)
        return r
    return platform.NewsService(transport), calls


def test_news_caches_serves_stale_and_reports_unavailable_publishers():
    ok = (200, {}, FEED)
    urls = {f["url"]: ok for f in platform.NEWS_FEEDS}
    svc, calls = make_news(urls)
    a = svc.latest()
    assert len(calls) == 3 and {p["id"]: p["state"] for p in a["publishers"]} == {"bbc": "ok", "sky": "ok", "channel4": "ok", "itv": "unavailable"}
    svc.latest()
    assert len(calls) == 3  # cached
    # force expiry, then upstream failure: stale copy is served and flagged
    for k in list(svc.cache._data):
        svc.cache._data[k] = (-1e12, svc.cache._data[k][1])     # far in the past on any clock (CI runners have a young monotonic clock)
    for f in platform.NEWS_FEEDS:
        urls[f["url"]] = (503, {}, b"")
    b = svc.latest("bbc")
    assert b["publishers"][0]["state"] == "stale" and b["items"]


def test_news_endpoint_validation_and_toggle(tmp_path):
    svc, _ = make_service(tmp_path)
    svc.news, _ = make_news({f["url"]: (200, {}, FEED) for f in platform.NEWS_FEEDS})
    c = TestClient(create_app(object(), svc))
    r = c.get("/api/v1/news?limit=1").json()
    # only the BBC items survive: the other publishers' feeds may not link to bbc.co.uk
    assert r["items"] and r["total"] == 2 and "Publisher images are not displayed" in r["attribution"]
    assert c.get("/api/v1/news?publisher=bbc").json()["publishers"][0]["id"] == "bbc"
    assert c.get("/api/v1/news?publisher=evil").status_code == 422 and c.get("/api/v1/news?limit=500").status_code == 422
    import dataclasses
    svc.settings = dataclasses.replace(svc.settings, news_enabled=False)
    assert c.get("/api/v1/news").status_code == 404


def test_broadcaster_grouping_is_exact():
    ids = {n: (platform.broadcaster_for(n) or {}).get("id") for n in
           ["BBC One", "BBC iPlayer", "ITV2", "ITVX", "Channel 4", "E4", "More4", "Film4", "Channel 5", "Sky Sports Main Event",
            "Dave", "Netflix", "Skyline", "E40", "Channel 40"]}
    assert ids["BBC One"] == ids["BBC iPlayer"] == "bbc" and ids["ITV2"] == ids["ITVX"] == "itv"
    assert ids["E4"] == ids["More4"] == ids["Film4"] == ids["Channel 4"] == "channel4"
    assert ids["Channel 5"] == "channel5" and ids["Sky Sports Main Event"] == "sky"
    assert ids["Dave"] is None and ids["Netflix"] is None and ids["E40"] is None


def test_brands_and_broadcaster_cards(tmp_path):
    import dataclasses
    svc, _ = make_service(tmp_path)
    svc.refresh()
    c = TestClient(create_app(object(), svc))
    off = c.get("/api/v1/tv/brands").json()
    assert off["enabled"] is False and all(b["logo"] is None for b in off["broadcasters"])
    svc.settings = dataclasses.replace(svc.settings, brandfetch_enabled=True, brandfetch_client_id="1idTESTclientID0001")
    on = c.get("/api/v1/tv/brands").json()
    assert on["broadcasters"][0]["logo"]["url"] == "https://cdn.brandfetch.io/bbc.co.uk?c=1idTESTclientID0001" and "trademarks" in on["attribution"]
    cards = c.get("/api/v1/analytics/broadcasters?start_date=2026-06-01&end_date=2026-07-31").json()["data"]["items"]
    assert [x["id"] for x in cards] == ["bbc", "itv", "channel4", "channel5", "sky"]
    assert all(x["audience_viewers"] is None and x["audience_share_pct"] is None for x in cards)


def test_platform_endpoints_are_role_protected(tmp_path):
    svc, _ = make_service(tmp_path)
    svc.refresh()
    svc.deploy_transport = lambda url, t: (200, {}, json.dumps([{"id": 1, "environment": "Production", "ref": "master",
                                                                  "sha": "abcdef123456", "created_at": "t", "creator": {"login": "u"}}]).encode())
    c = TestClient(create_app(object(), svc))
    assert c.get("/api/v1/platform/info").status_code == 200 and c.get("/api/v1/platform/catalogue").status_code == 200
    assert c.get("/api/v1/platform/infrastructure").status_code == 401
    assert c.get("/api/v1/platform/infrastructure", headers=OP).status_code == 403
    inf = c.get("/api/v1/platform/infrastructure", headers=ADMIN).json()
    assert inf["secrets_configured"]["ADMIN_API_KEY"] is True and "admin-key" not in json.dumps(inf)
    assert c.get("/api/v1/platform/deployments").status_code == 401
    d = c.get("/api/v1/platform/deployments", headers=OP).json()
    assert d["items"][0]["sha"] == "abcdef1"
    svc.deploy_transport = lambda url, t: (500, {}, b"")
    assert c.get("/api/v1/platform/deployments", headers=OP).status_code == 502


def test_catalogue_reports_real_counts_and_classification(tmp_path):
    svc, _ = make_service(tmp_path)
    svc.refresh()
    items = {d["id"]: d for d in TestClient(create_app(object(), svc)).get("/api/v1/platform/catalogue").json()["datasets"]}
    assert items["tv_schedule"]["rows"] == 3 and items["audience"]["rows"] == 0 and items["audience"]["status"] == "empty"
    assert items["rankings"]["classification"] == "Streaming popularity rankings"
