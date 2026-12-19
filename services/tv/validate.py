"""Parameter validation for the TVmaze catalogue layer.

Everything that reaches an upstream URL passes through here first, so the backend is an allow-listed adapter and
never a generic proxy: ids are bounded integers, dates are real calendar dates, free text is length-limited and
embeds come from a fixed vocabulary per resource.
"""
import re
from datetime import date
from urllib.parse import urlparse


class ParamError(ValueError):
    """A request parameter is invalid (surfaced as HTTP 422)."""


MAX_ID = 100_000_000
TVMAZE_HOSTS = {"api.tvmaze.com", "www.tvmaze.com", "static.tvmaze.com"}
IMDB_RE = re.compile(r"^tt\d{5,10}$")
EMBEDS = {
    "show": {"episodes", "seasons", "cast", "crew", "akas", "images", "nextepisode", "previousepisode"},
    "episode": {"show", "guestcast", "guestcrew"},
    "person": {"castcredits", "crewcredits", "guestcastcredits"},
    "season": {"episodes"},
    "schedule": {"show"},
    "castcredits": {"show", "character"},
    "crewcredits": {"show"},
    "guestcastcredits": {"episode", "character"},
}
MAX_EMBEDDED_ITEMS = 600     # embedded lists above this are truncated (and flagged) rather than shipped whole
SINCE = ("day", "week", "month")


def positive_id(value, name: str = "id") -> int:
    try:
        n = int(str(value).strip())
    except (TypeError, ValueError):
        raise ParamError(f"{name} must be a positive integer") from None
    if not 1 <= n <= MAX_ID:
        raise ParamError(f"{name} must be between 1 and {MAX_ID}")
    return n


def page_number(value, name: str = "page") -> int:
    try:
        n = int(value)
    except (TypeError, ValueError):
        raise ParamError(f"{name} must be a non-negative integer") from None
    if not 0 <= n <= 100_000:
        raise ParamError(f"{name} must be between 0 and 100000")
    return n


def iso_date(value, name: str = "date") -> str:
    text = str(value)
    try:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
            raise ValueError(text)
        return date.fromisoformat(text).isoformat()
    except ValueError:
        raise ParamError(f"{name} must be a real calendar date in YYYY-MM-DD form") from None


def country_code(value, allow_global: bool = False) -> str:
    """ISO 3166-1 alpha-2 code. An empty string means the global schedule, only where the endpoint allows it."""
    v = (value or "").strip().upper()
    if not v and allow_global:
        return ""
    if not re.fullmatch(r"[A-Z]{2}", v):
        raise ParamError("country must be a two-letter ISO code")
    return v


def search_text(value, name: str = "q", minimum: int = 1, maximum: int = 100) -> str:
    v = re.sub(r"\s+", " ", (value or "")).strip()
    if len(v) < minimum:
        raise ParamError(f"{name} must be at least {minimum} character{'s' if minimum != 1 else ''}")
    if len(v) > maximum:
        raise ParamError(f"{name} must be at most {maximum} characters")
    if any(ord(c) < 32 for c in v):
        raise ParamError(f"{name} contains control characters")
    return v


def since(value: str | None) -> str | None:
    if value in (None, ""):
        return None
    if value not in SINCE:
        raise ParamError("since must be one of: " + ", ".join(SINCE))
    return value


def embeds(resource: str, value) -> list[str]:
    """Validate an embed request (comma separated or list) against the resource's vocabulary."""
    items = value if isinstance(value, (list, tuple)) else [p for p in str(value or "").split(",")]
    out: list[str] = []
    for item in items:
        item = str(item).strip().lower()
        if not item:
            continue
        if item not in EMBEDS[resource]:
            raise ParamError(f"cannot embed '{item}' on a {resource}; allowed: " + ", ".join(sorted(EMBEDS[resource])))
        if item not in out:
            out.append(item)
    return out


def external_id(kind: str, value) -> str:
    v = str(value or "").strip()
    if kind == "imdb":
        if not IMDB_RE.match(v):
            raise ParamError("imdb must look like tt0944947")
    elif kind in ("thetvdb", "tvrage"):
        if not (v.isdigit() and 1 <= int(v) <= MAX_ID):
            raise ParamError(f"{kind} must be a positive integer")
    else:
        raise ParamError("lookup requires one of imdb, thetvdb or tvrage")
    return v


def safe_link(url: str | None) -> str | None:
    """Return the URL only if it is an https link on a TVmaze host (used before following embedded/related links)."""
    if not isinstance(url, str):
        return None
    try:
        u = urlparse(url)
    except ValueError:
        return None
    if u.scheme != "https" or (u.hostname or "").lower() not in TVMAZE_HOSTS or u.username or u.password:
        return None
    return url


def safe_image(url: str | None) -> str | None:
    """Artwork URLs must be https on a TVmaze host; anything else is dropped rather than rendered."""
    return safe_link(url)


def endpoint_template(path: str) -> str:
    """Collapse numeric ids so per-endpoint statistics have bounded cardinality: /shows/82/cast -> /shows/:id/cast."""
    return re.sub(r"/\d+(?=/|$)", "/:id", path.split("?")[0])


_HREF_ID = re.compile(r"^https://api\.tvmaze\.com/(shows|characters|episodes|people|seasons)/(\d+)$")


def href_id(link: dict | None, kind: str) -> int | None:
    """Id from a related-resource link, only if it is a genuine https TVmaze API URL of the expected kind."""
    href = safe_link((link or {}).get("href"))
    m = _HREF_ID.match(href or "")
    return int(m.group(2)) if m and m.group(1) == kind else None
