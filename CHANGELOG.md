# Changelog

Notable changes to this project. Dates are in UTC.

## Unreleased

### Added

- Sidebar navigation polish: the shadcn sidebar colour tokens (`--color-sidebar*`) were never defined, so hover, active and focus classes produced no CSS; they now map onto the design tokens. Rounded items with 150 ms ease-in-out background/colour transitions, a blue active tint with a 3 px indicator (text uses `--primary-text`, 5.6:1 in light mode), press feedback (disabled under reduced motion), 200 ms ease-in-out collapse, label tooltips only on the collapsed rail (no more tooltip repeating a visible label), explanatory tooltips for restricted items, a compact icon rail on tablets (768-1023 px) that never overwrites the desktop preference, and the mobile drawer now also closes on any hash navigation. Routes, permissions and APIs are unchanged.
- Barb weekly viewing summary from S3 (`barb/raw/Weekly-Viewing-Summary-Report.csv`) through the existing importer: definitions verified against the file's own numbers, no import without confirmed reporting dates, duplicate prevention (content hash/ETag) and explicit revisions, durable processed copies in S3, change only between comparable periods, `/api/v1/ingestion/s3/*` endpoints and CLI (`barb-inspect|barb-import|barb-status`), S3 ingestion status tab, and a "historical, not real-time" label on the audience page. `/api/audience*` now default to the latest imported period type.
- Ofcom Analytics: five Ofcom datasets read from S3 (`media-streaming-ofcom-data`, `eu-west-2`) with Boto3 (`botocore[crt]` for `aws login` profiles), schema-validated, streamed (73 MB CSV) and cached by ETag; `/api/v1/ofcom/*` endpoints, `python -m services.ofcom` CLI, a responsive Ofcom Analytics page (Shadcn UI, Tailwind, ReUI) with attribution, reporting period and freshness, Lambda IAM role with read-only bucket access, and a sixth chart colour. See README and ARCHITECTURE.
- Barb weekly viewing summary (authorised CSV import), change versus previous comparable period, viewing hours, ONS-vs-Barb population separation, and `/api/audience`, `/api/audience/history`, `/api/viewing-hours`, `/api/population`, `/api/youtube/live`, `/api/sources/status`. New "UK Audience (Barb)" page; Population and YouTube Live pages updated. See README.
- YouTube live: explicit per-channel `status` (live, not_live, scheduled, viewers_unavailable, api_key_missing, quota_exceeded, api_error, connection_error, stale), thumbnails, statistics, last-checked time.
- Fixed: after a failed YouTube poll with no stored streams, channels reported "no active livestream" (shown as "Not live"/N/A). A failed or stale check now reports its own status.
- Full React app shell as the default dashboard (`/`; original at `/?legacy=1`): shadcn Sidebar/Breadcrumb/Command, header with period picker, provider status, refresh and theme toggle, mobile bottom navigation, new Overview with four sections, Weekly/Monthly/Yearly, Population, UK Television, YouTube Live, Netflix Top 10, Reported UK Viewing, News, Data Catalogue, System Health, Documentation and Theme pages, line/area/donut/stacked charts, ESLint. Success colour is now emerald. `frame-ancestors` is `'self'` for the same-origin legacy frame.
- React frontend (`frontend/`): Vite + React 19 + TypeScript + Tailwind v4 + shadcn/ui + ReUI (`c-calendar-22`, `c-chart-25`, `c-data-grid-5`, `c-event-calendar-1`, `c-icon-stack-3`, `c-icon-tile-8`, `c-resizable-4`, `c-chart-5`). Ten pages migrated incrementally behind a bridge with vanilla fallback (`?legacy=1`); server-driven data grids, schedule calendar, resizable workspaces with saved layouts, broadcaster cards redesigned with IconStack/IconTile. Build committed to `dashboard/web/react`. See `docs/FRONTEND.md`.
- TVmaze catalogue: allow-listed, validated, cached access to search, lookups, schedules, shows, seasons, episodes, people, credits, updates and embedding (`/api/v1/tvmaze/*`); additive SQLite migrations (seasons, catalogue episodes, people, credits, alternative titles, images, schedule coverage, sync state/log, change log); incremental `/updates` sync with checkpoints, resumable index ingestion, schedule backfill; UK/global/local streaming scope; broadcaster matching by verified TVmaze ids; per-endpoint API monitoring; new dashboard pages (Broadcasters, Streaming Schedule, People Directory, Search, API Explorer, Data Sources, programme/episode/person pages). See `docs/TVMAZE.md`.
- Fixed: broadcaster cards showed zeros for periods whose schedule had never been ingested; they now report coverage and `not_ingested`.
- Changed: programme detail uses one embedded TVmaze request instead of four; `/tv/search` shares the catalogue cache; the nav label "UK Television" is now "UK Television Overview".

- Application logo at `dashboard/assets/images/media_streaming_data_platform_icon.png`, stored in the repository and resolved with `pathlib`.
- Reusable dashboard components in `dashboard/components/`: `branding.py` (constants, logo path, fallback), `sidebar.py` (native `st.logo` and controls) and `header.py` (Overview header).
- The logo in the sidebar (44 px), in the collapsed-sidebar header (40 px), on the Overview page header (48 px) and as the browser favicon.
- Fallback to the Material Symbol `:material/database:` when the logo file is missing.
- `tests/test_branding.py`, covering asset, fallback, README link and Docker context checks, plus Streamlit `AppTest` rendering.
- `docs/design-system.md` and `docs/ui-components.md`.
- A centred logo header in the README, using a repository-relative image link.

### Changed

- Page title changed from "Media Streaming | Audience Analytics" to "Media Streaming Data Platform".
- The favicon changed from the 📊 emoji to the logo.
- The sidebar now opens expanded on first load.
- CI installs `dashboard/requirements.txt` so the Streamlit `AppTest` cases run.
