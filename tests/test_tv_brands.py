"""Broadcaster registry and Brandfetch logo URLs. Deterministic: no network, no images fetched."""
import dataclasses
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient

from services.ingestion.main import create_app
from services.tv import brands
from services.tv.config import Settings
from tests.tv_support import make_service

CID = "1idTESTclientID0001"
MAPPING = {
    "bbc": ["BBC One", "BBC Two", "BBC Three", "BBC Four", "BBC News", "BBC iPlayer"],
    "itv": ["ITV1", "ITV2", "ITV3", "ITV4", "ITV News", "ITVX"],
    "channel4": ["Channel 4", "E4", "More4", "Film4", "Channel 4 News"],
    "channel5": ["5", "Channel 5", "5 News", "5STAR", "5USA"],
    "sky": ["Sky News", "Sky Sports", "Sky Atlantic", "Sky Showcase", "Sky Max"],
}


def on(**kw):
    return Settings(db_path=":memory:", brandfetch_enabled=True, brandfetch_client_id=CID, **kw)


@pytest.mark.parametrize("bid,channels", MAPPING.items())
def test_every_channel_in_the_brief_maps_to_its_parent_broadcaster(bid, channels):
    for ch in channels:
        assert brands.broadcaster_for(ch)["id"] == bid, ch


@pytest.mark.parametrize("variant,bid", [("bbc one", "bbc"), ("  BBC   TWO ", "bbc"), ("Itv2", "itv"), ("ITV  Wales", "itv"), ("BBC One HD", "bbc"),
                                         ("e4", "channel4"), ("CHANNEL 4", "channel4"), ("channel   5", "channel5"), ("5star", "channel5"),
                                         ("5 STAR", "channel5"), ("Sky Sports Main Event", "sky"), ("SKY-NEWS", "sky"), ("Sky\tMax", "sky")])
def test_matching_is_case_whitespace_and_punctuation_insensitive(variant, bid):
    assert brands.broadcaster_for(variant)["id"] == bid


@pytest.mark.parametrize("name", ["Skyline", "E40", "Channel 40", "Dave", "U&Gold", "Netflix", "Disney+", "BBCx", "ITVish", "55", "5 Seconds",
                                  "Channel 45", "", None, "   "])
def test_unrelated_names_never_get_a_broadcaster_logo(name):
    assert brands.broadcaster_for(name) is None and brands.match(name) is None


def test_match_reports_whether_it_was_an_explicit_alias_or_a_rule():
    assert brands.match("BBC Two")["basis"] == "alias" and brands.match("BBC Parliament")["basis"] == "rule"
    assert brands.match("5")["basis"] == "alias"
    assert brands.normalise("U&Gold") == "u and gold"


def test_logo_url_has_only_the_required_client_id_parameter():
    for b in brands.BROADCASTERS:
        url = brands.logo_url(on(), b["domain"])
        u = urlparse(url)
        assert (u.scheme, u.hostname, u.path) == ("https", "cdn.brandfetch.io", "/" + b["domain"])
        assert parse_qs(u.query) == {"c": [CID]}                       # no tracking or extra parameters
    assert brands.logo_url(on(), "bbc.co.uk") == f"https://cdn.brandfetch.io/bbc.co.uk?c={CID}"
    assert [b["domain"] for b in brands.BROADCASTERS] == ["bbc.co.uk", "itv.com", "channel4.com", "channel5.com", "sky.com"]


def test_parent_logo_is_marked_as_broadcaster_scope_never_channel_scope():
    lg = brands.logo(on(), "bbc.co.uk")
    assert lg["scope"] == "broadcaster" and lg["source"] == "Brandfetch"


@pytest.mark.parametrize("kw", [dict(brandfetch_enabled=False), dict(brandfetch_client_id=""), dict(brandfetch_client_id="a b"),
                                dict(brandfetch_client_id="x"), dict(brandfetch_client_id="id?evil=1&c=2"),
                                dict(brandfetch_api_url="http://cdn.brandfetch.io"), dict(brandfetch_api_url="https://user:pw@evil.example"),
                                dict(brandfetch_api_url="https://cdn.brandfetch.io/extra/path"), dict(brandfetch_api_url="")])
def test_logos_are_off_when_switch_client_id_or_host_is_missing_or_malformed(kw):
    base = dict(brandfetch_enabled=True, brandfetch_client_id=CID, brandfetch_api_url="https://cdn.brandfetch.io")
    s = Settings(db_path=":memory:", **{**base, **kw})
    assert brands.enabled(s) is False and brands.logo_url(s, "bbc.co.uk") is None and brands.logo(s, "bbc.co.uk") is None


@pytest.mark.parametrize("value,expected", [("true", True), ("TRUE", True), ("1", True), ("yes", True), ("false", False), ("", False), ("0", False)])
def test_environment_switch_parsing(monkeypatch, value, expected):
    monkeypatch.setenv("BRANDFETCH_ENABLED", value)
    monkeypatch.setenv("BRANDFETCH_CLIENT_ID", CID)
    monkeypatch.setenv("BRANDFETCH_API_URL", "https://cdn.brandfetch.io/")
    s = Settings.from_env()
    assert s.brandfetch_enabled is expected and brands.enabled(s) is expected
    assert s.brandfetch_api_url == "https://cdn.brandfetch.io"        # trailing slash tolerated


def test_registry_payload_lists_documented_channels_and_logos():
    reg = {b["id"]: b for b in brands.registry(on())}
    assert reg["channel5"]["channels"] == ["5", "Channel 5", "5 News", "5STAR", "5USA"]
    assert all(b["logo"] for b in reg.values()) and not any(b["logo"] for b in brands.registry(Settings(db_path=":memory:")))


def test_brands_endpoint_maps_discovered_channels_and_reports_basis(tmp_path):
    svc, _ = make_service(tmp_path)
    svc.refresh()
    svc.settings = dataclasses.replace(svc.settings, brandfetch_enabled=True, brandfetch_client_id=CID)
    c = TestClient(create_app(object(), svc))
    body = c.get("/api/v1/tv/brands", params={"names": "5,BBC Two,Skyline,Dave"}).json()
    assert body["enabled"] and body["channels"].get("5") == "channel5" and body["channels"].get("BBC Two") == "bbc"
    assert "Skyline" not in body["channels"] and "Dave" not in body["channels"]
    assert body["channel_match"]["5"] == "alias" and "parent brand" in body["scope_note"]
    assert {b["id"] for b in body["broadcasters"]} == set(MAPPING)


def test_csp_allows_the_logo_cdn_only_when_logos_are_really_enabled(tmp_path):
    svc, _ = make_service(tmp_path)
    c = TestClient(create_app(object(), svc))
    assert "brandfetch" not in c.get("/").headers["content-security-policy"]
    for kw in (dict(brandfetch_enabled=True, brandfetch_client_id=""), dict(brandfetch_enabled=False, brandfetch_client_id=CID)):
        svc.settings = dataclasses.replace(svc.settings, **kw)
        assert "brandfetch" not in c.get("/").headers["content-security-policy"]
    svc.settings = dataclasses.replace(svc.settings, brandfetch_enabled=True, brandfetch_client_id=CID)
    csp = c.get("/").headers["content-security-policy"]
    assert "img-src 'self' data: https://static.tvmaze.com https://cdn.brandfetch.io" in csp
    assert "script-src 'self'" in csp and "'unsafe-inline'" not in csp.split("script-src")[1].split(";")[0]
    assert c.get("/").headers["referrer-policy"] == "strict-origin-when-cross-origin"       # Brandfetch needs the origin, not the path
