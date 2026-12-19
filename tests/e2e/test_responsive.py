"""Responsive layout checks in a real browser: no page overflow, no clipped or overlapping cards, logos render, N/A is honest.

Run with `python -m pytest tests/e2e` (needs `pip install playwright && playwright install chromium`; skipped otherwise).
"""
import pytest
from layout_probe import PROBE_JS, ROUTES, VIEWPORTS

LOGO_SVG = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 40"><rect width="120" height="40" fill="#c00"/></svg>'


def _page(browser, server, size, theme="light", collapsed=False, logos=True):
    ctx = browser.new_context(viewport={"width": size[0], "height": size[1]}, color_scheme="dark" if theme == "dark" else "light")
    ctx.add_init_script(f"localStorage.setItem('theme-mode','{theme}');localStorage.setItem('nav-collapsed','{'1' if collapsed else '0'}')")
    if logos:   # the real CDN refuses automated traffic, so serve a stand-in image to exercise the component
        ctx.route("https://cdn.brandfetch.io/**", lambda r: r.fulfill(status=200, content_type="image/svg+xml", body=LOGO_SVG))
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.errors = errors
    return page


def _open(page, server, route, wait=1800):
    page.goto(f"{server}/?legacy=1#/{route}")
    page.wait_for_selector("main > *", timeout=15000)
    if route == "channels":
        page.wait_for_selector(".broadcaster-card", timeout=15000)
    page.wait_for_timeout(wait)


def _assert_clean(page, where):
    res = page.evaluate(PROBE_JS)
    assert not page.errors, (where, page.errors)
    assert not res["page"], (where, res["page"])
    assert not res["overlaps"], (where, res["overlaps"])
    assert not res["escapes"], (where, res["escapes"][:5])
    return res


@pytest.mark.parametrize("size", VIEWPORTS, ids=lambda s: f"{s[0]}x{s[1]}")
@pytest.mark.parametrize("collapsed", [False, True], ids=["nav-expanded", "nav-collapsed"])
def test_television_channels_layout(browser, server, size, collapsed):
    page = _page(browser, server, size, collapsed=collapsed)
    _open(page, server, "channels")
    page.wait_for_selector(".broadcaster-card", timeout=15000)
    page.wait_for_timeout(600)
    res = _assert_clean(page, f"channels {size} collapsed={collapsed}")
    cards = page.locator(".broadcaster-card")
    assert cards.count() >= 3
    # every card stays inside its grid and keeps its content inside its own boundary
    grid = page.locator(".broadcaster-grid").bounding_box()
    for i in range(cards.count()):
        box = cards.nth(i).bounding_box()
        assert box["x"] >= grid["x"] - 1 and box["x"] + box["width"] <= grid["x"] + grid["width"] + 1
    assert any(logo["img"] for logo in res["logos"]), "no broadcaster logo rendered an image"
    page.context.close()


@pytest.mark.parametrize("width", [320, 390, 768, 1024, 1280, 1440, 1484, 1920])
def test_broadcaster_columns_follow_available_width(browser, server, width):
    """Columns come from the grid's own width (after the sidebar): 1 below ~600px, 2 from ~600, 3 from ~900, 4 from ~1200, 5 from ~1480."""
    page = _page(browser, server, (width, 900))
    _open(page, server, "channels")
    xs = page.evaluate("[...document.querySelectorAll('.broadcaster-grid > *')].map(e => Math.round(e.getBoundingClientRect().left))")
    available = page.evaluate("document.querySelector('.broadcaster-grid').clientWidth")
    expected = max(1, min(5, (available + 16) // (284 + 16)))
    assert len(set(xs)) == expected, (width, available, len(set(xs)))
    page.context.close()


@pytest.mark.parametrize("size", [(320, 568), (390, 844), (768, 1024), (1484, 920)], ids=lambda s: f"{s[0]}x{s[1]}")
@pytest.mark.parametrize("route", ROUTES)
def test_every_page_has_no_overflow(browser, server, size, route):
    page = _page(browser, server, size, theme="dark")
    _open(page, server, route, wait=1200)
    _assert_clean(page, f"{route} {size}")
    page.context.close()


def test_logo_sizes_and_object_fit(browser, server):
    for width, px in ((1484, 48), (900, 44), (390, 40)):
        page = _page(browser, server, (width, 900))
        _open(page, server, "channels")
        card = page.locator(".broadcaster-card .brand-logo").first.bounding_box()
        assert round(card["width"]) == px and round(card["height"]) == px, (width, card)
        assert page.evaluate("getComputedStyle(document.querySelector('.broadcaster-card .brand-logo img')).objectFit") == "contain"
        page.context.close()
    page = _page(browser, server, (1484, 900))
    _open(page, server, "channels")
    small = page.locator(".brandchip .brand-logo").first.bounding_box()
    assert round(small["width"]) == 24 and round(small["height"]) == 24
    page.context.close()


def test_initials_only_when_logo_unavailable(browser, server):
    page = _page(browser, server, (1484, 900), logos=False)
    page.route("https://cdn.brandfetch.io/**", lambda r: r.abort())
    _open(page, server, "channels", wait=2500)
    assert page.locator(".broadcaster-card .brand-logo.initials").count() >= 3
    page.context.close()


def test_card_contents_and_single_source_line(browser, server):
    page = _page(browser, server, (1484, 900))
    _open(page, server, "channels")
    card = page.locator(".broadcaster-card").first
    text = card.inner_text()
    for label in ("Programmes", "Scheduled broadcasts", "Available channels", "Audience viewers", "Audience share", "Scheduled hours", "View analytics"):
        assert label in text, label
    assert "TVmaze" not in text                 # the source is stated once for the whole grid, not repeated per card
    assert page.locator(".broadcaster-grid + .attr").count() == 1
    page.context.close()


def test_period_without_stored_data_shows_na_not_zero(browser, server):
    page = _page(browser, server, (1484, 900))
    page.goto(f"{server}/?legacy=1#/channels")
    page.evaluate("localStorage.setItem('filters', JSON.stringify({preset:'custom', start:'2019-01-01', end:'2019-01-31', granularity:'day', compare:true}))")
    page.reload()
    page.wait_for_selector(".broadcaster-card", timeout=15000)
    card = page.locator(".broadcaster-card").first
    assert "Schedule not ingested for this period" in card.inner_text()
    values = card.locator(".bm dd").all_inner_texts()
    assert values and all(v == "N/A" for v in values), values
    page.context.close()
