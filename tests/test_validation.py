"""Schema extensions, policy checks, duplicates and remediation messages."""

import copy
from pathlib import Path

import pytest
import yaml

from catalog.manifest import (
    DEFAULT_RETENTION_DAYS,
    DataProduct,
    compact_document,
    compact_yaml,
    parse_yaml,
    to_yaml,
)
from catalog.policy import default_policy, load_policy
from catalog.validation import ERROR, WARNING, validate_document, validate_text

ROOT = Path(__file__).resolve().parents[1]
DETAILED = yaml.safe_load((ROOT / "catalogue/products/audience-analytics.yaml").read_text())
POLICY = default_policy()

EXAMPLE = """apiVersion: platform/v1
kind: DataProduct

metadata:
  name: audience-analytics
  owner: data-engineering

spec:
  environment: dev
  region: europe-west2

  infrastructure:
    bigquery: true
    pubsub: true
    monitoring: true
    iam: true
"""


def doc(**changes):
    document = copy.deepcopy(DETAILED)
    for path, value in changes.items():
        *parents, key = path.split("__")
        target = document
        for part in parents:
            target = target.setdefault(part, {})
        if value is None:
            target.pop(key, None)
        else:
            target[key] = value
    return document


def locations(result):
    return {i.location for i in result.errors}


def test_documented_compact_example_is_generated_exactly():
    assert compact_yaml(compact_document()) == EXAMPLE


def test_compact_example_validates_and_expands():
    result = validate_text(EXAMPLE, POLICY)
    assert result.ok, result.issues
    product = result.product
    assert product.spec.infrastructure.bigquery.dataset == "audience_analytics"
    assert product.spec.infrastructure.bigquery.retention_days == DEFAULT_RETENTION_DAYS
    assert product.spec.infrastructure.pubsub.topic == "audience-analytics-events"
    assert product.spec.monitoring.enabled and product.spec.infrastructure.iam
    assert product.spec.governance.classification == "internal"
    # Missing description and domain are warnings outside production.
    assert {i.location for i in result.warnings} == {"metadata.description", "metadata.domain"}


def test_detailed_and_compact_forms_round_trip():
    product = DataProduct.model_validate(DETAILED)
    assert DataProduct.model_validate(yaml.safe_load(to_yaml(product))) == product
    compact = DataProduct.model_validate(yaml.safe_load(EXAMPLE))
    assert DataProduct.model_validate(compact.canonical()) == compact


def test_capability_can_be_turned_off_but_one_is_required():
    document = yaml.safe_load(EXAMPLE)
    document["spec"]["infrastructure"]["pubsub"] = False
    product = DataProduct.model_validate(document)
    assert product.spec.infrastructure.pubsub is None
    assert product.capabilities() == ["BigQuery", "Cloud Monitoring", "IAM"]
    document["spec"]["infrastructure"]["bigquery"] = False
    result = validate_document(document)
    assert "at least one data capability" in result.errors[0].message
    assert "bigquery" in result.errors[0].remediation


@pytest.mark.parametrize("control", ["monitoring", "iam"])
def test_required_controls_cannot_be_disabled(control):
    document = yaml.safe_load(EXAMPLE)
    document["spec"]["infrastructure"][control] = False
    result = validate_document(document)
    assert locations(result) == {f"spec.infrastructure.{control}"}
    assert "cannot be disabled" in result.errors[0].message
    assert "set it to true" in result.errors[0].remediation


def test_monitoring_block_cannot_be_disabled():
    result = validate_document(doc(spec__monitoring__enabled=False))
    assert locations(result) == {"spec.monitoring.enabled"}


@pytest.mark.parametrize("capability,label", [("storage", "Cloud Storage"), ("dataflow", "Dataflow")])
def test_unsupported_capabilities_are_rejected_not_ignored(capability, label):
    document = yaml.safe_load(EXAMPLE)
    document["spec"]["infrastructure"][capability] = True
    result = validate_document(document)
    assert f"{label} provisioning is not supported" in result.errors[0].message
    document["spec"]["infrastructure"][capability] = False
    assert validate_document(document).ok


@pytest.mark.parametrize("value", ["yes", 1, "true"])
def test_infrastructure_flags_must_be_booleans(value):
    document = yaml.safe_load(EXAMPLE)
    document["spec"]["infrastructure"]["monitoring"] = value
    assert not validate_document(document).ok


def test_unknown_fields_get_actionable_remediation():
    result = validate_document(doc(spec__infrastructure__bigqeury=True))
    issue = result.errors[0]
    assert issue.location == "spec.infrastructure.bigqeury"
    assert "check the spelling" in issue.remediation


def test_naming_convention_errors_explain_the_convention():
    result = validate_document(doc(metadata__name="Audience_Analytics"))
    assert "lowercase letters, digits and hyphens" in result.errors[0].remediation


def test_unsupported_api_version_lists_supported_value():
    result = validate_document(doc(apiVersion="platform/v2"))
    assert "platform/v1" in result.errors[0].remediation


@pytest.mark.parametrize(
    "changes,location",
    [
        ({"metadata__owner": "marketing"}, "metadata.owner"),
        ({"spec__region": "us-central1"}, "spec.region"),
        ({"spec__project": "someone-elses-project"}, "spec.project"),
        ({"spec__access__readers": ["everyone-at-work"]}, "spec.access.readers.0"),
        ({"spec__infrastructure__bigquery__retention_days": 3000}, "spec.infrastructure.bigquery.retention_days"),
    ],
)
def test_policy_violations(changes, location):
    result = validate_document(doc(**changes), POLICY)
    assert result.product is not None  # well formed, but not allowed here
    assert location in locations(result)
    assert all(i.remediation for i in result.errors)


def test_restricted_data_has_a_shorter_retention_limit():
    document = doc(spec__governance__classification="restricted",
                   spec__infrastructure__bigquery__retention_days=730)
    assert "spec.infrastructure.bigquery.retention_days" in locations(validate_document(document, POLICY))
    document["spec"]["infrastructure"]["bigquery"]["retention_days"] = 365
    assert validate_document(document, POLICY).ok


def test_production_requires_description_domain_and_non_public_data():
    document = yaml.safe_load(EXAMPLE)
    document["spec"]["environment"] = "prod"
    result = validate_document(document, POLICY)
    assert locations(result) == {"metadata.description", "metadata.domain"}
    document["metadata"].update(description="x", domain="media")
    assert validate_document(document, POLICY).ok
    document["spec"]["governance"] = {"classification": "public"}
    assert "spec.governance.classification" in locations(validate_document(document, POLICY))


def test_duplicate_names_and_resources_in_the_same_environment():
    existing = [DataProduct.model_validate(DETAILED)]
    same = validate_document(DETAILED, POLICY, existing)
    assert "already exists" in same.errors[0].message
    other = doc(metadata__name="audience-copy")
    clash = validate_document(other, POLICY, existing)
    assert {"spec.infrastructure.bigquery.dataset", "spec.infrastructure.pubsub.topic"} == locations(clash)
    staging = doc(spec__environment="staging", spec__project="media-streaming-staging")
    assert validate_document(staging, POLICY, existing).ok


def test_unsafe_and_oversized_yaml_is_rejected():
    result = validate_text("!!python/object/apply:os.system ['echo pwned']")
    assert not result.ok and result.errors[0].location == "(document)"
    assert not validate_text("- just\n- a list\n").ok
    assert not validate_text("key: [unclosed").ok
    with pytest.raises(ValueError, match="larger than"):
        parse_yaml("a: " + "x" * 70_000)


def test_policy_file_must_be_complete(tmp_path):
    bad = tmp_path / "policy.yaml"
    policy = yaml.safe_load((ROOT / "catalogue/policy.yaml").read_text())
    del policy["environments"]["prod"]
    bad.write_text(yaml.safe_dump(policy))
    with pytest.raises(ValueError, match="environments"):
        load_policy(bad)
    policy = yaml.safe_load((ROOT / "catalogue/policy.yaml").read_text())
    policy["principals"]["everyone"] = "allUsers"
    bad.write_text(yaml.safe_dump(policy))
    with pytest.raises(ValueError, match="group, user or service account"):
        load_policy(bad)


def test_warning_and_error_severities():
    assert {ERROR, WARNING} == {"error", "warning"}
