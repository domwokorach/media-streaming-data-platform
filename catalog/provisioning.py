"""Provisioning requests: lifecycle, authorisation, conflict control and audit.

This is the trusted backend behind both the dashboard and the CLI. Every action
re-validates input and checks the caller's identity here; a confirmation in the
browser is never sufficient on its own.

The service never runs Terraform or shell commands. Local requests end in a dry
run (a plan preview recorded as a deployment). Real changes are planned and
applied by the provision-data-product GitHub Actions workflow; a platform admin
then records that run as deployment evidence. Only that evidence can make a
product Active.
"""

import os
import re
import sqlite3
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import StrEnum
from pathlib import Path
from uuid import uuid4

import yaml

from .manifest import DataProduct, to_yaml
from .policy import ROOT, Policy
from .sanitise import sanitise
from .terraform import planned_resources, state_prefix
from .validation import Issue, validate_text

DEFAULT_DB = Path(os.getenv("PLATFORM_DB", ROOT / "var" / "platform.db"))
RUN_URL = re.compile(r"^https://github\.com/[\w.-]+/[\w.-]+/actions/runs/\d+(/attempts/\d+)?$")
COMMIT_SHA = re.compile(r"^[0-9a-f]{40}$")


class Status(StrEnum):
    DRAFT = "draft"
    VALIDATED = "validated"
    PENDING_APPROVAL = "pending_approval"
    APPROVED = "approved"
    PROVISIONING = "provisioning"
    ACTIVE = "active"
    DEGRADED = "degraded"
    FAILED = "failed"
    DECOMMISSIONING = "decommissioning"
    ARCHIVED = "archived"
    UNKNOWN = "unknown"


# Allowed transitions: action -> (from states, to state).
TRANSITIONS: dict[str, tuple[frozenset[Status], Status]] = {
    "submit": (frozenset({Status.VALIDATED}), Status.PENDING_APPROVAL),
    "approve": (frozenset({Status.PENDING_APPROVAL}), Status.APPROVED),
    "request_changes": (frozenset({Status.PENDING_APPROVAL}), Status.DRAFT),
    "revise": (frozenset({Status.DRAFT, Status.VALIDATED}), Status.VALIDATED),
    "withdraw": (frozenset({Status.DRAFT, Status.VALIDATED, Status.PENDING_APPROVAL}),
                 Status.ARCHIVED),
    "start_deployment": (frozenset({Status.APPROVED, Status.FAILED}), Status.PROVISIONING),
    "deployment_succeeded": (frozenset({Status.PROVISIONING}), Status.ACTIVE),
    "deployment_failed": (frozenset({Status.PROVISIONING}), Status.FAILED),
    "mark_degraded": (frozenset({Status.ACTIVE}), Status.DEGRADED),
    "mark_recovered": (frozenset({Status.DEGRADED}), Status.ACTIVE),
    "request_decommission": (
        frozenset({Status.APPROVED, Status.ACTIVE, Status.DEGRADED, Status.FAILED}),
        Status.DECOMMISSIONING),
    "archive": (frozenset({Status.DECOMMISSIONING}), Status.ARCHIVED),
}
# A product/environment may have only one request in these states at a time.
OPEN_STATES = frozenset({Status.DRAFT, Status.VALIDATED, Status.PENDING_APPROVAL,
                         Status.APPROVED, Status.PROVISIONING, Status.DECOMMISSIONING})


class ProvisioningError(Exception):
    """A request that is invalid, conflicting or not allowed in its current state."""


class NotAuthorised(ProvisioningError):
    """The caller is not allowed to perform this action."""


@dataclass(frozen=True)
class Identity:
    name: str
    authenticated: bool = True
    source: str = "local"


@dataclass(frozen=True)
class Request:
    id: str
    product: str
    environment: str
    owner: str
    kind: str
    status: Status
    manifest: str
    requested_by: str
    created_at: str
    updated_at: str
    approvals: tuple[str, ...] = ()

    def model(self) -> DataProduct:
        return DataProduct.model_validate(yaml.safe_load(self.manifest))


@dataclass(frozen=True)
class Deployment:
    id: str
    request_id: str
    product: str
    environment: str
    mode: str
    status: str
    commit_sha: str | None
    workflow: str | None
    run_url: str | None
    plan_ref: str | None
    started_at: str
    finished_at: str | None
    log: str

    @property
    def duration_seconds(self) -> float | None:
        if not self.finished_at:
            return None
        start = datetime.fromisoformat(self.started_at)
        return (datetime.fromisoformat(self.finished_at) - start).total_seconds()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


SCHEMA = """
CREATE TABLE IF NOT EXISTS requests (
    id TEXT PRIMARY KEY, product TEXT NOT NULL, environment TEXT NOT NULL,
    owner TEXT NOT NULL, kind TEXT NOT NULL, status TEXT NOT NULL, manifest TEXT NOT NULL,
    requested_by TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS approvals (
    request_id TEXT NOT NULL REFERENCES requests(id), approver TEXT NOT NULL,
    decided_at TEXT NOT NULL, PRIMARY KEY (request_id, approver)
);
CREATE TABLE IF NOT EXISTS deployments (
    id TEXT PRIMARY KEY, request_id TEXT NOT NULL REFERENCES requests(id),
    product TEXT NOT NULL, environment TEXT NOT NULL, mode TEXT NOT NULL, status TEXT NOT NULL,
    commit_sha TEXT, workflow TEXT, run_url TEXT, plan_ref TEXT,
    started_at TEXT NOT NULL, finished_at TEXT, log TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS audit (
    seq INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, actor TEXT NOT NULL,
    action TEXT NOT NULL, request_id TEXT, detail TEXT NOT NULL DEFAULT ''
);
CREATE TRIGGER IF NOT EXISTS audit_append_only_update BEFORE UPDATE ON audit
BEGIN SELECT RAISE(ABORT, 'audit log is append-only'); END;
CREATE TRIGGER IF NOT EXISTS audit_append_only_delete BEFORE DELETE ON audit
BEGIN SELECT RAISE(ABORT, 'audit log is append-only'); END;
"""


class ProvisioningService:
    def __init__(self, policy: Policy, db_path: str | Path = DEFAULT_DB,
                 catalogue: list[DataProduct] | None = None):
        self.policy = policy
        self.db_path = Path(db_path)
        self.catalogue = catalogue or []

    # Storage -------------------------------------------------------------------------

    @contextmanager
    def _write(self):
        """One serialised write transaction; BEGIN IMMEDIATE prevents racing requests."""
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.db_path, timeout=10, isolation_level=None)) as db:
            db.row_factory = sqlite3.Row
            db.executescript(SCHEMA)
            db.execute("BEGIN IMMEDIATE")
            try:
                yield db
                db.execute("COMMIT")
            except BaseException:
                db.execute("ROLLBACK")
                raise

    @contextmanager
    def _read(self):
        if not self.db_path.is_file():
            yield None
            return
        uri = self.db_path.resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True, timeout=5)) as db:
            db.row_factory = sqlite3.Row
            tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            yield db if "requests" in tables else None

    @staticmethod
    def _audit(db, actor: Identity, action: str, request_id: str | None, detail: str = ""):
        db.execute("INSERT INTO audit (at, actor, action, request_id, detail) VALUES (?,?,?,?,?)",
                   (_now(), actor.name, action, request_id, sanitise(detail)))

    @staticmethod
    def _row_to_request(db, row) -> Request:
        approvals = tuple(r[0] for r in db.execute(
            "SELECT approver FROM approvals WHERE request_id=? ORDER BY decided_at", (row["id"],)))
        return Request(**{k: row[k] for k in row.keys() if k != "status"},
                       status=Status(row["status"]), approvals=approvals)

    def _load(self, db, request_id: str) -> Request:
        row = db.execute("SELECT * FROM requests WHERE id=?", (request_id,)).fetchone()
        if row is None:
            raise ProvisioningError(f"request {request_id} does not exist")
        return self._row_to_request(db, row)

    def _transition(self, db, request: Request, action: str, actor: Identity,
                    detail: str = "") -> Status:
        allowed, target = TRANSITIONS[action]
        if request.status not in allowed:
            raise ProvisioningError(
                f"cannot {action.replace('_', ' ')} a request that is {request.status.value}")
        db.execute("UPDATE requests SET status=?, updated_at=? WHERE id=? AND status=?",
                   (target.value, _now(), request.id, request.status.value))
        self._audit(db, actor, action, request.id,
                    f"{request.status.value} -> {target.value}. {detail}".strip())
        return target

    # Authorisation -------------------------------------------------------------------

    def _require_authenticated(self, actor: Identity | None) -> Identity:
        if actor is None or not actor.authenticated or not actor.name:
            raise NotAuthorised("sign in before changing data products")
        return actor

    def is_admin(self, actor: Identity | None) -> bool:
        return bool(actor and actor.authenticated and actor.name in self.policy.platform_admins)

    def is_approver(self, actor: Identity | None) -> bool:
        return bool(actor and actor.authenticated and actor.name in self.policy.approvers)

    def can_request_for(self, actor: Identity | None, owner: str) -> bool:
        return bool(actor and actor.authenticated and (
            owner in self.policy.team_of(actor.name) or self.is_admin(actor)))

    def _require_owner(self, actor: Identity | None, owner: str) -> Identity:
        actor = self._require_authenticated(actor)
        if not self.can_request_for(actor, owner):
            raise NotAuthorised(f"{actor.name} is not a member of {owner} or a platform admin")
        return actor

    def _require_approver(self, actor: Identity | None, request: Request) -> Identity:
        actor = self._require_authenticated(actor)
        if not self.is_approver(actor):
            raise NotAuthorised(f"{actor.name} is not an approver")
        if actor.name == request.requested_by:
            raise NotAuthorised("requesters cannot approve their own requests")
        return actor

    def _require_admin(self, actor: Identity | None) -> Identity:
        actor = self._require_authenticated(actor)
        if not self.is_admin(actor):
            raise NotAuthorised(f"{actor.name} is not a platform admin")
        return actor

    # Queries -------------------------------------------------------------------------

    def requests(self, environment: str | None = None, product: str | None = None) -> list[Request]:
        with self._read() as db:
            if db is None:
                return []
            sql, params = "SELECT * FROM requests WHERE 1=1", []
            if environment:
                sql, params = sql + " AND environment=?", [*params, environment]
            if product:
                sql, params = sql + " AND product=?", [*params, product]
            rows = db.execute(sql + " ORDER BY updated_at DESC, id", params).fetchall()
            return [self._row_to_request(db, r) for r in rows]

    def get(self, request_id: str) -> Request:
        with self._read() as db:
            if db is None:
                raise ProvisioningError(f"request {request_id} does not exist")
            return self._load(db, request_id)

    def deployments(self, environment: str | None = None,
                    request_id: str | None = None) -> list[Deployment]:
        with self._read() as db:
            if db is None:
                return []
            sql, params = "SELECT * FROM deployments WHERE 1=1", []
            if environment:
                sql, params = sql + " AND environment=?", [*params, environment]
            if request_id:
                sql, params = sql + " AND request_id=?", [*params, request_id]
            rows = db.execute(sql + " ORDER BY started_at DESC", params).fetchall()
            return [Deployment(**dict(r)) for r in rows]

    def audit_log(self, limit: int = 100) -> list[dict]:
        with self._read() as db:
            if db is None:
                return []
            return [dict(r) for r in db.execute(
                "SELECT * FROM audit ORDER BY seq DESC LIMIT ?", (limit,))]

    def product_status(self, name: str, environment: str) -> tuple[Status, Request | None]:
        """Status backed by recorded requests and deployments.

        A catalogue manifest with no request is only Validated. While a change request is
        open, a product that is already Active (or Degraded) keeps that status.
        """
        found = self.requests(environment, name)
        if not found:
            return Status.VALIDATED, None
        latest = found[0]
        if latest.kind == "change" and latest.status in OPEN_STATES:
            for earlier in found[1:]:
                if earlier.status in (Status.ACTIVE, Status.DEGRADED):
                    return earlier.status, earlier
        return latest.status, latest

    def approvals_needed(self, request: Request) -> int:
        required = self.policy.environments[request.environment].approvals_required
        return max(0, required - len(request.approvals))

    # Commands ------------------------------------------------------------------------

    def validate(self, manifest_text: str, *, change: bool = False):
        """Schema, policy and duplicate checks shared by the form, the CLI and every command."""
        existing = [p for p in self.catalogue] + [
            r.model() for r in self.requests() if r.status in OPEN_STATES and r.kind == "create"
        ]
        result = validate_text(manifest_text, self.policy, existing)
        if change and result.product is not None:
            result.issues = [i for i in result.issues if "already exists" not in i.message]
        return result

    def create(self, manifest_text: str, actor: Identity | None, *,
               kind: str = "create") -> Request:
        if kind not in ("create", "change"):
            raise ProvisioningError("kind must be create or change")
        result = self.validate(manifest_text, change=kind == "change")
        if not result.ok:
            raise ProvisioningError("; ".join(f"{i.location}: {i.message}" for i in result.errors))
        product = result.product
        actor = self._require_owner(actor, product.metadata.owner)
        if kind == "change" and product.metadata.name not in {
            p.metadata.name for p in self.catalogue
        } and not self.requests(product.spec.environment, product.metadata.name):
            raise ProvisioningError(f"{product.metadata.name} is not registered; create it instead")
        with self._write() as db:
            self._check_conflict(db, product.metadata.name, product.spec.environment)
            request_id = uuid4().hex[:12]
            now = _now()
            db.execute("INSERT INTO requests VALUES (?,?,?,?,?,?,?,?,?,?)", (
                request_id, product.metadata.name, product.spec.environment,
                product.metadata.owner, kind, Status.VALIDATED.value, to_yaml(product),
                actor.name, now, now))
            self._audit(db, actor, "create", request_id,
                        f"{kind} {product.metadata.name} in {product.spec.environment}")
            return self._load(db, request_id)

    def _check_conflict(self, db, product: str, environment: str, ignore: str | None = None):
        placeholders = ",".join("?" * len(OPEN_STATES))
        row = db.execute(
            f"SELECT id, status FROM requests WHERE product=? AND environment=? "
            f"AND status IN ({placeholders}) AND id IS NOT ?",
            (product, environment, *[s.value for s in OPEN_STATES], ignore)).fetchone()
        if row:
            raise ProvisioningError(
                f"request {row['id']} for {product} in {environment} is already {row['status']}; "
                "finish or withdraw it first")

    def revise(self, request_id: str, manifest_text: str, actor: Identity | None) -> Request:
        with self._write() as db:
            request = self._load(db, request_id)
            actor = self._require_owner(actor, request.owner)
            result = self.validate(manifest_text, change=True)
            if not result.ok:
                raise ProvisioningError(
                    "; ".join(f"{i.location}: {i.message}" for i in result.errors))
            product = result.product
            if (product.metadata.name, product.spec.environment) != (
                    request.product, request.environment):
                raise ProvisioningError("a revision cannot change the product name or environment")
            self._transition(db, request, "revise", actor)
            db.execute("UPDATE requests SET manifest=?, owner=? WHERE id=?",
                       (to_yaml(product), product.metadata.owner, request_id))
            return self._load(db, request_id)

    def submit(self, request_id: str, actor: Identity | None) -> Request:
        with self._write() as db:
            request = self._load(db, request_id)
            actor = self._require_owner(actor, request.owner)
            # Re-validate: policy or the catalogue may have changed since creation.
            result = self.validate(request.manifest, change=True)
            if not result.ok:
                raise ProvisioningError(
                    "; ".join(f"{i.location}: {i.message}" for i in result.errors))
            self._transition(db, request, "submit", actor)
            return self._load(db, request_id)

    def approve(self, request_id: str, actor: Identity | None) -> Request:
        with self._write() as db:
            request = self._load(db, request_id)
            actor = self._require_approver(actor, request)
            if request.status != Status.PENDING_APPROVAL:
                raise ProvisioningError(f"cannot approve a request that is {request.status.value}")
            if actor.name in request.approvals:
                raise ProvisioningError(f"{actor.name} has already approved this request")
            db.execute("INSERT INTO approvals VALUES (?,?,?)", (request_id, actor.name, _now()))
            self._audit(db, actor, "approval", request_id)
            request = self._load(db, request_id)
            if self.approvals_needed(request) == 0:
                self._transition(db, request, "approve", actor,
                                 f"{len(request.approvals)} approval(s)")
            return self._load(db, request_id)

    def request_changes(self, request_id: str, actor: Identity | None, comment: str) -> Request:
        if not comment.strip():
            raise ProvisioningError("explain what needs to change")
        with self._write() as db:
            request = self._load(db, request_id)
            actor = self._require_approver(actor, request)
            self._transition(db, request, "request_changes", actor, comment[:500])
            db.execute("DELETE FROM approvals WHERE request_id=?", (request_id,))
            return self._load(db, request_id)

    def withdraw(self, request_id: str, actor: Identity | None) -> Request:
        with self._write() as db:
            request = self._load(db, request_id)
            actor = self._require_owner(actor, request.owner)
            self._transition(db, request, "withdraw", actor)
            return self._load(db, request_id)

    def dry_run(self, request_id: str, actor: Identity | None) -> Deployment:
        """Record a plan preview for an approved request. Changes no infrastructure."""
        with self._write() as db:
            request = self._load(db, request_id)
            actor = self._require_authenticated(actor)
            if not (self.can_request_for(actor, request.owner) or self.is_approver(actor)):
                raise NotAuthorised(f"{actor.name} cannot run deployments for {request.owner}")
            if request.status != Status.APPROVED:
                raise ProvisioningError("only approved requests can be dry-run")
            product = request.model()
            lines = [f"Dry run for {product.metadata.name} ({product.spec.environment}).",
                     f"Project: {self.policy.project_for(product)}",
                     f"State prefix: {state_prefix(product)}",
                     "Planned resources (preview, not terraform plan output):"]
            lines += [f"  + {r.address}: {r.detail}" for r in planned_resources(product, self.policy)]
            lines.append("No infrastructure was changed. Apply runs only in the "
                         "provision-data-product workflow after environment approval.")
            deployment_id = uuid4().hex[:12]
            now = _now()
            db.execute("INSERT INTO deployments VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", (
                deployment_id, request_id, request.product, request.environment, "dry_run",
                "dry_run_complete", None, None, None, None, now, now,
                sanitise("\n".join(lines))))
            self._audit(db, actor, "dry_run", request_id, f"deployment {deployment_id}")
            return Deployment(**dict(db.execute(
                "SELECT * FROM deployments WHERE id=?", (deployment_id,)).fetchone()))

    def record_deployment(self, request_id: str, actor: Identity | None, *, outcome: str,
                          run_url: str, commit_sha: str, workflow: str = "provision-data-product",
                          plan_ref: str | None = None, started_at: str | None = None,
                          finished_at: str | None = None, log: str = "") -> Deployment:
        """Record evidence from a real workflow run. Only platform admins may do this."""
        if outcome not in ("succeeded", "failed"):
            raise ProvisioningError("outcome must be succeeded or failed")
        if not RUN_URL.match(run_url):
            raise ProvisioningError("run_url must be a GitHub Actions run URL")
        if not COMMIT_SHA.match(commit_sha):
            raise ProvisioningError("commit_sha must be a full 40-character commit SHA")
        with self._write() as db:
            actor = self._require_admin(actor)
            request = self._load(db, request_id)
            if request.status in (Status.APPROVED, Status.FAILED):
                request = Request(**{**request.__dict__,
                                     "status": self._transition(db, request, "start_deployment",
                                                                actor)})
            elif request.status != Status.PROVISIONING:
                raise ProvisioningError(
                    f"cannot record a deployment for a request that is {request.status.value}")
            action = "deployment_succeeded" if outcome == "succeeded" else "deployment_failed"
            self._transition(db, request, action, actor, run_url)
            deployment_id = uuid4().hex[:12]
            db.execute("INSERT INTO deployments VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", (
                deployment_id, request_id, request.product, request.environment, "terraform",
                outcome, commit_sha, workflow, run_url, plan_ref, started_at or _now(),
                finished_at or _now(), sanitise(log)))
            return Deployment(**dict(db.execute(
                "SELECT * FROM deployments WHERE id=?", (deployment_id,)).fetchone()))

    def set_health(self, request_id: str, actor: Identity | None, *, degraded: bool,
                   reason: str) -> Request:
        with self._write() as db:
            actor = self._require_admin(actor)
            request = self._load(db, request_id)
            self._transition(db, request, "mark_degraded" if degraded else "mark_recovered",
                             actor, reason[:500])
            return self._load(db, request_id)

    def request_decommission(self, request_id: str, actor: Identity | None, *,
                             confirmation: str, reason: str) -> Request:
        """Destructive: needs the product name typed back, a reason and owner rights."""
        with self._write() as db:
            request = self._load(db, request_id)
            actor = self._require_owner(actor, request.owner)
            if confirmation != request.product:
                raise ProvisioningError("type the product name exactly to confirm decommissioning")
            if not reason.strip():
                raise ProvisioningError("give a reason for decommissioning")
            self._transition(db, request, "request_decommission", actor, reason[:500])
            db.execute("DELETE FROM approvals WHERE request_id=?", (request_id,))
            return self._load(db, request_id)

    def approve_decommission(self, request_id: str, actor: Identity | None) -> Request:
        """Archive after the environment's required number of approvals."""
        with self._write() as db:
            request = self._load(db, request_id)
            actor = self._require_approver(actor, request)
            if request.status != Status.DECOMMISSIONING:
                raise ProvisioningError("this request is not being decommissioned")
            if actor.name in request.approvals:
                raise ProvisioningError(f"{actor.name} has already approved this request")
            db.execute("INSERT INTO approvals VALUES (?,?,?)", (request_id, actor.name, _now()))
            self._audit(db, actor, "decommission_approval", request_id)
            request = self._load(db, request_id)
            if self.approvals_needed(request) == 0:
                self._transition(db, request, "archive", actor,
                                 "Catalogue entry archived. Data is retained: datasets are "
                                 "deletion protected and need a reviewed break-glass change.")
            return self._load(db, request_id)


def issue_summary(issues: list[Issue]) -> str:
    return "\n".join(f"{i.severity}: {i.location}: {i.message}" for i in issues)
