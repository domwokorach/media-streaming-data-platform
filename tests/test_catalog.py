import copy
from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from catalog.manifest import DataProduct, load
from catalog.validate import main

ROOT = Path(__file__).resolve().parents[1]
PRODUCT = ROOT / "catalogue" / "products" / "audience-analytics.yaml"
BASE = yaml.safe_load(PRODUCT.read_text())


def changed(path: str, value):
    document = copy.deepcopy(BASE)
    *parents, key = path.split(".")
    target = document
    for part in parents:
        target = target[part]
    if value is None:
        del target[key]
    else:
        target[key] = value
    return document


def test_repository_manifest_is_valid():
    product = load(PRODUCT)
    assert product.metadata.name == "audience-analytics"
    assert product.spec.infrastructure.bigquery.retention_days == 30


@pytest.mark.parametrize(
    "path,value",
    [
        ("apiVersion", "platform/v2"),
        ("kind", "Pipeline"),
        ("metadata.name", "Audience Analytics"),
        ("metadata.owner", None),
        ("spec.environment", "production"),
        ("spec.region", "London"),
        ("spec.infrastructure.bigquery.dataset", "audience-analytics"),
        ("spec.infrastructure.bigquery.retention_days", 0),
        ("spec.infrastructure.bigquery.retention_days", "30"),
        ("spec.infrastructure.pubsub.topic", "google-events"),
        ("spec.infrastructure.pubsub.topic", "ab"),
        ("spec.governance.classification", "secret"),
        ("spec.governance.contains_personal_data", "no"),
        ("spec.monitoring.availability_target", 100),
        ("spec.monitoring.freshness_target_minutes", 0),
        ("spec.access.readers", ["allUsers"]),
        ("spec.access.writers", ["data-engineers", "data-engineers"]),
        ("spec.unexpected", True),
    ],
)
def test_invalid_manifest_rejected(path, value):
    with pytest.raises(ValidationError):
        DataProduct.model_validate(changed(path, value))


def test_personal_data_requires_restricted_classification():
    document = changed("spec.governance.contains_personal_data", True)
    with pytest.raises(ValidationError, match="confidential or restricted"):
        DataProduct.model_validate(document)
    document["spec"]["governance"]["classification"] = "restricted"
    assert DataProduct.model_validate(document).spec.governance.contains_personal_data


def test_cli_reports_valid_and_invalid_files(tmp_path, capsys):
    bad = tmp_path / "bad.yaml"
    bad.write_text(yaml.safe_dump(changed("spec.environment", "qa")))
    empty = tmp_path / "empty.yaml"
    empty.write_text("")
    assert main([str(PRODUCT)]) == 0
    assert main([str(PRODUCT), str(bad), str(empty)]) == 1
    output = capsys.readouterr()
    assert "valid: " in output.out
    assert "spec.environment" in output.err
    assert "must be a YAML mapping" in output.err
