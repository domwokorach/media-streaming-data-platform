# UI design system

The dashboard (`dashboard/web/`) is a dependency-free single-page app: plain JavaScript, DOM and SVG, served by FastAPI at `/`.
Streamlit (`dashboard/app.py`, port 8501 by default) is a separate app. Its behaviour is unchanged, but it shares the design tokens: the palette lives in `.streamlit/config.toml` (light and dark), and `dashboard/style.py` adds Inter, Roboto Mono, card-style metrics, sidebar branding and source badges. Restart Streamlit after pulling, because theme settings are read at startup. The SPA was not migrated to another framework: it has no
build step, which suits Vercel and keeps the CSP strict (`script-src 'self'`, no inline script, no `innerHTML`; a test enforces this).

Inspiration: Material Design 3 (tokens, state layers, Material Symbols), Vercel and Linear (quiet surfaces, hairline borders, dense tables).

## Design tokens (`tokens.css`)

Components use semantic tokens only; a test fails if `shell.css` contains raw colours beyond white logo plates and the demo banner text.

| Token | Light | Dark |
|---|---|---|
| `--background` | #F8FAFC | #09090B |
| `--surface` | #FFFFFF | #18181B |
| `--surface-2` | #F1F5F9 | #27272A |
| `--primary` | #2563EB | #60A5FA |
| `--text` | #0F172A | #FAFAFA |
| `--text-2` | #64748B | #A1A1AA |
| `--border` | #E2E8F0 | #3F3F46 |
| `--success` / `--warning` / `--error` / `--info` | #059669 (emerald) / #D97706 / #DC2626 / #0284C7 | #34D399 / #FBBF24 / #F87171 / #38BDF8 |

Additional tokens: `--*-text` variants (AA-contrast text on the surface), `--on-primary`, spacing `--s1…--s7` (4-48px), radius
`--r-sm…--r-full`, elevation `--e1…--e3`, type scale `--fs-xs…--fs-2xl`, `--touch: 44px`, z-index scale, six data-visualisation colours
`--c1…--c6` per theme (chart series are identified by legend text and tooltips as well as colour; there are no separate patterns/markers) and a sequential
ramp `--seq-*` for heatmaps and the choropleth.

**Typography:** Inter (interface), Roboto Mono (IDs, timestamps, code), Material Symbols Outlined (icons), loaded from Google Fonts
(allowed in `style-src`/`font-src`; no preconnect, because `connect-src` is `'self'`).

## Themes

Light, dark and system. `theme-init.js` runs synchronously in `<head>` and sets `data-theme` before first paint (no flash). The choice is stored in
`localStorage` (`theme-mode`); `system` follows `prefers-color-scheme` live. Charts, tables, icons and focus rings read tokens, so they follow the theme.

## Breakpoints and grid

Mobile first (`shell.css`).

| Device | Width | Grid | Navigation |
|---|---|---|---|
| Mobile / large mobile | 320-767px | 4 columns | Drawer (menu button) + bottom navigation with safe-area insets; filters open in a bottom sheet |
| Tablet | 768-1023px | 8 columns | 72px icon navigation rail |
| Desktop / large | 1024px+ | 12 columns | 264px sidebar, collapsible to the rail (`[data-nav=collapsed]`) |

Card grids use `minmax(min(100%, …), 1fr)` so nothing can force horizontal overflow; tables below 640px collapse to labelled rows.

## Components

All 33 required components are exported on `window.UI`:

| File | Components |
|---|---|
| `components.js` | MetricCard, Sparkline, DateRangePicker, PeriodSelector, ChannelSelector, FilterPanel, DataTable, SearchInput, StatusIndicator, SourceBadge, LoadingSkeleton, EmptyState, ErrorAlert, ExportButton, Pagination, ChannelCard, AudienceLineChart, ViewingAreaChart, ChannelBarChart, MarketShareChart (doughnut), PopulationMap (choropleth), DemographicsChart, ViewingHeatmap |
| `ui-extra.js` | BrandLogo, BroadcasterCard, BroadcasterSelector, ProgrammeCard, NewsCard, ChartCard, Scatter, ProgressIndicator, Tooltip, Modal, Drawer, BottomSheet, Confirm, Toast, ErrorState, Breadcrumbs, ThemeToggle |
| `ui-shell.js` | AppShell, Sidebar, NavigationRail, MobileNavigation, Header, GlobalSearch, Auth |

Behaviour shared by all of them: 44px touch targets, visible `:focus-visible` rings, keyboard operation, `prefers-reduced-motion`
respected, `forced-colors` supported. Overlays (Modal, Drawer, BottomSheet) trap focus, close on Esc, restore focus and lock scroll.

`ChartCard` wraps every chart: title, an accessible text summary, zoom/pan on long series, and export (SVG, PNG, CSV with formula-injection neutralised).

## Data-provider components (`views-providers.js`)

`ProviderBadge` (icon + text label + severity colour, never colour alone), `ProviderCard` (message, source, classification, refresh frequency, last sync, licence),
`ProvidersStrip` (all sources on Overview), `QuotaMeter` and `YouTubeChannelCard` (BrandLogo, concurrent viewers or N/A, per-stream list, hidden counts shown as "count hidden").
The header indicator shows the most important provider state; an unavailable metric card shows a specific reason (`m.reason`) rather than a generic label.
The dashboard refreshes every 30 seconds; the server polls YouTube every 60 seconds on its own schedule.

## Navigation

Analytics (Overview, Weekly, Monthly, Yearly, Population & Audience, Television Channels, Streaming Platforms, YouTube Live, TV Schedule, News; plus the
preserved Programme Catalogue, Audience Analytics, UK Television), Platform Engineering (Data Catalogue, Data Products, Data Pipelines, API
Monitoring, Data Quality, Infrastructure, Deployment History, System Health) and Administration (Settings, Documentation, Theme Preferences).
Infrastructure needs an **admin** key and Deployment History an **operator** key; the server enforces this (`/platform/infrastructure`,
`/platform/deployments`), the UI only hides the data. The key is held in `sessionStorage` for the tab and sent as `X-API-Key`.

## Broadcaster logos (`BrandLogo`)

`https://cdn.brandfetch.io/{domain}?c={client_id}` for BBC, ITV, Channel 4, Channel 5 and Sky (`services/tv/platform.py` maps channels to those
five broadcasters; anything else gets initials, never a guess). Logos are lazy, sized with `object-fit: contain`, never recoloured, have alt text
`"{name} logo"`, and fall back to initials when disabled, unmatched or broken. Logos sit on a white plate in both themes so marks stay legible without being recoloured.

**Registry and mapping.** `services/tv/brands.py` is the single source of truth: five broadcasters (domain, documented channels, a match
rule, explicit aliases such as `5`, `5STAR`, `5USA`). Matching is case-insensitive, normalises whitespace/punctuation/`&`, and is anchored
so `Skyline`, `E40`, `Channel 40`, `Dave` and `Netflix` never match. `GET /api/v1/tv/brands` returns the map for **every stored channel**
(not just the current date window), the documented channels and any validated `?names=` extras, with `channel_match` saying whether each
came from an alias or a rule. A channel resolves to its parent broadcaster's logo, and the alt text says so ("BBC logo (parent
broadcaster of BBC Two)"); it is never labelled as the channel's own logo.

**`BrandLogo` states.** Initials hold the space while the image loads invisibly (no layout shift, no broken-image box), then swap in;
error, a 0-pixel image or an 8 s timeout (started only once the logo is on screen, so lazy loading cannot cause a false timeout) fall
back to initials or a Material icon. A domain that failed is not requested again in the session. System Health > Broadcaster logos lists
which logos loaded or fell back and why.

| Size class | Desktop | Tablet (<1024) | Mobile (<768) | Used for |
|---|---|---|---|---|
| `card` | 64 | 56 | 48 | broadcaster cards |
| `rank` | 40 | 36 | 32 | channel cards, rankings, programme details |
| `table` | 32 | 28 | 24 | schedule and data tables, programme cards |
| `legend` | 24 | 24 | 20 | chart legends (known broadcasters only) |
| `filter` | 24 | 24 | 20 | channel filters, chips, news |

Logos sit on a neutral white tile (`object-fit: contain`, never stretched, cropped or recoloured) so they stay legible in dark mode.

Constraints from Brandfetch's terms (checked against their docs): the URL must be embedded in an `<img>` (no programmatic fetching or caching), the
browser must send the origin as `Referer` (so `Referrer-Policy` is `strict-origin-when-cross-origin`), and the CSP allows `cdn.brandfetch.io` only
when `BRANDFETCH_ENABLED=true`. The logo is the *broadcaster's* mark, not the individual channel's. These are third-party trademarks: check each
broadcaster's brand guidelines before enabling on a public site. The client ID is public by design; never put a Brandfetch API key in client code.

## News

`GET /api/v1/news` serves headlines from BBC, Sky and Channel 4 RSS (ITV's feed was unreachable when tested and is reported as unavailable). Items are
text-only: feeds are parsed with DTD/entity rejection and a 2 MB cap, markup is stripped, links must be https on the publisher's host, thumbnails are
not shown, every card links to the original article with attribution. Cached 15 minutes with a stale fallback.

## Data honesty

Every metric carries a `SourceBadge` with classification and source. Audience figures are **N/A** unless a real measurement source supplied them;
TVmaze ratings are labelled "rating, not audience viewing figures"; synthetic data appears only in Demo Mode with a visible banner and label.

## Accessibility

Target WCAG 2.2 AA. Skip link, landmarks, one `h1` per view, labelled controls, `aria-live` toasts, `inert` off-screen drawer, status shown with
icon + text (not colour alone), chart text summaries, keyboard-operable chart points. Verified with axe-core in a real browser (see Testing).

## Testing

| Layer | Command | Covers |
|---|---|---|
| Python | `pytest` | tokens match the palette, no raw colours, no `innerHTML`, 33 components exported, responsive/a11y CSS present, security headers |
| jsdom | `node tests/js/charts.test.js` | component behaviour (BrandLogo fallback, ChartCard zoom/export, Modal focus trap, NewsCard XSS safety …) |
| jsdom | `node tests/js/smoke.js` | every route renders against a live server |
| Browser | `node tests/e2e/responsive.cjs [--full] [--shots=dir]` | Playwright + axe: every route × viewport × theme: overflow, nav mode, touch targets, axe violations, console errors; plus drawer, sheet, search, theme, chart-menu and focus-trap interactions |

The browser suite needs `playwright` and `axe-core` (not project dependencies; install them in a scratch directory) and a running server
(`BASE_URL`, default `http://127.0.0.1:8000`). It **stubs the Brandfetch CDN** (Brandfetch forbids programmatic access and redirects automated
clients), so it verifies our embedding code, not the real logo files; check those once in a normal browser.
