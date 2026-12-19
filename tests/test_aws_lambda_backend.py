"""AWS Lambda backend: production hardening and template invariants."""
from pathlib import Path

from services.tv import platform, security

ROOT = Path(__file__).resolve().parents[1]


def test_lambda_counts_as_production_so_auth_bypass_flag_is_ignored(monkeypatch):
    for k in ("VERCEL_ENV", "K_SERVICE", "AWS_LAMBDA_FUNCTION_NAME"):
        monkeypatch.delenv(k, raising=False)
    assert security.is_production() is False
    monkeypatch.setenv("AWS_LAMBDA_FUNCTION_NAME", "media-platform-api")
    assert security.is_production() is True
    assert platform.runtime()["runtime"] == "aws-lambda" and platform.runtime()["environment"] == "production"


def test_lambda_template_is_free_tier_shaped_and_fails_closed():
    t = (ROOT / "infrastructure/aws/lambda-api.yml").read_text()
    assert 'ADMIN_AUTH_REQUIRED: "true"' in t and "NoEcho: true" in t
    assert "AWS::ElasticLoadBalancingV2" not in t and "NatGateway" not in t and "SecretsManager" not in t
    assert "PackageType: Image" in t and "AWS::Lambda::Url" in t
    assert "Environment" in t and "SQLITE_PATH: /tmp/events.db" in t


def test_lambda_dockerfile_uses_web_adapter_on_8080():
    d = (ROOT / "Dockerfile.lambda").read_text()
    assert "aws-lambda-adapter" in d and "AWS_LWA_PORT=8080" in d and "/healthz" in d
