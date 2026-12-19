# Frontend (React, shadcn/ui, ReUI, Tailwind)

The dashboard is a React + TypeScript single-page app (the **app shell**) served by the existing FastAPI app. It replaces the vanilla page as the default at `/`; the original vanilla dashboard is still available at `/?legacy=1`. The Python backend, BigQuery integration, authentication, environment variables, REST contracts and Vercel configuration are unchanged.

**Why Vite and not Next.js.** Next.js would need its own server runtime and routing, which conflicts with the existing FastAPI static serving and the Python-only Vercel deployment. Vite builds plain static files into `dashboard/web/react` that FastAPI's existing `/assets` mount serves, so local Python, Docker, Cloud Run and Vercel keep working with no Node step at deploy time.

## Layout

```
frontend/
  app.html                     entry page of the shell (Inter + Material Symbols, tokens.css, theme-init.js; no inline scripts)
  src/app.tsx                  mounts <Shell/> with TooltipProvider and Toaster
  src/app/                     shell, nav model, hash router, theme, command search, provider status, legacy frame, error boundary
  src/pages/                   one lazy chunk per page
  src/components/              application components (charts, server-grid, split-view, schedule-calendar, broadcaster-card, ...)
  src/components/ui, reui/     shadcn and ReUI registry components (see "Registry components")
  src/components/examples/     the eight requested ReUI blocks exactly as installed (reference, not bundled)
  src/lib/                     api.ts (typed, cancellable, cached), types.ts (response contracts), filters.ts, format.ts
  src/main.tsx                 legacy bridge (window.MsdpReact) used by the vanilla dashboard under ?legacy=1
dashboard/web/react/           BUILD OUTPUT (committed): app.html, app.js, bridge.js, style.css, chunks/
```

## Shell and navigation
* shadcn **Sidebar** (collapsible to an icon rail; a sheet drawer below 768px), **Breadcrumb**, **Command** dialog search, header with reporting-period picker (Calendar + presets, bottom sheet below 1280px), provider status (icon **and** text), manual refresh, light/dark toggle. Mobile adds a bottom navigation for the primary pages.
* Navigation is `src/app/nav.ts`: Analytics, Platform Engineering and Administration exactly as specified, with Google Material Symbols icons. Routes are the existing hash routes (`#/overview`, `#/weekly`, ...), so bookmarks keep working. Restricted pages (Infrastructure: admin, Deployment History: operator) show a lock and keep their server-side checks.
* Global search (`/` or Ctrl/Cmd+K) lists pages instantly and searches TVmaze programmes and people (debounced, cancellable).
* Automatic refresh every 2 minutes while the tab is visible, plus the header button (clears the cache and reloads every mounted request). A stale-data notice appears when the last TVmaze sync is older than twice the refresh interval.

### Pages in React
Overview (four sections: UK Television Audience, Television and Streaming, YouTube Live, Platform Health), Weekly/Monthly/Yearly Analytics, Population and Audience, Television Channels, UK Television, Streaming Platforms, YouTube Live, Netflix Top 10, Reported UK Viewing, Programme Catalogue, TV Schedule, News, Broadcasters, Analytics Workspace, Data Catalogue, Data Pipelines, API Monitoring, Data Quality, System Health, Documentation, Theme Preferences.

### Pages still hosted from the original dashboard
Data Products, Infrastructure, Deployment History, Settings, Audience Analytics, Streaming Schedule, People Directory, Search, Programme/Episode/Person pages, API Explorer, Data Sources. The shell shows them in a same-origin frame (`/?legacy=1&embed=1#/route`, chrome hidden, height follows content, theme synced). They keep their own API-key handling and access gating. Migrating them is the remaining work; the frame is deliberately a stop-gap.

## Design system
Neutral palette from the existing tokens (`dashboard/web/tokens.css`), emerald for healthy, amber for warnings, red for failures, Inter, subtle borders, 8-12px radii. Tailwind maps semantic names (`background`, `card`, `muted-foreground`, `border`, `primary`, `chart-1..5`, `success`, `warning`, `destructive`) onto those tokens, so one palette drives both UIs and both themes (`data-theme`). Status is never colour only (icon + label). `prefers-reduced-motion` is honoured; focus rings are visible; icon-only controls have accessible names; there is a skip link.

## Registry components
Installed through the shadcn CLI (style `base-nova`, registry `@reui` in `components.json`): sidebar, breadcrumb, button, card, badge, input, select, command, dropdown-menu, calendar, popover, chart, table, tabs, sheet, dialog, alert-dialog, tooltip, skeleton, alert, progress, pagination, separator, scroll-area, sonner, resizable, plus ReUI `c-calendar-22`, `c-chart-25`, `c-data-grid-5`, `c-event-calendar-1`, `c-icon-stack-3`, `c-icon-tile-8`, `c-resizable-4`, `c-chart-5` (see `docs/FRONTEND.md` history and `src/components/examples`). Existing files were never force-overwritten (the CLI was answered "no" to every overwrite prompt).

| ReUI block | Actual component | Used for |
|---|---|---|
| `c-calendar-22` | Calendar in a Card with an event list | Reporting-period selection (range calendar + resolved period) |
| `c-chart-25` | RadialBarChart, 0-100 scale | Percentages only (availability, success, coverage, cache hit rate, completeness); missing values listed as N/A |
| `c-chart-5` | Grouped BarChart | Comparisons and trends (also stacked bars, linear vs on-demand) |
| `c-data-grid-5` | TanStack Table v9 DataGrid | All data tables: server-side paging where the API pages, search, filters, sorting, column visibility, row selection, CSV/JSON export |
| `c-event-calendar-1` | EventCalendar | TV schedule (Europe/London), read-only |
| `c-icon-stack-3` / `c-icon-tile-8` | IconStack / IconTile | Broadcaster cards, metric tiles |
| `c-resizable-4` | react-resizable-panels | Catalogue + detail, schedule + programme, API requests + inspection, workspace; layouts saved locally; drawers on small screens |

Line, stacked-area and donut charts are Recharts compositions on the same `ChartContainer` (`charts.tsx`): `TrendChart`, `DonutChart`, `BarTrend` (also stacked), `RadialScores`. Every chart prints its unit, reporting period and source, shows an empty state instead of estimated values, and keeps incompatible measurements on separate charts.

Patches to registry code: `ui/chart.tsx` (colours as CSS variables instead of an inline `<style>`, because the CSP is `style-src 'self'`), `ui/sidebar.tsx` (no cookie write; state kept in `localStorage`), `ui/sonner.tsx` (our theme hook instead of `next-themes`), local `cn()` (clsx + tailwind-merge). Sonner's stylesheet is bundled for the same CSP reason.

## Data and security
* `src/lib/types.ts` mirrors the FastAPI responses in use. `api.ts` requests same-origin `/api/v1` only, supports `AbortSignal`, caches 30 s, de-duplicates identical in-flight requests and raises structured errors; pages show loading skeletons, empty states, error blocks with retry and an error boundary around each page.
* No API keys, `CRON_SECRET`, operator credentials or BigQuery JSON exist in the bundle and there are no `VITE_*` variables (tests enforce this). Operator/admin features stay on the server; the key an operator types in Settings lives in `sessionStorage` for that tab only, exactly as before.
* CSP is unchanged except `frame-ancestors 'self'` / `X-Frame-Options: SAMEORIGIN` (needed for the same-origin legacy frame).
* Unavailable measurements render `N/A` with the reason. YouTube figures appear only while the provider reports `connected`. TVmaze metadata, Netflix rankings and YouTube viewers are never presented as UK television audience.

## Commands
```bash
cd frontend
pnpm install
pnpm dev          # Vite on :5173, /api proxied to 127.0.0.1:8051
pnpm lint         # ESLint (typescript-eslint, react-hooks); registry components are excluded
pnpm typecheck
pnpm test         # Vitest + Testing Library (39 tests)
pnpm build        # writes ../dashboard/web/react
```
TypeScript is pinned to 5.9 because typescript-eslint does not support TypeScript 7 yet. **The build output is committed**; after changing `frontend/src` run `pnpm build` and commit `dashboard/web/react` (CI fails if it differs). `.vercelignore`/`.dockerignore` keep `frontend/node_modules` and sources out of deployments.

## Deployment
No change to Vercel (`vercel.json`, Python entrypoint), Docker (`COPY dashboard/web`) or Cloud Run. After pulling this change, **restart a running dev server** (`uvicorn --reload` watches Python files, not the new static page logic in an already-started process) and hard-refresh the browser once. Set nothing new; no new environment variables are required.

## Quality assurance performed
* **Responsive and theme matrix (real browser, Chrome):** 32 routes x light and dark. Key pages (Overview, Weekly, Television Channels, Programme Catalogue, TV Schedule, API Monitoring, YouTube Live, System Health) at 320, 375, 390, 430, 768, 1024, 1280, 1440 and 1920px; every other page at 320, 768 and 1440px. 288 page renders in the final matrix, each measuring page-level horizontal overflow, elements extending past their container (outside scroll containers), runtime errors, `role=alert` error blocks, blank pages and unfinished loading states. Result: no overflow, no clipped containers, no errors, no blank pages. The matrix found and drove these fixes: header overflow at 768px, touch targets below 40px on phones (grid column menu, calendar navigation, provider button), tiny Material Symbols in the bottom navigation, month-grid calendar chips too small to tap on phones (phones now start in the agenda view), and stale unhashed assets after a deploy (revalidation headers).
* Frames were used to render true 320-1920px viewports; a headless Playwright/axe run is not part of this change.
* **Manual interaction checks:** navigation, command search, theme toggle, period picker, refresh, row selection -> detail panel, calendar event -> programme panel, grid search, sorting, pagination, column visibility, CSV/JSON export, resizable panels, bottom sheets and drawers.
* **Automated:** Python 644 tests (including `tests/test_react_frontend.py`: build served with correct MIME and caching headers, no secrets or public env access in the bundle, same-origin requests only, CSP compatibility, no CSS collisions, default page and `?legacy=1`, frame policy, token palette), Ruff, ESLint, TypeScript, 39 Vitest tests (navigation model and required entries, restricted-page locks, theme, provider status icon + text, command search, refresh, chart N/A and empty states, server grid, event calendar, split view, brand fallback, API client), production build, deterministic build check.
* **Tested API connections** (all through the existing endpoints, response contracts unchanged): `/analytics/overview|weekly|monthly|yearly|population|channels|streaming|broadcasters|range|quality`, `/analytics/youtube/live|history`, `/audience/reported`, `/tv/schedule|streaming|programmes|networks|genres|brands`, `/tvmaze/search|monitoring|schedule/coverage|sync/status|export`, `/providers`, `/status`, `/health`, `/ready`, `/ingestion/runs`, `/platform/catalogue`, `/news`.
* Screenshots: `docs/screenshots/shell-overview-desktop-dark.jpg`, `shell-mobile-390-and-tablet-768-dark.jpg`, plus the earlier `react-*` images.

## Browser behaviour notes
* Without a build (`dashboard/web/react` missing) FastAPI serves the vanilla dashboard. `?legacy=1` always does.
* The Demo Mode toggle exists only in the vanilla filter bar (`/?legacy=1`); Demo Mode is off by default.
* `/api/v1` rate limiting (120 requests/minute per IP by default) applies to the UI as to any client; automated sweeps should raise `RATE_LIMIT_PER_MINUTE` on a throwaway instance.
