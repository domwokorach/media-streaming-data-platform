# Changelog

Notable changes to this project. Dates are in UTC.

## Unreleased

### Added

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
