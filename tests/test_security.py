"""Log sanitisation, Terraform rendering safety and repository security guards."""

import json
import re
from pathlib import Path

import pytest
import yaml

from catalog.manifest import DataProduct
from catalog.policy import default_policy
from catalog.sanitise import REDACTED, sanitise
from catalog.terraform import planned_resources, scaffold, tfvars, zip_files

ROOT = Path(__file__).resolve().parents[1]
PRODUCT = DataProduct.model_validate(
    yaml.safe_load((ROOT / "catalogue/products/audience-analytics.yaml").read_text()))
POLICY = default_policy()


@pytest.mark.parametrize(
    "secret",
    [
        "ghp_" + "a" * 36,
        "github_pat_" + "B" * 40,
        "AIza" + "c" * 35,
        "ya29.a0AfH6SMBexampletoken",
        "AKIA" + "D" * 16,
        "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.abc-def_ghi",
        "-----" + "BEGIN PRIVATE" + " KEY-----\nMIIEvQ\nabc\n-----END PRIVATE KEY-----",  # assembled at runtime: the secret scanner stays clean
    ],
)
def test_known_token_formats_are_redacted(secret):
    cleaned = sanitise(f"step 3 output: {secret} done")
    assert secret not in cleaned and REDACTED in cleaned and cleaned.endswith("done")


@pytest.mark.parametrize(
    "line,kept",
    [
        ("password=hunter2", "password="),
        ('"client_secret": "s3cr3t"', '"client_secret": "'),
        ("Authorization: Bearer abc.def", "Authorization: "),
        ("GOOGLE_CREDENTIALS: {xyz}", "GOOGLE_CREDENTIALS: "),
        ("export API_KEY='k-123'", "API_KEY='"),
    ],
)
def test_secret_assignments_are_redacted(line, kept):
    cleaned = sanitise(line)
    assert kept in cleaned and REDACTED in cleaned
    assert not re.search(r"hunter2|s3cr3t|abc\.def|xyz|k-123", cleaned)


def test_credentials_in_urls_are_redacted_and_ordinary_logs_kept():
    assert sanitise("https://user:pa55@github.com/x") == f"https://{REDACTED}@github.com/x"
    plain = "Plan: 8 to add, 0 to change, 0 to destroy. module.data_product.google_pubsub_topic"
    assert sanitise(plain) == plain
    assert sanitise("") == ""


def test_tfvars_are_json_and_never_contain_public_members():
    variables = tfvars(PRODUCT, POLICY)
    assert variables["readers"] == ["group:data-analysts@example.com"]
    assert not any("allUsers" in m for m in variables["readers"] + variables["writers"])
    files = scaffold(PRODUCT, POLICY)
    root = "infrastructure/products/dev/audience-analytics"
    assert json.loads(files[f"{root}/terraform.tfvars.json"]) == variables
    # main.tf is a fixed template: no manifest value is interpolated into HCL.
    template = (ROOT / "templates/data-product/terraform/main.tf").read_text()
    assert files[f"{root}/main.tf"] == template and "audience" not in template


def test_plan_preview_matches_the_terraform_module():
    module = (ROOT / "infrastructure/modules/data-product/main.tf").read_text()
    declared = set(re.findall(r'^resource "(\w+)" "(\w+)"', module, re.M))
    previewed = {(r.type, r.name) for r in planned_resources(PRODUCT, POLICY)}
    assert previewed == declared  # the full product uses every module resource


def test_datasets_are_deletion_protected():
    module = (ROOT / "infrastructure/modules/data-product/main.tf").read_text()
    assert "prevent_destroy = true" in module
    assert "delete_contents_on_destroy  = false" in module


def test_scaffold_zip_contains_every_file():
    import io
    import zipfile

    files = scaffold(PRODUCT, POLICY)
    with zipfile.ZipFile(io.BytesIO(zip_files(files))) as archive:
        assert sorted(archive.namelist()) == sorted(files)


def test_workflows_use_minimal_permissions_and_no_inline_inputs():
    untrusted = re.compile(r"\$\{\{\s*(inputs\.|github\.event\.|github\.head_ref)")
    for path in (ROOT / ".github/workflows").glob("*.yml"):
        workflow = yaml.safe_load(path.read_text())
        assert "permissions" in workflow, f"{path.name} must declare top-level permissions"
        top = workflow["permissions"]
        assert top.get("packages") != "write", f"{path.name}: grant packages: write per job"
        for name, job in workflow["jobs"].items():
            for step in job.get("steps", []):
                # Untrusted input must reach scripts through env, never inline expansion.
                assert not untrusted.search(step.get("run", "")), f"{path.name}:{name}: {step}"


def test_provisioning_workflow_gates_apply():
    workflow = yaml.safe_load((ROOT / ".github/workflows/provision-data-product.yml").read_text())
    jobs = workflow["jobs"]
    assert workflow["concurrency"]["cancel-in-progress"] is False
    assert jobs["apply"]["needs"] == "plan" and jobs["plan"]["needs"] == "validate"
    assert jobs["apply"]["environment"] == "${{ inputs.environment }}"
    assert "refs/heads/master" in jobs["apply"]["if"]
    assert "id-token" not in workflow["permissions"]
    apply_script = " ".join(s.get("run", "") for s in jobs["apply"]["steps"])
    assert "apply -input=false -lock-timeout=5m tfplan" in apply_script  # saved plan only
    assert "auto-approve" not in apply_script


def test_no_credentials_are_committed():
    """Scan every file Git would commit (tracked, or untracked and not ignored)."""
    import shutil
    import subprocess

    if shutil.which("git") is None or not (ROOT / ".git").exists():
        pytest.skip("not a Git checkout")
    listed = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"],
        cwd=ROOT, capture_output=True, check=True).stdout.decode().split("\0")
    patterns = [re.compile(p) for p in (r"ghp_[A-Za-z0-9]{36}", r"AIza[0-9A-Za-z_\-]{35}",
                                         r"-----BEGIN [A-Z ]*PRIVATE KEY-----")]
    for name in filter(None, listed):
        path = ROOT / name
        if name == "tests/test_security.py" or not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        for pattern in patterns:
            assert not pattern.search(text), f"possible credential in {name}"
