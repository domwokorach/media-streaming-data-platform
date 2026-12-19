import json
import re
import subprocess
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from services.ingestion.main import create_app
from tests.tv_support import make_service

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "dashboard" / "web"
SECTIONS = ["Overview", "Weekly Analytics", "Monthly Analytics", "Yearly Analytics", "Population & Audience", "Television Channels",
            "Streaming Platforms", "YouTube Live", "TV Schedule", "News", "Programme Catalogue", "Audience Analytics", "UK Television Overview", "Data Catalogue",
            "Data Products", "Data Pipelines", "API Monitoring", "Data Quality", "Infrastructure", "Deployment History", "System Health",
            "Settings", "Documentation", "Theme Preferences", "Broadcasters", "Streaming Schedule", "People Directory", "Search",
            "API Explorer", "Data Sources", "Programme Details", "Episode Details", "Cast and Crew Profile"]
NAV_GROUPS = ["Analytics", "TVmaze Catalogue", "Platform Engineering", "Administration"]
JS_FILES = ["theme-init.js", "components.js", "ui-extra.js", "ui-shell.js", "views-platform.js", "views-providers.js", "views-tvmaze.js", "app.js"]


def all_js() -> str:
    return "\n".join((WEB / f).read_text() for f in JS_FILES)


def test_dashboard_served_to_browsers_and_json_to_clients(tmp_path):
    svc, _ = make_service(tmp_path)
    c = TestClient(create_app(object(), svc))
    shell = c.get("/", headers={"accept": "text/html"})
    assert shell.status_code == 200 and "react-app" in shell.text and "/assets/react/app.js" in shell.text      # the React shell is the default page
    html = c.get("/?legacy=1", headers={"accept": "text/html"})
    assert html.status_code == 200 and "text/html" in html.headers["content-type"]
    assert "Media Streaming" in html.text and all(f"/assets/{f}" in html.text for f in ("app.js", "components.js", "ui-extra.js", "ui-shell.js", "views-platform.js", "views-providers.js", "views-tvmaze.js", "tokens.css", "shell.css"))
    assert c.get("/", headers={"accept": "application/json"}).json()["status"] == "operational"
    assert c.get("/dashboard").status_code == 200 and c.get("/snapshot").status_code == 200
    assert c.get("/assets/app.js").status_code == 200 and c.get("/assets/app.css").status_code == 200


def test_dashboard_has_every_section_and_required_ui():
    js = all_js()
    html = (WEB / "index.html").read_text()
    tokens = (WEB / "tokens.css").read_text()
    for title in SECTIONS:
        assert f"'{title}'" in js, title
    for group in NAV_GROUPS:
        assert f"label: '{group}'" in js, group
    assert "Material+Symbols" in html and 'data-theme="dark"' in html and "family=Inter" in html and "Roboto+Mono" in html
    assert "[data-theme=light]" in tokens and "[data-theme=dark]" in tokens and "prefers-color-scheme" in js     # dark/light/system
    for marker in ("skeleton", "empty(", "toast(", "pager(", "countdown", "last_successful_sync", "openProgramme"):
        assert marker in js, marker
    assert "not audience viewing figures" in js


def test_dashboard_never_injects_raw_html():
    js = all_js()
    assert not re.search(r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|eval\(", js.replace("w.eval", ""))
    assert not re.search(r"<script(?![^>]*\ssrc=)", (WEB / "index.html").read_text())      # no inline scripts (CSP: script-src 'self')


def test_vercel_config_and_entrypoint():
    cfg = json.loads((ROOT / "vercel.json").read_text())
    assert any(c["path"] == "/api/v1/ingestion/cron" for c in cfg["crons"])
    assert "tool.vercel" in (ROOT / "pyproject.toml").read_text()
    from services.ingestion.main import app  # the module the Vercel entrypoint points at
    assert app.title.startswith("Media Streaming")
    assert 'entrypoint = "services.ingestion.main:app"' in (ROOT / "pyproject.toml").read_text()


def test_env_example_lists_required_settings_without_secrets():
    text = (ROOT / ".env.example").read_text()
    for line in ["TVMAZE_API_URL=https://api.tvmaze.com", "TVMAZE_COUNTRY=GB", "TVMAZE_ENABLED=true",
                 "TVMAZE_REFRESH_INTERVAL=3600", "API_REQUEST_TIMEOUT=30", "API_MAX_RETRIES=3", "API_CACHE_TTL=3600",
                 "APP_TIMEZONE=Europe/London", "DASHBOARD_PUBLIC=true", "ADMIN_AUTH_REQUIRED=true",
                 "BARB_ENABLED=false", "YOUTUBE_ENABLED=false", "NETFLIX_ENABLED=false"]:
        assert line in text.splitlines(), line
    for secret in ("ADMIN_API_KEY", "OPERATOR_API_KEY", "CRON_SECRET"):
        assert re.search(rf"^{secret}=$", text, re.M)  # documented, but empty


def test_no_credentials_committed():
    tracked = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True).stdout.split()
    if not tracked:
        pytest.skip("not a git checkout")
    pattern = re.compile(r"(AKIA[0-9A-Z]{16}|-----BEGIN (RSA |EC )?PRIVATE KEY-----|ghp_[A-Za-z0-9]{30,}|AIza[0-9A-Za-z_-]{35})")
    for name in tracked:
        p = ROOT / name
        if p.is_file() and p.stat().st_size < 2_000_000 and p.suffix not in {".db", ".png", ".jpg", ".lock"}:
            assert not pattern.search(p.read_text(errors="ignore")), name
    assert not any(n.endswith((".env", "credentials.json")) for n in tracked)


def test_workflows_are_valid_yaml_and_scheduled_ingestion_exists():
    for wf in (ROOT / ".github" / "workflows").glob("*.yml"):
        doc = yaml.safe_load(wf.read_text())
        assert doc.get("jobs"), wf.name
    ingest = yaml.safe_load((ROOT / ".github" / "workflows" / "scheduled-ingestion.yml").read_text())
    assert ingest[True]["schedule"][0]["cron"] == "17 * * * *"  # hourly; `on` parses as True


def test_dockerfile_ships_dashboard_assets_and_runs_unprivileged():
    text = (ROOT / "Dockerfile").read_text()
    assert "dashboard/web" in text and "USER appuser" in text


COMPONENTS = ["DateRangePicker", "PeriodSelector", "MetricCard", "Sparkline", "AudienceLineChart", "ViewingAreaChart",
              "ChannelBarChart", "MarketShareChart", "PopulationMap", "DemographicsChart", "ViewingHeatmap", "ChannelSelector",
              "ChannelCard", "DataTable", "SearchInput", "FilterPanel", "SourceBadge", "StatusIndicator", "LoadingSkeleton",
              "EmptyState", "ErrorAlert", "ExportButton", "ThemeToggle"]


COMPONENTS = ["AppShell", "Sidebar", "NavigationRail", "MobileNavigation", "Header", "Breadcrumbs", "GlobalSearch", "MetricCard", "BrandLogo",
              "ChannelCard", "ProgrammeCard", "NewsCard", "ChartCard", "Sparkline", "DateRangePicker", "PeriodSelector", "ChannelSelector",
              "FilterPanel", "DataTable", "StatusIndicator", "ProgressIndicator", "SourceBadge", "Tooltip", "Modal", "Drawer", "BottomSheet",
              "LoadingSkeleton", "EmptyState", "ErrorState", "Toast", "Pagination", "ExportButton", "ThemeToggle",
              # earlier chart/analytics components stay available
              "AudienceLineChart", "ViewingAreaChart", "ChannelBarChart", "MarketShareChart", "PopulationMap", "DemographicsChart",
              "ViewingHeatmap", "SearchInput", "ErrorAlert", "Scatter", "BroadcasterCard"]


def test_component_library_exports_every_required_component():
    exported = "".join((WEB / f).read_text().split("window.UI = {")[-1] if f == "components.js" else (WEB / f).read_text().split("Object.assign(U, {")[-1]
                       for f in ("components.js", "ui-extra.js", "ui-shell.js"))
    for name in COMPONENTS:
        assert re.search(rf"\b{name}\b", exported), name


def test_design_tokens_match_the_specified_palette():
    css = (WEB / "tokens.css").read_text()
    light = css.split("[data-theme=dark]")[0]
    dark = css.split("[data-theme=dark]")[1]
    for token, lv, dv in [("background", "#F8FAFC", "#09090B"), ("surface", "#FFFFFF", "#18181B"), ("surface-2", "#F1F5F9", "#27272A"),
                          ("primary", "#2563EB", "#60A5FA"), ("text", "#0F172A", "#FAFAFA"), ("text-2", "#64748B", "#A1A1AA"),
                          ("border", "#E2E8F0", "#3F3F46"), ("success", "#059669", "#34D399"), ("warning", "#D97706", "#FBBF24"),
                          ("error", "#DC2626", "#F87171"), ("info", "#0284C7", "#38BDF8")]:
        assert re.search(rf"--{re.escape(token)}:{lv};", light), (token, lv)
        assert re.search(rf"--{re.escape(token)}:{dv};", dark), (token, dv)
    for name in ("--s1", "--r-md", "--e2", "--fs-md", "--font", "--mono", "--touch"):
        assert name in css


def test_component_css_uses_semantic_tokens_not_raw_colours():
    css = (WEB / "shell.css").read_text()
    raw = set(re.findall(r"#[0-9A-Fa-f]{3,8}\b", css))
    assert raw <= {"#FFFFFF", "#09090B"}, raw      # white logo plate + text on the warning-coloured demo banner only


def test_responsive_and_accessible_styles_present():
    css = (WEB / "shell.css").read_text() + (WEB / "app.css").read_text()
    for q in ("@media(min-width:768px)", "@media(min-width:1024px)", "@media(min-width:1440px)", "@media(max-width:639px)", "prefers-reduced-motion",
              "forced-colors", ":focus-visible", "env(safe-area-inset-bottom)", "min-height:44px"):
        assert q in css, q
    html = (WEB / "index.html").read_text()
    assert 'name="viewport"' in html and "viewport-fit=cover" in html and 'class="skip"' in html
    assert 'aria-label="Primary"' in html and 'id="bottom-nav"' in html and 'aria-label="Breadcrumb"' in html and 'role="banner"' in html
    assert "theme-init.js" in html and html.index("theme-init.js") < html.index("tokens.css")   # no theme flash
    assert "preconnect" not in html          # preconnect is blocked by the connect-src 'self' CSP and logs errors


def test_referrer_policy_allows_the_logo_cdn_origin_check():
    svc = None
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        svc, _ = make_service(Path(d))
        r = TestClient(create_app(object(), svc)).get("/api/v1/health")
    assert r.headers["referrer-policy"] == "strict-origin-when-cross-origin"


def test_uk_boundaries_are_official_ons_with_attribution():
    geo = json.loads((WEB / "uk-countries.geojson").read_text())
    assert sorted(f["properties"]["code"] for f in geo["features"]) == ["E92000001", "N92000002", "S92000003", "W92000004"]
    assert "Office for National Statistics" in geo["attribution"] and "Open Government Licence" in geo["attribution"]


def test_terraform_defines_warehouse_tables_with_partitioning_and_clustering():
    tf = (ROOT / "infrastructure" / "warehouse.tf").read_text()
    for table in ["fact_tv_schedule", "fact_audience_viewing", "fact_population", "fact_streaming_rankings",
                  "fact_api_ingestion", "dim_date", "dim_channel", "dim_programme", "dim_platform", "dim_region", "dim_demographic"]:
        assert re.search(rf"\b{table}\b", tf), table
    assert "time_partitioning" in tf and "clustering" in tf


@pytest.mark.skipif(not __import__("shutil").which("node"), reason="node not installed")
def test_charts_render_in_jsdom():
    import os
    r = subprocess.run(["node", str(ROOT / "tests" / "js" / "charts.test.js")], capture_output=True, text=True,
                       env={**os.environ, "NODE_PATH": os.environ.get("NODE_PATH", "")})
    if "Cannot find module 'jsdom'" in r.stderr:
        pytest.skip("jsdom not installed (npm i --no-save jsdom)")
    assert r.returncode == 0, r.stdout + r.stderr
