"""Deployment invariants: IAM role (no keys), least privilege, dependencies and secret hygiene."""
import re
import subprocess
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = (ROOT / "infrastructure/aws/lambda-api.yml").read_text()


def test_pyproject_declares_boto3_crt_and_openpyxl():
    deps = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["dependencies"]
    joined = " ".join(deps)
    assert "boto3" in joined and "botocore[crt]" in joined and "openpyxl" in joined


def test_lambda_role_reads_only_the_ofcom_bucket_and_never_uses_wildcard_resources():
    assert "ofcom-datasets-read" in TEMPLATE and "s3:GetObject" in TEMPLATE
    resources = re.findall(r"Resource:\s*(.+)", TEMPLATE)
    assert resources and all("${OfcomBucket}" in r for r in resources), resources
    assert not re.search(r"Action:\s*['\"]?(\*|s3:\*)", TEMPLATE)
    # PutObject exists only on the two processed prefixes, each behind its own condition: the raw files (barb/raw/, bucket root) are read-only
    puts = [m.start() for m in re.finditer("s3:PutObject", TEMPLATE)]
    assert len(puts) == 3          # the third is the TVmaze schedule archive, a fixed prefix of its own
    assert "SharedOfcomCache" in TEMPLATE[puts[0] - 200:puts[0]] and "${OfcomProcessedPrefix}*" in TEMPLATE[puts[0]:puts[0] + 200]
    assert "PersistBarb" in TEMPLATE[puts[1] - 200:puts[1]] and "${BarbPrefix}*" in TEMPLATE[puts[1]:puts[1] + 200]
    assert "${OfcomBucket}/tv/schedule/*" in TEMPLATE[puts[2]:puts[2] + 200]
    assert "Default: barb/processed/" in TEMPLATE and "Default: processed/ofcom/" in TEMPLATE


def test_function_gets_bucket_and_region_from_env_but_no_aws_credentials():
    assert "OFCOM_BARB_PREFIX: !Ref BarbPrefix" in TEMPLATE and "OFCOM_BARB_KEY: barb/raw/Weekly-Viewing-Summary-Report.csv" in TEMPLATE
    assert "OFCOM_S3_BUCKET: !Ref OfcomBucket" in TEMPLATE and "OFCOM_AWS_REGION: eu-west-2" in TEMPLATE
    assert not re.search(r"AWS_ACCESS_KEY_ID|AWS_SECRET_ACCESS_KEY|AWS_SESSION_TOKEN|AWS_PROFILE", TEMPLATE)


def test_env_example_documents_ofcom_without_secrets():
    text = (ROOT / ".env.example").read_text()
    for name in ("OFCOM_S3_BUCKET=media-streaming-ofcom-data", "OFCOM_AWS_REGION=eu-west-2", "OFCOM_AWS_PROFILE=", "OFCOM_PROCESSED_PREFIX", "OFCOM_BARB_KEY", "OFCOM_BARB_PREFIX"):
        assert name in text
    assert not re.search(r"AKIA[0-9A-Z]{16}|aws_secret_access_key\s*=\s*\S", text, re.I)


def test_no_aws_credentials_are_committed_anywhere_in_the_tracked_tree():
    files = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split("\n")
    pattern = re.compile(r"AKIA[0-9A-Z]{16}|ASIA[0-9A-Z]{16}|aws_secret_access_key\s*=\s*[A-Za-z0-9/+]{30,}")
    hits = []
    for f in files:
        p = ROOT / f
        if p.is_file() and p.suffix in {".py", ".yml", ".yaml", ".md", ".json", ".toml", ".example", ".tf", ".ts", ".tsx", ""} and p.stat().st_size < 2_000_000:
            try:
                if pattern.search(p.read_text(errors="ignore")):
                    hits.append(f)
            except OSError:
                pass
    assert not hits, hits


IDENTITIES = (ROOT / "infrastructure/aws/identities.yml").read_text()


def test_identities_use_temporary_sso_credentials_never_users_or_access_keys():
    assert "AWS::SSO::PermissionSet" in IDENTITIES and "AWS::SSO::Assignment" in IDENTITIES
    assert not re.search(r"AWS::IAM::(User|AccessKey|Group)\b", IDENTITIES)
    assert "SessionDuration: PT8H" in IDENTITIES and "SessionDuration: PT4H" in IDENTITIES      # short-lived sessions


def test_read_only_permission_set_cannot_write_and_is_limited_to_the_bucket():
    block = IDENTITIES[IDENTITIES.index("ReadOnlyPermissionSet:"):IDENTITIES.index("DeployerPermissionSet:")]
    actions = re.findall(r"Action:\s*(.+)", block)
    assert actions and all(("Put" not in a and "Delete" not in a and "*" not in a) for a in actions), actions
    assert all("${DataBucket}" in r for r in re.findall(r"Resource:\s*(.+)", block))


def test_deployer_is_scoped_to_this_stack_and_cannot_escalate_privilege():
    block = IDENTITIES[IDENTITIES.index("DeployerPermissionSet:"):IDENTITIES.index("ReadOnlyAssignment:")]
    assert not re.search(r"Action:\s*['\"]?\*", block) and "iam:*" not in block.split("NotAction")[0]
    assert "AdministratorAccess" not in IDENTITIES and "iam:CreateUser" not in block and "iam:CreateAccessKey" not in block
    # roles may only be created with the boundary, only the basic-execution managed policy may be attached, and PassRole is Lambda-only
    assert "iam:PermissionsBoundary: !Ref LambdaBoundary" in block
    assert "iam:PolicyARN: !Sub arn:${AWS::Partition}:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole" in block
    assert "iam:PassedToService: lambda.amazonaws.com" in block
    assert re.search(r"Effect: Deny\s+Action: \[iam:DeleteRolePermissionsBoundary\]", block)
    assert "aws:RequestedRegion: eu-west-2" in block
    # every non-global resource is pinned to this stack / repository / function / log group
    pinned = re.findall(r"Resource:\s*(?:\n\s+- )?(.+)", block)
    assert all(r.strip() == '"*"' or any(k in r for k in ("${StackName}", "media-platform-lambda", "media-platform-api")) for r in pinned), pinned


def test_boundary_caps_the_lambda_role_to_the_bucket_and_its_log_group_and_the_template_applies_it():
    b = IDENTITIES[IDENTITIES.index("LambdaBoundary:"):IDENTITIES.index("ReadOnlyPermissionSet:")]
    assert "s3:*" not in b and "iam:" not in b and "${DataBucket}" in b and "log-group:/aws/lambda/media-platform-api" in b
    assert "PermissionsBoundary: !If [HasBoundary, !Ref PermissionsBoundaryArn" in TEMPLATE


def test_vercel_proxies_only_the_s3_backed_routes_to_the_lambda_backend():
    """Production Vercel keeps serving TVmaze, YouTube and ONS itself. The S3 route families go to Lambda, and so do the read-only Barb audience
    routes: Vercel's disk is ephemeral and holds no AWS credentials, so the durable, S3-hydrated Barb store lives behind Lambda only."""
    import json
    from urllib.parse import urlparse

    cfg = json.loads((ROOT / "vercel.json").read_text())
    sources = sorted(r["source"] for r in cfg["rewrites"])
    assert sources == ["/api/audience", "/api/audience/history", "/api/v1/ingestion/s3/:path*", "/api/v1/ofcom/:path*", "/api/viewing-hours"]
    assert "/api/audience/import" not in sources          # the admin CSV upload is never proxied by a path rule
    for r in cfg["rewrites"]:
        u = urlparse(r["destination"])
        assert u.scheme == "https" and u.hostname.endswith(".lambda-url.eu-west-2.on.aws") and u.path.startswith(r["source"].split(":path")[0])
    assert len({urlparse(r["destination"]).hostname for r in cfg["rewrites"]}) == 1
    assert any(c["path"] == "/api/v1/ingestion/cron" for c in cfg["crons"])          # the existing cron is untouched


def test_manual_barb_import_workflow_is_dispatch_only_validates_dates_and_never_echoes_secrets():
    import yaml

    text = (ROOT / ".github/workflows/barb-import.yml").read_text()
    wf = yaml.safe_load(text)
    on = wf.get("on", wf.get(True))
    assert list(on) == ["workflow_dispatch"] and on["workflow_dispatch"]["inputs"]["period_start"]["required"] is True
    assert wf["permissions"] == {"contents": "read"}
    uses = [ln for ln in text.splitlines() if "${{ inputs." in ln and not ln.lstrip().startswith("#")]
    assert uses and all(re.fullmatch(r"\s+[A-Z_]+: \$\{\{ inputs\.\w+ \}\}", ln) for ln in uses)     # only ever passed through env, never inlined in shell
    assert "echo \"$OPERATOR_API_KEY" not in text and "set -x" not in text
    assert "barb/import?period_start=" in text and "Monday" in text
