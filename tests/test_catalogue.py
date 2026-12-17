"""Catalogue loading, search and filtering."""

from pathlib import Path

import yaml

from catalog.manifest import compact_document
from catalog.policy import default_policy
from catalog.registry import load_catalogue, products, search

ROOT = Path(__file__).resolve().parents[1]


def write(directory: Path, name: str, **meta):
    document = compact_document(name, meta.pop("owner", "data-engineering"),
                                meta.pop("environment", "dev"))
    document["metadata"].update(meta)
    (directory / f"{name}.yaml").write_text(yaml.safe_dump(document))


def test_repository_catalogue_is_valid():
    entries = load_catalogue(policy=default_policy())
    assert [e.name for e in entries] == ["audience-analytics"]
    assert all(e.result.ok for e in entries)


def test_search_and_filters(tmp_path):
    write(tmp_path, "audience-analytics", description="Viewing analytics", domain="media")
    write(tmp_path, "ad-revenue", description="Advertising revenue", domain="advertising",
          owner="data-science")
    write(tmp_path, "churn-model", environment="staging", owner="data-science")
    (tmp_path / "broken.yaml").write_text("not: [valid")
    entries = load_catalogue(tmp_path)
    assert len(entries) == 4 and len(products(entries)) == 3

    assert [e.name for e in search(entries, "REVENUE")] == ["ad-revenue"]
    assert [e.name for e in search(entries, "", owner="data-science")] == [
        "ad-revenue", "churn-model"]
    assert [e.name for e in search(entries, "", environment="staging")] == ["churn-model"]
    assert [e.name for e in search(entries, "", domain="media")] == ["audience-analytics"]
    assert search(entries, "nothing-matches") == []
    # Invalid files stay discoverable by name, so owners can fix them.
    assert [e.name for e in search(entries, "broken")] == ["broken"]
    assert search(entries, "broken", owner="data-science") == []


def test_policy_and_file_name_issues_are_reported(tmp_path):
    write(tmp_path, "mismatched")
    (tmp_path / "mismatched.yaml").rename(tmp_path / "other-name.yaml")
    write(tmp_path, "wrong-region")
    document = yaml.safe_load((tmp_path / "wrong-region.yaml").read_text())
    document["spec"]["region"] = "us-east1"
    (tmp_path / "wrong-region.yaml").write_text(yaml.safe_dump(document))
    entries = {e.path.stem: e for e in load_catalogue(tmp_path, default_policy())}
    assert "file name" in entries["other-name"].result.issues[-1].message
    assert not entries["wrong-region"].result.ok


def test_missing_catalogue_directory_is_empty(tmp_path):
    assert load_catalogue(tmp_path / "missing") == []
