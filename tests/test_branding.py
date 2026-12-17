import os
import struct
from pathlib import Path

import pytest

from dashboard.components.branding import (
    ASSETS_DIR,
    FALLBACK_ICON,
    LOGO_PATH,
    brand_mark,
    resolve_logo,
)

ROOT = Path(__file__).resolve().parents[1]


def png_header(path: Path) -> tuple[int, int, int]:
    """Return (width, height, colour type) from a PNG's IHDR chunk."""
    data = path.read_bytes()[:26]
    assert data[:8] == b"\x89PNG\r\n\x1a\n" and data[12:16] == b"IHDR"
    width, height = struct.unpack(">II", data[16:24])
    return width, height, data[25]


def test_logo_path_is_relative_to_the_dashboard_package():
    assert ASSETS_DIR == ROOT / "dashboard" / "assets"
    assert LOGO_PATH.relative_to(ROOT).as_posix() == (
        "dashboard/assets/images/media_streaming_data_platform_icon.png"
    )


def test_logo_is_a_square_png_with_an_alpha_channel():
    width, height, colour_type = png_header(LOGO_PATH)
    assert width == height  # square, so fixed-width or fixed-height rendering keeps proportions
    assert colour_type == 6  # RGBA: the transparent background is preserved


def test_brand_mark_uses_logo_when_present():
    assert resolve_logo() == LOGO_PATH
    assert brand_mark() == str(LOGO_PATH)


def test_brand_mark_falls_back_to_material_symbol(tmp_path):
    missing = tmp_path / "missing.png"
    assert resolve_logo(missing) is None
    assert brand_mark(missing) == FALLBACK_ICON
    assert brand_mark(tmp_path) == FALLBACK_ICON  # a directory is not a usable image


def test_readme_logo_link_resolves():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    link = "./dashboard/assets/images/media_streaming_data_platform_icon.png"
    assert f'src="{link}"' in readme
    assert (ROOT / link).resolve() == LOGO_PATH


def test_docker_build_context_includes_logo():
    ignored = (ROOT / ".dockerignore").read_text(encoding="utf-8").split()
    assert not any(p in ignored for p in ("dashboard", "dashboard/assets", "*.png", "**/*.png"))
    assert "COPY dashboard ./dashboard" in (ROOT / "Dockerfile.dashboard").read_text(
        encoding="utf-8"
    )


@pytest.mark.skipif(os.geteuid() == 0, reason="root can read files without read permission")
def test_brand_mark_falls_back_when_logo_is_unreadable(tmp_path):
    unreadable = tmp_path / "logo.png"
    unreadable.write_bytes(LOGO_PATH.read_bytes())
    unreadable.chmod(0)
    assert brand_mark(unreadable) == FALLBACK_ICON


def test_logo_is_world_readable():
    # The dashboard image runs as a non-root user; COPY keeps file modes.
    assert LOGO_PATH.stat().st_mode & 0o004


# Streamlit is a dashboard dependency, not a core one; skip the UI tests without it.
def _app_test():
    return pytest.importorskip("streamlit.testing.v1").AppTest


def test_dashboard_renders_with_logo(tmp_path, monkeypatch):
    from streamlit.util import calc_hash

    monkeypatch.setenv("SQLITE_PATH", str(tmp_path / "missing.db"))
    monkeypatch.setenv("PLATFORM_DB", str(tmp_path / "platform.db"))
    monkeypatch.setenv("DASHBOARD_API_URL", "http://127.0.0.1:9")
    at = _app_test().from_file(str(ROOT / "dashboard" / "app.py"), default_timeout=30).run()
    assert not at.exception
    # Overview is the default page and carries the branded header.
    assert at.title[0].value == "Media Streaming Data Platform"
    assert any(m.value == "**Media Streaming Data Platform**" for m in at.sidebar.markdown)
    # The original controls and content still render on the Analytics page.
    at._page_hash = calc_hash("analytics")
    at.run()
    assert not at.exception
    assert at.sidebar.checkbox[0].label == "Auto-refresh every 5 seconds"
    assert any(b.label == "Refresh now" for b in at.sidebar.button)
    assert "No local database yet" in at.info[0].value


def test_branding_falls_back_when_logo_is_missing():
    def app():
        from pathlib import Path

        from dashboard.components.header import render_header
        from dashboard.components.sidebar import render_logo

        missing = Path("does-not-exist.png")
        render_logo(missing)
        render_header(missing)

    at = _app_test().from_function(app).run()
    assert not at.exception
    assert at.title[0].value == ":material/database: Media Streaming Data Platform"
