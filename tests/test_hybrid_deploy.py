"""Hybrid deployment: Vercel static frontend + ECS Fargate API behind an HTTPS ALB."""
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="node is required")


def build(origin, tmp_path, **env):
    e = {**os.environ, "API_ORIGIN": origin, **env}
    return subprocess.run([NODE, str(ROOT / "scripts/vercel-build.mjs")], cwd=ROOT, env=e, capture_output=True, text=True)


@pytest.mark.parametrize("bad", ["", "http://api.example.com", "https://api.example.com/v1", "https://u:p@api.example.com",
                                 "https://x.vercel.app", "not a url"])
def test_build_rejects_unsafe_api_origin(bad, tmp_path):
    r = build(bad, tmp_path)
    assert r.returncode != 0 and "API_ORIGIN" in r.stderr


def test_build_proxies_backend_paths_and_keeps_api_v1(tmp_path):
    r = build("https://api.example.com", tmp_path)
    try:
        assert r.returncode == 0, r.stderr
        cfg = json.loads((ROOT / ".vercel/output/config.json").read_text())
        proxy = cfg["routes"][0]
        assert proxy["dest"] == "https://api.example.com/$1"
        for path in ("api/v1/status", "api/v1/ingestion/refresh", "api/v1/admin/logs", "healthz", "docs"):
            assert re.match(proxy["src"], "/" + path), path
        assert not re.match(proxy["src"], "/assets/react/app.js")
        assert (ROOT / ".vercel/output/static/index.html").is_file()
        assert (ROOT / ".vercel/output/static/legacy.html").is_file()
        assert "frame-ancestors 'self'" in json.dumps(cfg)
        assert "api.example.com" not in (ROOT / ".vercel/output/static/index.html").read_text()
    finally:
        shutil.rmtree(ROOT / ".vercel/output", ignore_errors=True)


def test_alb_template_locks_task_port_to_load_balancer():
    t = (ROOT / "infrastructure/aws/ecs-alb-https.yml").read_text()
    task_sg = t.split("TaskSecurityGroup:")[1].split("Certificate:")[0]
    assert "SourceSecurityGroupId: !Ref AlbSecurityGroup" in task_sg and "CidrIp" not in task_sg
    assert "HealthCheckPath: /healthz" in t and "TargetType: ip" in t
    assert "Protocol: HTTPS" in t and "HTTP_301" in t
    assert "AssignPublicIp" in t and "ContainerPort: 8080" in t
