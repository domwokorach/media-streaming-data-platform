"""The platform CLI shares the service layer with the dashboard."""

import json
import re
from pathlib import Path

import pytest

from catalog.cli import main
from catalog.manifest import compact_document, compact_yaml

ROOT = Path(__file__).resolve().parents[1]
CATALOGUE_FILE = ROOT / "catalogue/products/audience-analytics.yaml"


@pytest.fixture
def run(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("PLATFORM_USER", raising=False)

    def invoke(*args):
        code = main(["--db", str(tmp_path / "platform.db"), *args])
        out = capsys.readouterr()
        return code, out.out, out.err

    return invoke


def test_init_prints_the_documented_example(run):
    code, out, _ = run("init")
    assert code == 0 and out == compact_yaml(compact_document())
    code, out, _ = run("init", "--name", "ad-revenue", "--no-pubsub", "--expand")
    assert code == 0 and "dataset: ad_revenue" in out and "pubsub" not in out


def test_init_rejects_invalid_names_with_remediation(run):
    code, _, err = run("init", "--name", "Bad Name")
    assert code == 1 and "lowercase letters" in err


def test_validate_defaults_to_the_catalogue(capsys):
    assert main(["validate"]) == 0
    assert "audience-analytics" in capsys.readouterr().out


def test_validate_reports_remediation_and_duplicates(tmp_path, capsys):
    bad = tmp_path / "bad.yaml"
    bad.write_text(compact_yaml(compact_document(region="us-east1")))
    assert main(["validate", str(bad)]) == 1
    err = capsys.readouterr().err
    assert "spec.region: region 'us-east1' is not approved" in err and "fix: Use one of" in err
    assert main(["validate", "--no-policy", str(bad)]) == 0
    assert main(["validate", str(CATALOGUE_FILE), str(CATALOGUE_FILE)]) == 1
    assert "already exists" in capsys.readouterr().err


def test_list_and_plan(run):
    code, out, _ = run("list", "--json")
    rows = json.loads(out)
    assert code == 0 and rows[0]["name"] == "audience-analytics"
    assert rows[0]["status"] == "validated"  # no deployment evidence recorded
    code, out, _ = run("list", "--environment", "prod")
    assert code == 0 and out == ""
    code, out, _ = run("plan", str(CATALOGUE_FILE))
    assert code == 0 and "not terraform plan output" in out
    assert "google_pubsub_subscription.this[0]" in out


def test_scaffold_writes_inside_the_output_directory_only(run, tmp_path):
    out_dir = tmp_path / "out"
    code, out, _ = run("scaffold", str(CATALOGUE_FILE), "--out", str(out_dir))
    assert code == 0
    assert (out_dir / "infrastructure/products/dev/audience-analytics/terraform.tfvars.json").is_file()
    code, _, err = run("scaffold", str(CATALOGUE_FILE), "--out", str(out_dir))
    assert "skip (exists)" in err


def test_request_workflow_through_the_cli(run, tmp_path):
    manifest = tmp_path / "new.yaml"
    manifest.write_text(compact_yaml(compact_document("ad-revenue")))
    code, _, err = run("request", "create", str(manifest))
    assert code == 2 and "sign in" in err  # no identity given
    code, out, _ = run("--as", "alex.engineer", "request", "create", str(manifest))
    assert code == 0
    request_id = re.match(r"(\w+) ", out).group(1)
    assert run("--as", "alex.engineer", "request", "submit", request_id)[0] == 0
    code, _, err = run("--as", "alex.engineer", "request", "approve", request_id)
    assert code == 2 and "not an approver" in err
    code, out, _ = run("--as", "casey.platform", "request", "approve", request_id)
    assert code == 0 and "approved" in out
    code, out, _ = run("--as", "alex.engineer", "request", "dry-run", request_id)
    assert code == 0 and "No infrastructure was changed" in out
    code, out, _ = run("request", "list")
    assert "ad-revenue" in out and "approved" in out
    code, out, _ = run("--as", "morgan.platform", "record-deployment", request_id,
                       "--outcome", "succeeded", "--commit", "b" * 40, "--run-url",
                       "https://github.com/o/r/actions/runs/1")
    assert code == 0 and "succeeded" in out
    code, out, _ = run("list", "--json")


def test_request_action_needs_a_target(run):
    with pytest.raises(SystemExit):
        run("request", "submit")
