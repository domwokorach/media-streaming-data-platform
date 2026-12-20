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
    assert len(puts) == 2
    assert "SharedOfcomCache" in TEMPLATE[puts[0] - 200:puts[0]] and "${OfcomProcessedPrefix}*" in TEMPLATE[puts[0]:puts[0] + 200]
    assert "PersistBarb" in TEMPLATE[puts[1] - 200:puts[1]] and "${BarbPrefix}*" in TEMPLATE[puts[1]:puts[1] + 200]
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
