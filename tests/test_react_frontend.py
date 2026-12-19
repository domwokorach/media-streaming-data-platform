"""The React build (frontend/ -> dashboard/web/react) and its integration with the vanilla dashboard and FastAPI."""
import json
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from services.ingestion.main import create_app
from tests.tv_support import make_service

ROOT = Path(__file__).resolve().parents[1]
FRONT = ROOT / "frontend"
WEB = ROOT / "dashboard" / "web"
BUILD = WEB / "react"
REQUESTED = ["c-calendar-22", "c-chart-25", "c-data-grid-5", "c-event-calendar-1", "c-icon-stack-3", "c-icon-tile-8", "c-resizable-4", "c-chart-5"]


@pytest.fixture
def client(tmp_path):
    svc, _ = make_service(tmp_path)
    return TestClient(create_app(object(), svc))


def test_all_eight_requested_reui_components_are_installed():
    assert json.loads((FRONT / "components.json").read_text())["registries"]["@reui"].startswith("https://reui.io/r/")
    for name in REQUESTED:
        assert (FRONT / "src" / "components" / "examples" / f"{name}.tsx").is_file(), name
    for path in ("reui/icon-stack.tsx", "reui/icon-tile.tsx", "reui/data-grid/data-grid.tsx", "reui/event-calendar/event-calendar.tsx",
                 "ui/calendar.tsx", "ui/chart.tsx", "ui/resizable.tsx"):
        assert (FRONT / "src" / "components" / path).is_file(), path


def test_each_requested_component_is_used_by_the_application():
    used = "\n".join(p.read_text() for p in (FRONT / "src").rglob("*.tsx") if "examples" not in p.parts and "reui" not in p.parts and "/ui/" not in str(p))
    for marker in ("ui/calendar", "RadialBarChart", "dataGridFeatures", "event-calendar/event-calendar", "reui/icon-stack", "reui/icon-tile", "ui/resizable", "BarChart"):
        assert marker in used, marker


def test_build_output_exists_and_is_served_by_fastapi_with_correct_types(client):
    assert (BUILD / "bridge.js").is_file() and (BUILD / "style.css").is_file()
    js = client.get("/assets/react/bridge.js")
    assert js.status_code == 200 and "javascript" in js.headers["content-type"] and "MsdpReact" in js.text
    css = client.get("/assets/react/style.css")
    assert css.status_code == 200 and css.headers["content-type"].startswith("text/css")
    for chunk in re.findall(r"chunks/[\w.-]+\.js", js.text)[:5]:
        assert client.get(f"/assets/react/{chunk}").status_code == 200, chunk


def test_every_react_route_has_a_chunk_and_a_vanilla_fallback():
    main = (FRONT / "src" / "main.tsx").read_text()
    routes = set(re.findall(r"^\s{2}(\w+): \(\) =>", main, re.M))
    app = (WEB / "app.js").read_text()
    declared = set(re.findall(r"'(\w+)'", re.search(r"new Set\(\[([^\]]+)\]\)", app[app.index("REACT_ROUTES"):]).group(1)))
    assert routes == declared == {"overview", "schedule", "catalogue", "channels", "streaming", "broadcasters", "monitoring", "ingestion", "quality", "workspace"}
    assert "legacy=1" in app and "views[id](buf)" in app                  # the vanilla view stays as the fallback


def test_bundle_has_no_secrets_and_never_reads_public_env_vars():
    sources = "\n".join(p.read_text() for p in (FRONT / "src").rglob("*.ts*") if "examples" not in p.parts)
    assert "import.meta.env" not in sources.replace("vite/client", "")
    pkg = (FRONT / "package.json").read_text() + (FRONT / "vite.config.ts").read_text()
    assert "VITE_" not in pkg and "loadEnv" not in pkg and "define:" not in pkg
    built = "\n".join(p.read_text(errors="ignore") for p in BUILD.rglob("*") if p.is_file())
    for needle in ("ADMIN_API_KEY", "OPERATOR_API_KEY", "CRON_SECRET", "BIGQUERY_CREDENTIALS_JSON", "YOUTUBE_API_KEY", "X-API-Key", "BRANDFETCH_CLIENT_ID"):
        assert needle not in built, needle
    assert not re.search(r"""(?i)authorization["']?\s*:""", built)


def test_requests_are_same_origin_api_v1_only():
    api = (FRONT / "src" / "lib" / "api.ts").read_text()
    assert 'const BASE = "/api/v1"' in api and "credentials" not in api and "localStorage" not in api
    for p in (FRONT / "src").rglob("*.ts*"):
        if "examples" in p.parts or p.name.endswith(".test.ts") or p.name.endswith(".test.tsx"):
            continue
        assert not re.search(r"""fetch\(\s*["'`]https?://""", p.read_text()), p


def test_csp_compatibility_no_inline_styles_or_scripts():
    chart = (FRONT / "src" / "components" / "ui" / "chart.tsx").read_text()
    assert "dangerouslySetInnerHTML" not in chart                       # the registry's inline <style> would be blocked by style-src 'self'
    built = (BUILD / "bridge.js").read_text()
    assert "new Function(" not in built and "eval(" not in built.replace("retrieval(", "")
    html = (WEB / "index.html").read_text()
    assert not re.search(r"<script(?![^>]*\ssrc=)", html) and "unsafe-inline" not in html


def test_security_headers_still_apply_to_the_react_assets_and_dashboard(client):
    res = client.get("/", headers={"accept": "text/html"})
    assert "script-src 'self'" in res.headers["content-security-policy"] and "style-src 'self'" in res.headers["content-security-policy"]
    assert res.headers["x-content-type-options"] == "nosniff"


def test_react_css_does_not_collide_with_the_vanilla_stylesheets():
    """Same document, so class and custom-property names must not be shared (otherwise one UI restyles the other)."""
    react = re.sub(r"(?:body\.react-app|\[data-sonner)[^{}]*\{[^{}]*\}", "", (BUILD / "style.css").read_text())     # rules scoped to the React-only page or to the toast element cannot leak
    vanilla = "\n".join((WEB / f).read_text() for f in ("app.css", "shell.css", "tokens.css"))
    classes = lambda css: set(re.findall(r"\.([a-zA-Z_][\w-]*)(?=[\s{,.:>\[+~)])", re.sub(r"\\.", "", css)))   # noqa: E731
    props = lambda css: set(re.findall(r"(--[\w-]+)\s*:", css))                                              # noqa: E731
    assert classes(react) & classes(vanilla) == set()
    assert props(react) & props(vanilla) == set()


def test_no_tailwind_global_reset_leaks_into_the_vanilla_dashboard():
    css = (BUILD / "style.css").read_text()
    assert not re.search(r"(^|\})\s*(html|body|\*)\s*[,{]", css), "global element reset found"
    assert "@layer base" not in css or ":where(.msdp-react" in css
    assert "--background:" not in css.replace("--color-background", "")     # shadcn's unscoped token names must not be redeclared


def test_theme_maps_to_existing_design_tokens():
    index = (FRONT / "src" / "index.css").read_text()
    for token in ("--primary", "--surface", "--text", "--border", "--c1", "--success", "--warning", "--error"):
        assert f"var({token})" in index, token
    assert "data-theme=dark" in index                                    # dark mode follows the existing data-theme switch


def test_material_symbols_navigation_is_preserved():
    shell = (WEB / "ui-shell.js").read_text()
    html = (WEB / "index.html").read_text()
    assert "Material+Symbols" in html and "'dashboard'" in shell and "['workspace', 'Analytics Workspace'" in shell


def test_vercel_and_docker_ship_the_committed_build():
    assert "COPY dashboard/web ./dashboard/web" in (ROOT / "Dockerfile").read_text()
    ignore = (ROOT / ".vercelignore").read_text()
    assert "frontend/node_modules" in ignore and "dashboard/web" not in ignore.replace("!dashboard/web", "")
    assert "node_modules" in (ROOT / ".gitignore").read_text()


def test_default_page_is_the_react_shell_and_the_original_is_still_available(client):
    shell = client.get("/", headers={"accept": "text/html"})
    assert shell.status_code == 200 and "react-app" in shell.text and "/assets/react/app.js" in shell.text
    assert shell.headers["cache-control"] == "no-cache"                        # a new deploy is picked up immediately
    legacy = client.get("/?legacy=1", headers={"accept": "text/html"})
    assert 'id="sidebar"' in legacy.text and "react-app" not in legacy.text
    assert client.get("/dashboard", headers={"accept": "text/html"}).status_code == 200
    assert client.get("/", headers={"accept": "application/json"}).json()["status"] == "operational"     # API clients unchanged


def test_shell_page_has_no_inline_code_and_loads_the_design_tokens(client):
    html = client.get("/assets/react/app.html").text
    assert not re.search(r"<script(?![^>]*\ssrc=)", html) and "style=" not in html
    assert "/assets/tokens.css" in html and "/assets/theme-init.js" in html and "Material+Symbols" in html and "family=Inter" in html


def test_framing_is_same_origin_only(client):
    res = client.get("/", headers={"accept": "text/html"})
    assert res.headers["x-frame-options"] == "SAMEORIGIN" and "frame-ancestors 'self'" in res.headers["content-security-policy"]


def test_embed_mode_hides_the_vanilla_chrome():
    css = (WEB / "shell.css").read_text()
    assert "html.embed #sidebar" in css and "embed=1" in (WEB / "app.js").read_text()


def test_emerald_status_palette():
    tokens = (WEB / "tokens.css").read_text()
    assert "--success:#059669" in tokens and "--success:#34D399" in tokens


def test_static_asset_caching_hashed_chunks_immutable_others_revalidate(client):
    chunk = re.findall(r"chunks/[\w.-]+\.js", (BUILD / "bridge.js").read_text())[0]
    assert "immutable" in client.get(f"/assets/react/{chunk}").headers["cache-control"]
    for path in ("/assets/react/style.css", "/assets/react/app.html", "/assets/app.js"):
        assert client.get(path).headers["cache-control"] == "no-cache", path
