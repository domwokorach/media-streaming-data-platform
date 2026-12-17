"""Browser end-to-end fixtures: a real server on a free port, seeded from a mocked TVmaze schedule (no network)."""
import datetime as dt
import os
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests"))

pytest.importorskip("playwright.sync_api")
NETWORKS = ["BBC One", "BBC Two", "ITV1", "ITV2", "Channel 4", "E4", "Channel 5", "Sky Atlantic", "Sky Arts"]


def _show(i, network):
    return {"id": 100 + i, "name": f"Programme {i}", "genres": ["Drama"], "status": "Running", "language": "English", "averageRuntime": 45,
            "rating": {"average": 7.0}, "updated": 1_790_000_000, "image": None, "summary": "<p>Plot.</p>",
            "network": {"id": 10 + i, "name": network, "country": {"name": "United Kingdom", "code": "GB", "timezone": "Europe/London"}}, "webChannel": None}


@pytest.fixture(scope="session")
def server(tmp_path_factory):
    from tv_support import episode, make_service

    tmp = tmp_path_factory.mktemp("e2e")
    today = dt.date.today()
    eps = []
    for i, network in enumerate(NETWORKS):
        for d in range(3):
            day = today - dt.timedelta(days=d)
            eps.append(episode(1000 + i * 10 + d, _show(i, network), airstamp=f"{day.isoformat()}T{18 + d}:00:00+00:00", airdate=day.isoformat()))
    routes = {"/schedule": eps, "/schedule/web": [], "/updates/shows": {}}
    svc, _ = make_service(tmp, routes)
    svc.refresh()
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    env = {**os.environ, "SQLITE_PATH": svc.settings.db_path, "TVMAZE_ENABLED": "false", "TV_LAZY_REFRESH": "false", "ONS_ENABLED": "false",
           "YOUTUBE_ENABLED": "false", "RATE_LIMIT_PER_MINUTE": "100000", "BRANDFETCH_ENABLED": "true", "BRANDFETCH_CLIENT_ID": "test-client", "PYTHONPATH": str(ROOT)}
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "services.ingestion.main:app", "--port", str(port)], cwd=ROOT, env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = f"http://127.0.0.1:{port}"
    for _ in range(60):
        try:
            urllib.request.urlopen(base + "/api/v1/health", timeout=1)
            break
        except OSError:
            time.sleep(0.5)
    else:
        proc.kill()
        pytest.fail("server did not start")
    yield base
    proc.terminate()


@pytest.fixture(scope="session")
def browser():
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        try:
            b = p.chromium.launch()
        except Exception as exc:  # browser binaries not installed
            pytest.skip(f"Chromium is not available: {exc}")
        yield b
        b.close()
