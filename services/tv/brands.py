"""Broadcaster registry: one source of truth for which channels belong to which broadcaster, and for logo URLs.

A Brandfetch domain logo is the *parent broadcaster's* brand (bbc.co.uk), not the logo of an individual channel
(BBC Two). The registry therefore maps a channel to its parent and every logo it returns is marked
``scope: broadcaster``; nothing here ever labels a parent logo as a channel logo, and unrelated names get no logo.
"""
import re
from urllib.parse import urlparse

# Display channels per broadcaster (documented mapping). Matching is also rule based so regional and HD variants
# ("ITV Wales", "BBC One HD", "Sky Sports Main Event") resolve without listing every name.
BROADCASTERS = (
    {"id": "bbc", "name": "BBC", "domain": "bbc.co.uk",
     "channels": ("BBC One", "BBC Two", "BBC Three", "BBC Four", "BBC News", "BBC iPlayer"),
     "pattern": r"^bbc( |$)",
     # TVmaze network / web channel ids, checked against live /schedule responses. The two id spaces are independent.
     "ids": {"network": (12, 37), "web": (26,)}},
    {"id": "itv", "name": "ITV", "domain": "itv.com",
     "channels": ("ITV1", "ITV2", "ITV3", "ITV4", "ITV News", "ITVX"),
     "pattern": r"^itv(\d|x|be)?( |$)",
     "ids": {"network": (35, 310), "web": (54,)}},
    {"id": "channel4", "name": "Channel 4", "domain": "channel4.com",
     "channels": ("Channel 4", "E4", "More4", "Film4", "Channel 4 News"),
     "pattern": r"^(channel 4|e4|more4|film4)( |$)",
     "ids": {"network": (45, 41), "web": ()}},
    {"id": "channel5", "name": "Channel 5", "domain": "channel5.com",
     "channels": ("5", "Channel 5", "5 News", "5STAR", "5USA"),
     "pattern": r"^channel 5( |$)",
     # TVmaze names Channel 5 simply "5"; a bare "5" is only safe as an exact name, never as a prefix.
     "exact": ("5", "5 news", "5star", "5 star", "5usa", "5 usa", "5action", "5select", "my5", "five"),
     "ids": {"network": (135,), "web": ()}},
    {"id": "sky", "name": "Sky", "domain": "sky.com",
     "channels": ("Sky News", "Sky Sports", "Sky Atlantic", "Sky Showcase", "Sky Max"),
     "pattern": r"^sky( |$)",
     "ids": {"network": (1848,), "web": ()}},
)


def normalise(name: str | None) -> str:
    """Case-insensitive, whitespace- and punctuation-insensitive form used for every comparison."""
    text = (name or "").lower().replace("&", " and ")
    text = re.sub(r"[^a-z0-9 ]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


_RULES = []
for _b in BROADCASTERS:
    exact = {normalise(c) for c in _b["channels"]} | {normalise(c) for c in _b.get("exact", ())}
    _RULES.append((_b, re.compile(_b["pattern"]), exact))


def match(name: str | None, channel_kind: str | None = None, channel_id: int | None = None) -> dict | None:
    """Return ``{"broadcaster": <registry entry>, "basis": "id" | "alias" | "rule"}`` or None.

    A verified TVmaze id (``channel_kind`` is "network" or "web", the id spaces are separate) wins over the name. Unknown
    names are never guessed.
    """
    if channel_id is not None and channel_kind:
        for b in BROADCASTERS:
            if channel_id in b.get("ids", {}).get(channel_kind, ()):
                return {"broadcaster": b, "basis": "id"}
    low = normalise(name)
    if not low:
        return None
    for b, rx, exact in _RULES:
        if low in exact:
            return {"broadcaster": b, "basis": "alias"}
        if rx.match(low):
            return {"broadcaster": b, "basis": "rule"}
    return None


def broadcaster_for(name: str | None, channel_kind: str | None = None, channel_id: int | None = None) -> dict | None:
    m = match(name, channel_kind, channel_id)
    return m["broadcaster"] if m else None


_CLIENT_ID_RE = re.compile(r"^[A-Za-z0-9_-]{4,64}$")


def api_host(settings) -> str | None:
    """Host of the configured logo CDN, validated: https only, no credentials or paths smuggled in."""
    u = urlparse(settings.brandfetch_api_url or "")
    if u.scheme != "https" or not u.hostname or u.username or u.password or u.path not in ("", "/"):
        return None
    return u.hostname


def enabled(settings) -> bool:
    """Logos are on only when switched on AND a well-formed client id and a valid CDN host are configured."""
    return bool(settings.brandfetch_enabled and _CLIENT_ID_RE.match(settings.brandfetch_client_id or "") and api_host(settings))


def logo_url(settings, domain: str) -> str | None:
    """https://cdn.brandfetch.io/{domain}?c={client_id}. ``c`` is the only parameter: no tracking, no extras."""
    if not enabled(settings):
        return None
    return f"https://{api_host(settings)}/{domain}?c={settings.brandfetch_client_id}"


def logo(settings, domain: str) -> dict | None:
    url = logo_url(settings, domain)
    if url is None:
        return None
    return {"url": url, "domain": domain, "scope": "broadcaster", "source": "Brandfetch"}


def registry(settings) -> list[dict]:
    return [{"id": b["id"], "name": b["name"], "domain": b["domain"], "channels": list(b["channels"]),
             "logo": logo(settings, b["domain"])} for b in BROADCASTERS]
