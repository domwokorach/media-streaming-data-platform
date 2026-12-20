# UI design system

This document describes the dashboard frontend as implemented in [`frontend/`](frontend/) and verified against `frontend/package.json`, `frontend/components.json` and `frontend/src/` on 20 December 2026.

## Contents

- [Stack and what is installed](#stack-and-what-is-installed)
- [Design tokens](#design-tokens)
- [Typography](#typography)
- [Light and dark themes](#light-and-dark-themes)
- [Layout and responsive navigation](#layout-and-responsive-navigation)
- [Metric cards](#metric-cards)
- [Analytics charts](#analytics-charts)
- [Data tables](#data-tables)
- [Loading, empty and error states](#loading-empty-and-error-states)
- [Data honesty in the UI](#data-honesty-in-the-ui)
- [Accessibility](#accessibility)
- [Testing](#testing)
- [Legacy dashboard and Streamlit](#legacy-dashboard-and-streamlit)

## Stack and what is installed

| Library | Version (`package.json`) | Role |
| --- | --- | --- |
| React, React DOM | ^19.3.1 | UI runtime |
| TypeScript, Vite | ~5.9, ^8.4 | Language and build. Output is committed to `dashboard/web/react` |
| **Tailwind CSS** | ^4.3.5 (`@tailwindcss/vite`) | Utility styling. Only `theme.css` and `utilities.css` are imported, with no global reset, so the legacy stylesheets sharing the page keep working |
| **Shadcn UI** | CLI-installed sources in `src/components/ui` (`components.json`: style `base-nova`, base colour `neutral`, CSS variables, icon library `lucide`) | Component sources owned by this repo, built on **Base UI** (`@base-ui/react`) rather than Radix |
| **ReUI** | Registry `@reui` in `components.json`; sources in `src/components/reui` | `data-grid` (TanStack Table based), `event-calendar`, `icon-tile`, `icon-stack`, `badge` |
| Recharts | 3.8.0 | Charts, wrapped by the shadcn `chart` component |
| TanStack Table / Virtual | ^9.3.1 / ^3.15.4 | Data grids |
| `lucide-react`, Google Material Symbols | ^1.94.0, web font | Icons: Lucide inside components, Material Symbols in navigation |
| `cmdk`, `sonner`, `react-day-picker`, `react-resizable-panels`, `date-fns` | see `package.json` | Command search, toasts, calendar, split panes, dates |
| `class-variance-authority`, `clsx`, `tailwind-merge`, `tw-animate-css` | see `package.json` | Variants and class merging |

Installed shadcn components (`src/components/ui`): alert, alert-dialog, avatar, badge, breadcrumb, button, calendar, card, chart, checkbox, command, dialog, dropdown-menu, input, input-group, label, pagination, popover, progress, resizable, scroll-area, select, separator, sheet, sidebar, skeleton, sonner, spinner, switch, table, tabs, textarea, tooltip.

Not used: Next.js (the app is a Vite SPA served by FastAPI, with hash routes such as `#/overview`), Radix UI, Material UI. The original dashboard under `dashboard/web/` is plain JavaScript and is kept for a few pages (see [Legacy dashboard and Streamlit](#legacy-dashboard-and-streamlit)).

## Design tokens

The palette is defined once as CSS custom properties in [`dashboard/web/tokens.css`](dashboard/web/tokens.css). [`frontend/src/index.css`](frontend/src/index.css) maps Tailwind and shadcn names onto them (`@theme inline`), so one palette drives both the React app and the legacy pages. Components use semantic names (`bg-background`, `text-muted-foreground`, `border`, `text-destructive`) and never raw colours.

| Token | Light | Dark |
| --- | --- | --- |
| `--background` | `#F8FAFC` | `#09090B` |
| `--surface` (cards, popovers) | `#FFFFFF` | `#18181B` |
| `--surface-2` (muted) | `#F1F5F9` | `#27272A` |
| `--primary` / `--on-primary` | `#2563EB` / `#FFFFFF` | `#60A5FA` / `#09090B` |
| `--text` / `--text-2` | `#0F172A` / `#64748B` | `#FAFAFA` / `#A1A1AA` |
| `--border` | `#E2E8F0` | `#3F3F46` |
| `--success` / `--warning` / `--error` / `--info` | `#059669` / `#D97706` / `#DC2626` / `#0284C7` | `#34D399` / `#FBBF24` / `#F87171` / `#38BDF8` |
| `--*-text` variants | Darker shades for AA-contrast text on the surface | Same as base |
| `--c1` to `--c6` (chart series) | `#2563EB #0D9488 #D97706 #9333EA #DB2777 #0284C7` | `#60A5FA #2DD4BF #FBBF24 #C084FC #F472B6 #38BDF8` |
| `--seq-1` to `--seq-5` | Blue sequential ramp for heatmaps and maps | Reversed ramp |

Other tokens: spacing `--s1` to `--s7` (4 to 48 px), radii `--r-sm` to `--r-full` (6, 8, 12, 16 px, full), elevation `--e1` to `--e3`, z-index scale, `--sidebar-w: 264px` and `--header-h: 56px` for the legacy shell. Tailwind radii are `sm 6px`, `md 8px`, `lg 12px`, `xl 16px`. shadcn sidebar tokens (`--color-sidebar*`) and chart tokens (`--color-chart-1..5`, `--chart-6`) are mapped to the same variables.

## Typography

- **Inter** (400, 500, 600) for the interface, **Roboto Mono** (400, 500) for identifiers and code, and **Material Symbols Outlined** for navigation icons. All three are loaded from Google Fonts in `frontend/app.html`, which the Content Security Policy permits.
- Scale: 12, 13, 14 (default body), 16, 20 and 24 px (`--fs-xs` to `--fs-2xl`), line height 1.5. Page titles are `text-xl font-semibold`, metric values `text-2xl font-semibold tabular-nums`, and helper and source text `text-xs`.
- Numbers use `tabular-nums` so values align across cards and tables.

## Light and dark themes

Three modes: **system**, **light** and **dark** (`src/app/theme.ts`). The choice is stored in `localStorage` under `theme-mode`; `system` follows `prefers-color-scheme`. The resolved theme is written to `document.documentElement.dataset.theme`, and Tailwind's `dark:` variant is bound to `[data-theme=dark]`. A synchronous `theme-init.js` sets the attribute before first paint to avoid a flash. Charts, tables, focus rings and the sidebar read tokens, so they follow the theme automatically. The header has a toggle (accessible name "Switch to dark theme" or "Switch to light theme") and the Theme Preferences page offers all three modes.

## Layout and responsive navigation

The shell (`src/app/shell.tsx`) uses the shadcn **Sidebar**, a sticky 56 px header and a centred `main` (max width 1760 px, padding 16 px on phones and 24 px from 768 px).

| Layout | Width | Navigation | Header and filters |
| --- | --- | --- | --- |
| Mobile | below 768 px | Sidebar becomes a sheet drawer (18 rem); fixed bottom navigation with the four pages marked `bottom` in `nav.ts` (Overview, Television Channels, TV Schedule, News) plus a **More** button that opens the drawer, with safe-area padding | Period picker opens a bottom sheet; controls are at least 40 px tall |
| Tablet | 768 to 1023 px | Sidebar starts collapsed to an icon rail (3 rem), expandable | Period picker opens as a sheet below 1280 px |
| Desktop | 1024 px and above | Sidebar expanded (16 rem) by default, collapsible to the icon rail; the choice is remembered (`nav-collapsed`) and `Ctrl/Cmd+B` toggles it | Inline period picker, command search field (`/` or `Ctrl/Cmd+K` opens it) and provider status |

Navigation lives in `src/app/nav.ts` in three groups: **Analytics** (Overview, Weekly, Monthly and Yearly Analytics, UK Audience (Barb), Population and Audience, Television Channels, UK Television, Streaming Platforms, YouTube Live, Netflix Top 10, Reported UK Viewing, Ofcom Analytics, Programme Catalogue, TV Schedule, News), **Platform Engineering** (Data Catalogue, Data Products, Data Pipelines, API Monitoring, Data Quality, Infrastructure, Deployment History, System Health) and **Administration** (Settings, Documentation, Theme Preferences). Infrastructure (admin) and Deployment History (operator) show a lock; the server enforces the access, the UI only signals it. Content grids use `repeat(auto-fill, minmax(min(100%, 210px), 1fr))` and `min-w-0` so nothing forces horizontal overflow from 320 px.

## Metric cards

`MetricTile` (`src/components/metric-tile.tsx`) is a shadcn `Card` containing a ReUI `IconTile`, a label, a large tabular value and optional sub-text and badge. Tones are `primary`, `success`, `warning`, `destructive`, `info` and `neutral`. When `unavailable` is set, the value is the text **N/A** in muted colour with the reason as sub-text; no placeholder number is ever rendered. Change badges (`Delta`) show the sign and percentage with an icon, and `Freshness` shows when data was last updated. Overview broadcaster cards (`broadcaster-card.tsx`) add the schedule coverage state and the channel list.

## Analytics charts

Charts are in `src/components/charts.tsx` and are built on Recharts through the shadcn `ChartContainer`, `ChartTooltip`, `ChartLegend` components. Series colours come from `--chart-1..6`, so they follow the theme.

| Component | Chart |
| --- | --- |
| `TrendChart` | Line or stacked area; `monotone` (smoothly interpolated) curves; previous-period series are dashed |
| `BarTrend` | Vertical or horizontal bars, grouped by period |
| `DonutChart` | Donut with a legend list showing value and share |
| `RadialScores` | Radial score chart for 0 to 100 values; missing scores are left out |

**Hover interaction.** Moving the pointer over a chart shows a shared tooltip (`ChartTooltipContent`) listing every series with a colour swatch, the unit and a formatted value, plus a vertical cursor and active point on line charts. Line charts draw point markers only for short series (under 20 points). Tooltips and legends read the same config, so labels never diverge. Charts are wrapped in a `Card` with title, unit, reporting period and a `Source:` line.

Missing values are not drawn as zero (`connectNulls={false}`), and a chart with no data renders an empty state instead of estimated values.

## Data tables

`ServerGrid` (`src/components/server-grid.tsx`) combines the ReUI **data-grid** (TanStack Table) with server-driven pagination, search, filters and sorting. It provides column visibility, row selection, CSV export of the visible rows, optional download-all links, and a rows-per-page control. When the API cannot sort a column, sorting applies to the visible page only and the header says so. Cell renderers for statuses and badges are in `src/components/columns.tsx`. The TV Schedule page also offers a ReUI **event-calendar** view (`schedule-calendar.tsx`).

## Loading, empty and error states

All in `src/components/states.tsx` and `load.tsx`, so every page behaves the same:

| State | Component | Behaviour |
| --- | --- | --- |
| Loading | `LoadingBlock`, shadcn `Skeleton`, `Spinner` | `aria-busy` skeleton rows that reserve space and avoid layout shift |
| Empty | `EmptyBlock` | Dashed container with icon, title and a hint explaining why nothing is shown |
| Error | `ErrorBlock` | `role="alert"`, the error message, "Nothing is shown rather than guessing", and a Retry button |
| Note | `Note` | `role="note"` callout with info, warning or error accent |
| Unavailable data | `MetricTile unavailable` | **N/A** plus reason |
| Whole-page failure | `error-boundary.tsx` | Isolates a crashed page from the shell |

`Load` wraps a request state and renders the right block. Requests are cancellable and cached (`src/lib/api.ts`), and a stale-data notice appears when the last TVmaze sync is older than twice the refresh interval.

## Data honesty in the UI

- Every metric names its source and classification (`Source:` lines, `SourceBadge`-style badges). **Scheduled broadcasts and scheduled airtime come from TVmaze and are labelled "Airtime, not viewing"**; they are never shown as audience.
- **Barb audience measurement needs authorised data.** If the provider is disabled, unlicensed or has no imported period, audience viewers, share and viewing hours render **N/A** with the provider state (for example "Licence required"). Nothing is invented.
- Ofcom pages carry an "Industry statistics, not audience data" badge. YouTube livestream viewers are shown separately and never combined with television audience. Synthetic demo data appears only in Demo Mode with a banner.
- Provider and YouTube states are always shown as an icon **and** text, never colour alone.

## Accessibility

Target: WCAG 2.2 AA.

- **Navigation and landmarks:** a "Skip to content" link focuses `main`; the primary navigation is a labelled `nav`; breadcrumbs are used for location; one page title per view.
- **Keyboard:** all interactive controls are native or Base UI primitives with visible `:focus-visible` rings (2 px, `--focus`); the command dialog, sidebar (`Ctrl/Cmd+B`) and search (`/` or `Ctrl/Cmd+K`) are keyboard operable; dialogs, sheets and popovers trap and restore focus.
- **Names and roles:** icon-only buttons have accessible names, decorative icons are `aria-hidden`, charts have `role="img"` with an `aria-label` summarising the title, period and (for donuts) values, and Recharts' `accessibilityLayer` is enabled. Loading, errors and selection counts use `role="status"` or `role="alert"`.
- **Colour and contrast:** status text uses AA-contrast `--*-text` tokens in light mode, and status is never conveyed by colour alone.
- **Motion:** `prefers-reduced-motion` shortens animations and transitions to near zero and spinners use `motion-reduce:animate-none`.
- **Touch targets:** on phones, buttons, selects, inputs, tabs and menu triggers are at least 40 px tall (WCAG 2.5.8 requires 24 px).
- **Content safety:** the React app renders text through React (no `innerHTML`), and the CSP forbids inline script.

Automated accessibility checks use axe-core in the Playwright suite (`tests/e2e/responsive.cjs`), run across routes, viewports and themes. They are not a substitute for manual screen-reader testing, which has not been done.

## Testing

| Layer | Command | Covers |
| --- | --- | --- |
| Type check | `pnpm typecheck` (in `frontend/`) | `tsc -b --noEmit` |
| Unit and component | `pnpm test` | Vitest and Testing Library: 12 files, 113 tests (API client, filters, formatting, Ofcom helpers, status badges, reUI components, sidebar behaviour, Ofcom page) |
| Lint | `pnpm lint` | ESLint with `react-hooks` and `typescript-eslint` |
| Build parity | CI | `pnpm build`, then `git diff --exit-code dashboard/web/react`: the committed build must match the sources |
| Python | `pytest tests/test_react_frontend.py` | The committed React build and its integration with the legacy dashboard and FastAPI |
| Browser | `node tests/e2e/responsive.cjs --full` | Playwright and axe over routes, viewports and themes (needs `playwright` and `axe-core`, which are not project dependencies) |

## Legacy dashboard and Streamlit

- The original plain-JavaScript dashboard (`dashboard/web/*.js`, `shell.css`, `tokens.css`) is still served at `/?legacy=1`. A few pages, such as Data Products, Infrastructure, Settings and the TVmaze detail pages, are still hosted from it inside a same-origin frame in the React shell until they are migrated. See [docs/FRONTEND.md](docs/FRONTEND.md).
- The Streamlit self-service UI (`dashboard/app.py`) is separate. It shares the colour palette through `.streamlit/config.toml` and is documented in [docs/design-system.md](docs/design-system.md) and [docs/ui-components.md](docs/ui-components.md).
