# Design system

This page sets out the dashboard's design tokens, themes, typography, spacing, accessibility rules, logo and icons. The tokens live in [`dashboard/theme/tokens.py`](../dashboard/theme/tokens.py) and are applied through Streamlit's native theming in [`.streamlit/config.toml`](../.streamlit/config.toml). There is no custom CSS or JavaScript.

## Colour tokens

| Token | Value | Use |
| --- | --- | --- |
| Primary | `#2563EB` | Primary buttons, active navigation, focus, links (light) |
| Primary hover | `#1D4ED8` | Darker primary; link text on light backgrounds |
| Secondary | `#64748B` | Neutral icons and secondary marks |
| Success | `#059669` | Success icons and marks |
| Warning | `#D97706` | Warning icons and marks |
| Error | `#DC2626` | Error icons and marks |
| Information | `#0284C7` | Informational marks |
| Light background / surface | `#F8FAFC` / `#FFFFFF` | Page and card or sidebar background (light) |
| Dark background / surface | `#0F172A` / `#1E293B` | Page and card or sidebar background (dark) |
| Light text / dark text | `#0F172A` / `#F1F5F9` | Body text |
| Light border / dark border | `#E2E8F0` / `#334155` | Borders and dividers |

### Accessible text shades

The status tokens are used for icons, borders and chart marks, which need 3:1 contrast (WCAG 2.2, 1.4.11). Several fall below the 4.5:1 required for text (warning `#D97706` is 3.0:1 on the light background), so status *text* uses a shade per theme that passes 4.5:1 on both the background and the surface:

| Streamlit colour | Text on light | Text on dark |
| --- | --- | --- |
| blue (primary, info) | `#1D4ED8` | `#93C5FD` |
| emerald (success) | `#047857` | `#34D399` |
| orange (warning) | `#B45309` | `#FBBF24` |
| red (error) | `#B91C1C` | `#FCA5A5` |
| gray (neutral) | `#475569` | `#CBD5E1` |

Chart palettes are separate per theme, and every colour passes 3:1 against both of its theme's surfaces. White text on the primary button is 5.2:1. `tests/test_components.py` checks all of these ratios and checks that `config.toml` matches the tokens.

## Themes

`.streamlit/config.toml` defines `[theme.light]` and `[theme.dark]`. Streamlit therefore offers **Light**, **Dark** and **Use system setting** (the default, following the operating system) in the app menu (⋮ → Settings), and remembers the choice in the browser. Status colours, badges, tables and charts take their colours from the theme, so they stay consistent in both modes. An in-app toggle is not provided, because switching themes from code needs unsupported DOM manipulation.

## Typography, spacing and shape

- **Typography:** Streamlit's bundled sans-serif font (Source Sans), so no web font request is made. Inter is not bundled; to adopt it, add it under `[[theme.fontFaces]]` with self-hosted files.
- **Spacing scale:** 4, 8, 12, 16, 24, 32 and 48 px (`SPACING_PX`). Layout uses Streamlit's `gap` presets, which sit on this scale.
- **Radius:** 8 px for components and buttons (`baseRadius`, `buttonRadius`).
- **Icon sizes:** 16, 20, 24 and 32 px (`ICON_SIZES_PX`), enforced by `icon_html()`.
- **Hierarchy:** breadcrumb (section › page), page header with icon and divider, a data-source badge and one-line purpose, then `subheader` sections.

## Accessibility (WCAG 2.2 AA target)

- Status is never shown by colour alone: every badge pairs an icon with text, and has a tooltip explaining it.
- Every metric says whether it is measured, a proposed target, an estimate or not available, with "synthetic data" where it applies.
- Keyboard navigation and visible focus come from Streamlit's native widgets. The app adds no custom interactive elements.
- Motion is limited to Streamlit's own spinners and toasts. There are no custom animations.
- Layouts use `st.columns`, which stack on narrow screens. Metric rows hold at most four cards.
- Not verified: no screen-reader or automated accessibility audit (such as axe) has been run.

## Logo

| Property | Value |
| --- | --- |
| File | [`dashboard/assets/images/media_streaming_data_platform_icon.png`](../dashboard/assets/images/media_streaming_data_platform_icon.png) |
| Format | PNG, 1254 × 1254 px, RGBA with a transparent background |
| Aspect ratio | 1:1 |
| Code reference | `LOGO_PATH` in [`dashboard/components/branding.py`](../dashboard/components/branding.py), resolved with `pathlib` relative to the `dashboard` package |

The logo is a flat mark: a cloud, a play button with signal arcs, and a database with connected nodes. Use the supplied file as it is. Do not recolour, crop, stretch, add effects to it or redraw it.

### Where the logo appears

| Placement | How it is rendered | Size |
| --- | --- | --- |
| Sidebar, top left (sidebar open) | `st.logo(size=44)` | 44 px max height |
| App header, top left (sidebar collapsed) | `st.logo(icon_image=..., icon_size=40)` | 40 px max height |
| Overview page header | `st.image(width=48)` beside the page title | 48 px wide |
| Browser tab | `st.set_page_config(page_icon=...)` | Scaled by the browser |
| GitHub README | Relative `<img>` link, `width="120"` | 120 px wide |

The mark is square, so setting either its width or its height keeps it in proportion.

### Fallback

If the logo file is missing, `brand_mark()` returns the Google Material Symbol `:material/database:`. The favicon, the sidebar logo and the page title all use that symbol instead, and the dashboard still starts.

## Logo colour

These are the measured dominant colours of the logo. Contrast is measured against Streamlit's default light (`#FFFFFF`) and dark (`#0E1117`) backgrounds.

| Role in logo | Approximate hex | On light | On dark |
| --- | --- | --- | --- |
| Navy (play tile, database, nodes) | `#004BD3` | 7.4:1 | 2.6:1 |
| Blue (cloud) | `#017BFF` | 4.2:1 | 4.5:1 |
| Teal (signal and data lines) | `#01E2BB` | 1.7:1 | 11.1:1 |
| White (play symbol, database bands) | `#FFFFFF` | — | — |

The mark works on both themes because each theme has at least one strong colour pair. On light backgrounds the navy and blue carry the shape. On dark backgrounds the teal and blue do. The navy shapes are weaker on dark (2.6:1, below the 3:1 guideline for graphics), but they contain white detail and are framed by blue and teal, so the mark stays recognisable. These colours are for the logo only. The interface uses the colour tokens above.

## Icons

- **Branding:** the supplied logo only.
- **Navigation and functional UI:** Google Material Symbols, always through the registry (`icon("database")`). See [material-symbols.md](material-symbols.md).
- Do not use emoji as interface icons. The previous `📊` favicon has been replaced by the logo.
