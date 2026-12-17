"""Request lifecycle, approvals, conflicts, deployment evidence and audit."""

import sqlite3

import pytest

from catalog.manifest import DataProduct, compact_document, compact_yaml
from catalog.policy import default_policy
from catalog.provisioning import (
    Identity,
    NotAuthorised,
    ProvisioningError,
    ProvisioningService,
    Status,
)
from catalog.registry import load_catalogue, products

ENGINEER = Identity("alex.engineer")
ENGINEER_2 = Identity("sam.engineer")
APPROVER = Identity("casey.platform")
ADMIN = Identity("morgan.platform")  # admin and approver
RUN = "https://github.com/example/media-streaming-data-platform/actions/runs/123456"
SHA = "a" * 40


def manifest(name="playback-quality", environment="dev", **extra):
    document = compact_document(name, "data-engineering", environment)
    text = compact_yaml(document)
    if environment == "prod":
        text = text.replace("  owner: data-engineering\n",
                            "  owner: data-engineering\n  domain: media\n  description: QoE\n")
        text = text.replace("  region: europe-west2\n",
                            "  region: europe-west2\n  project: media-streaming-prod\n")
    return text


@pytest.fixture
def service(tmp_path):
    catalogue = products(load_catalogue())
    return ProvisioningService(default_policy(), tmp_path / "platform.db", catalogue)


def approved(service, **kwargs):
    request = service.create(manifest(**kwargs), ENGINEER)
    service.submit(request.id, ENGINEER)
    return service.approve(request.id, APPROVER)


def test_dev_request_happy_path_to_active(service):
    request = service.create(manifest(), ENGINEER)
    assert request.status == Status.VALIDATED and request.kind == "create"
    assert service.submit(request.id, ENGINEER).status == Status.PENDING_APPROVAL
    request = service.approve(request.id, APPROVER)
    assert request.status == Status.APPROVED and request.approvals == ("casey.platform",)

    dry = service.dry_run(request.id, ENGINEER)
    assert dry.mode == "dry_run" and dry.status == "dry_run_complete"
    assert "No infrastructure was changed" in dry.log
    assert "google_bigquery_dataset" in dry.log
    # A dry run is not deployment evidence.
    assert service.product_status("playback-quality", "dev")[0] == Status.APPROVED

    deployment = service.record_deployment(request.id, ADMIN, outcome="succeeded",
                                           run_url=RUN, commit_sha=SHA, log="token=abc123")
    assert deployment.mode == "terraform" and deployment.log == "token=[REDACTED]"
    assert deployment.duration_seconds is not None
    status, latest = service.product_status("playback-quality", "dev")
    assert status == Status.ACTIVE and latest.id == request.id
    actions = [a["action"] for a in service.audit_log()][::-1]
    assert actions == ["create", "submit", "approval", "approve", "dry_run",
                       "start_deployment", "deployment_succeeded"]


def test_catalogue_product_without_requests_is_only_validated(service):
    assert service.product_status("audience-analytics", "dev") == (Status.VALIDATED, None)


def test_production_needs_two_distinct_approvers(service):
    request = service.create(manifest(environment="prod"), ENGINEER)
    service.submit(request.id, ENGINEER)
    request = service.approve(request.id, APPROVER)
    assert request.status == Status.PENDING_APPROVAL
    assert service.approvals_needed(request) == 1
    with pytest.raises(ProvisioningError, match="already approved"):
        service.approve(request.id, APPROVER)
    assert service.approve(request.id, ADMIN).status == Status.APPROVED


def test_unauthenticated_and_unauthorised_callers_are_rejected(service):
    with pytest.raises(NotAuthorised, match="sign in"):
        service.create(manifest(), None)
    with pytest.raises(NotAuthorised, match="sign in"):
        service.create(manifest(), Identity("alex.engineer", authenticated=False))
    with pytest.raises(NotAuthorised, match="not a member of data-engineering"):
        service.create(manifest(), Identity("riley.scientist"))
    request = service.create(manifest(), ENGINEER)
    with pytest.raises(NotAuthorised):
        service.submit(request.id, Identity("jordan.analyst"))
    service.submit(request.id, ENGINEER)
    with pytest.raises(NotAuthorised, match="not an approver"):
        service.approve(request.id, ENGINEER_2)
    assert service.get(request.id).status == Status.PENDING_APPROVAL


def test_requesters_cannot_approve_their_own_requests(service):
    request = service.create(manifest(), ADMIN)  # admins may request for any team
    service.submit(request.id, ADMIN)
    with pytest.raises(NotAuthorised, match="own requests"):
        service.approve(request.id, ADMIN)


def test_invalid_manifests_are_rejected_by_the_backend(service):
    bad = manifest().replace("bigquery: true", "bigquery: yes please")
    with pytest.raises(ProvisioningError, match="spec.infrastructure.bigquery"):
        service.create(bad, ENGINEER)
    with pytest.raises(ProvisioningError, match="already exists"):
        service.create(manifest(name="audience-analytics"), ENGINEER)


def test_conflicting_open_requests_are_blocked(service):
    service.create(manifest(), ENGINEER)
    with pytest.raises(ProvisioningError, match="already exists|already validated"):
        service.create(manifest(), ENGINEER_2)
    # The same name in another environment is independent.
    staging = manifest(environment="staging").replace(
        "  region: europe-west2\n", "  region: europe-west2\n  project: media-streaming-staging\n")
    assert service.create(staging, ENGINEER).environment == "staging"


def test_change_requests_need_a_registered_product(service):
    with pytest.raises(ProvisioningError, match="not registered"):
        service.create(manifest(name="brand-new"), ENGINEER, kind="change")
    catalogue_text = (
        manifest(name="audience-analytics").replace("bigquery: true\n", "bigquery: true\n"))
    change = service.create(catalogue_text, ENGINEER, kind="change")
    assert change.kind == "change" and change.status == Status.VALIDATED


def test_change_keeps_active_status_visible(service):
    request = approved(service)
    service.record_deployment(request.id, ADMIN, outcome="succeeded", run_url=RUN, commit_sha=SHA)
    change = service.create(manifest(), ENGINEER, kind="change")
    status, current = service.product_status("playback-quality", "dev")
    assert status == Status.ACTIVE and current.id == request.id and change.id != request.id


def test_request_changes_and_revise(service):
    request = service.create(manifest(), ENGINEER)
    service.submit(request.id, ENGINEER)
    with pytest.raises(ProvisioningError, match="explain"):
        service.request_changes(request.id, APPROVER, "  ")
    assert service.request_changes(request.id, APPROVER, "add a description").status == Status.DRAFT
    revised = manifest().replace("  owner: data-engineering\n",
                                 "  owner: data-engineering\n  description: Playback QoE\n")
    request = service.revise(request.id, revised, ENGINEER)
    assert request.status == Status.VALIDATED and "Playback QoE" in request.manifest
    with pytest.raises(ProvisioningError, match="cannot change the product name"):
        service.revise(request.id, manifest(name="other-name"), ENGINEER)


def test_invalid_transitions_are_refused(service):
    request = service.create(manifest(), ENGINEER)
    with pytest.raises(ProvisioningError, match="cannot approve"):
        service.approve(request.id, APPROVER)
    with pytest.raises(ProvisioningError, match="only approved"):
        service.dry_run(request.id, ENGINEER)
    with pytest.raises(ProvisioningError, match="cannot record"):
        service.record_deployment(request.id, ADMIN, outcome="succeeded", run_url=RUN,
                                  commit_sha=SHA)
    assert service.withdraw(request.id, ENGINEER).status == Status.ARCHIVED
    with pytest.raises(ProvisioningError, match="cannot submit"):
        service.submit(request.id, ENGINEER)


def test_deployment_evidence_is_admin_only_and_well_formed(service):
    request = approved(service)
    with pytest.raises(NotAuthorised, match="not a platform admin"):
        service.record_deployment(request.id, APPROVER, outcome="succeeded", run_url=RUN,
                                  commit_sha=SHA)
    with pytest.raises(ProvisioningError, match="GitHub Actions run URL"):
        service.record_deployment(request.id, ADMIN, outcome="succeeded",
                                  run_url="https://evil.example/runs/1", commit_sha=SHA)
    with pytest.raises(ProvisioningError, match="40-character"):
        service.record_deployment(request.id, ADMIN, outcome="succeeded", run_url=RUN,
                                  commit_sha="abc")
    service.record_deployment(request.id, ADMIN, outcome="failed", run_url=RUN, commit_sha=SHA)
    assert service.get(request.id).status == Status.FAILED
    # A failed deployment can be retried with new evidence.
    service.record_deployment(request.id, ADMIN, outcome="succeeded", run_url=RUN, commit_sha=SHA)
    assert service.get(request.id).status == Status.ACTIVE


def test_health_transitions(service):
    request = approved(service)
    service.record_deployment(request.id, ADMIN, outcome="succeeded", run_url=RUN, commit_sha=SHA)
    assert service.set_health(request.id, ADMIN, degraded=True, reason="backlog").status == "degraded"
    assert service.set_health(request.id, ADMIN, degraded=False, reason="ok").status == "active"
    with pytest.raises(NotAuthorised):
        service.set_health(request.id, ENGINEER, degraded=True, reason="x")


def test_decommissioning_is_confirmed_authorised_and_approved(service):
    request = approved(service)
    with pytest.raises(NotAuthorised):
        service.request_decommission(request.id, Identity("riley.scientist"),
                                     confirmation="playback-quality", reason="unused")
    with pytest.raises(ProvisioningError, match="type the product name"):
        service.request_decommission(request.id, ENGINEER, confirmation="yes", reason="unused")
    with pytest.raises(ProvisioningError, match="reason"):
        service.request_decommission(request.id, ENGINEER, confirmation="playback-quality",
                                     reason="")
    assert service.get(request.id).status == Status.APPROVED
    request = service.request_decommission(request.id, ENGINEER, confirmation="playback-quality",
                                           reason="replaced")
    assert request.status == Status.DECOMMISSIONING and request.approvals == ()
    with pytest.raises(NotAuthorised):
        service.approve_decommission(request.id, ENGINEER_2)
    assert service.approve_decommission(request.id, APPROVER).status == Status.ARCHIVED


def test_audit_log_is_append_only_and_sanitised(service, tmp_path):
    request = service.create(manifest(), ENGINEER)
    service.submit(request.id, ENGINEER)
    service.request_changes(request.id, APPROVER, "remove password=hunter2 from notes")
    assert "hunter2" not in str(service.audit_log())
    db = sqlite3.connect(service.db_path)
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        db.execute("DELETE FROM audit")
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        db.execute("UPDATE audit SET actor='someone-else'")
    db.close()


def test_reads_do_not_create_the_database(tmp_path):
    service = ProvisioningService(default_policy(), tmp_path / "missing.db")
    assert service.requests() == [] and service.deployments() == [] and service.audit_log() == []
    assert not (tmp_path / "missing.db").exists()


def test_stored_manifest_is_canonical(service):
    request = service.create(manifest(), ENGINEER)
    product = request.model()
    assert isinstance(product, DataProduct)
    assert "dataset: playback_quality" in request.manifest
