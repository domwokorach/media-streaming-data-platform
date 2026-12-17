"""Per-session context shared by every page: configuration, identity and services.

Configuration comes only from environment variables on the dashboard server. Nothing
here reads or shows secret values.
"""

import os
from dataclasses import dataclass
from pathlib import Path

import streamlit as st

from catalog.policy import DEFAULT_POLICY, Policy, load_policy
from catalog.provisioning import DEFAULT_DB, Identity, ProvisioningService, Status
from catalog.registry import DEFAULT_CATALOGUE, Entry, load_catalogue, products

ROOT = Path(__file__).resolve().parents[1]
ENVIRONMENTS = ("dev", "staging", "prod")
VIEWER = "Viewer (read-only)"


@dataclass(frozen=True)
class Settings:
    events_db: str
    api_url: str
    platform_db: Path
    policy_path: Path
    catalogue_dir: Path
    mode: str  # "demo" or "production"
    dev_tools: bool

    @property
    def demo(self) -> bool:
        return self.mode == "demo"


def settings() -> Settings:
    mode = os.getenv("PLATFORM_MODE", "demo").strip().lower()
    return Settings(
        events_db=os.getenv("SQLITE_PATH", str(ROOT / "var" / "events.db")),
        api_url=os.getenv("DASHBOARD_API_URL", "http://127.0.0.1:8000"),
        platform_db=Path(os.getenv("PLATFORM_DB", str(DEFAULT_DB))),
        policy_path=Path(os.getenv("PLATFORM_POLICY", str(DEFAULT_POLICY))),
        catalogue_dir=Path(os.getenv("PLATFORM_CATALOGUE", str(DEFAULT_CATALOGUE))),
        mode=mode if mode in ("demo", "production") else "demo",
        dev_tools=mode != "production" or os.getenv("PLATFORM_DEV_TOOLS", "") == "true",
    )


@st.cache_resource(ttl=60, show_spinner=False)
def policy(path: str) -> Policy:
    return load_policy(path)


@st.cache_data(ttl=30, show_spinner=False)
def _catalogue(directory: str, policy_path: str) -> list[Entry]:
    return load_catalogue(directory, policy(policy_path))


def catalogue() -> list[Entry]:
    config = settings()
    return _catalogue(str(config.catalogue_dir), str(config.policy_path))


def service() -> ProvisioningService:
    config = settings()
    return ProvisioningService(policy(str(config.policy_path)), config.platform_db,
                               products(catalogue()))


def demo_identities(current: Policy) -> list[str]:
    names = {m for members in current.teams.values() for m in members}
    names |= set(current.approvers) | set(current.platform_admins)
    return [VIEWER, *sorted(names)]


def _signed_in_user() -> Identity | None:
    """Identity from Streamlit's OIDC login, when [auth] is configured in secrets.toml."""
    try:
        if st.user.is_logged_in:
            return Identity(str(st.user.get("email") or st.user.get("name")), source="oidc")
    except (AttributeError, KeyError, Exception):  # auth not configured
        return None
    return None


def identity() -> Identity | None:
    """The caller. ``None`` means read-only."""
    user = _signed_in_user()
    if user is not None:
        return user
    if settings().demo:
        name = st.session_state.get("demo_identity", VIEWER)
        if name and name != VIEWER:
            return Identity(name, authenticated=True, source="demo")
    return None


def environment() -> str:
    return st.session_state.get("environment", "dev")


def roles(actor: Identity | None) -> list[str]:
    svc = service()
    if actor is None:
        return ["viewer"]
    found = sorted(f"member of {t}" for t in svc.policy.team_of(actor.name))
    if svc.is_approver(actor):
        found.append("approver")
    if svc.is_admin(actor):
        found.append("platform admin")
    return found or ["no team"]


@dataclass(frozen=True)
class Notice:
    level: str  # "error", "warning" or "info"
    message: str
    page: str  # url_path of the page to open


def notifications(svc: ProvisioningService, actor: Identity | None, data: dict | None,
                  entries: list[Entry], api_reachable: bool | None) -> list[Notice]:
    notices: list[Notice] = []
    for request in svc.requests():
        if request.status == Status.PENDING_APPROVAL and svc.is_approver(actor) and (
            actor.name != request.requested_by and actor.name not in request.approvals
        ):
            notices.append(Notice("warning", f"{request.product} ({request.environment}) is "
                                  "waiting for your approval.", "self-service"))
        if request.status == Status.DECOMMISSIONING and svc.is_approver(actor) and (
            actor.name != request.requested_by
        ):
            notices.append(Notice("warning", f"Decommissioning of {request.product} "
                                  f"({request.environment}) needs approval.", "self-service"))
        if request.status == Status.DRAFT and actor and actor.name == request.requested_by:
            notices.append(Notice("info", f"Changes were requested on {request.product}.",
                                  "self-service"))
        if request.status == Status.FAILED:
            notices.append(Notice("error", f"Deployment of {request.product} "
                                  f"({request.environment}) failed.", "deployments"))
    invalid = [e.name for e in entries if not e.result.ok]
    if invalid:
        notices.append(Notice("error", f"{len(invalid)} catalogue manifest(s) are invalid: "
                              f"{', '.join(invalid)}.", "data-products"))
    if data and data.get("ready"):
        if data["pending"]:
            notices.append(Notice("warning", f"{data['pending']:,} event(s) are waiting in the "
                                  "local inbox. Run make process.", "pipelines"))
        if data["rejected"]:
            notices.append(Notice("info", f"{data['rejected']:,} event(s) were rejected by the "
                                  "event contract.", "pipelines"))
    if api_reachable is False:
        notices.append(Notice("warning", "The ingestion API is not reachable.", "observability"))
    return notices


@st.cache_data(ttl=15, show_spinner=False)
def api_probe(url: str):
    from dashboard.adapters.local import probe_api

    return probe_api(url)


@st.cache_data(ttl=5, show_spinner=False)
def events_snapshot(db: str) -> dict:
    from dashboard.queries import snapshot

    return snapshot(db)
