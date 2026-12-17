# Local Streamlit dashboard

Run these commands from the repository root with the existing Python 3.11–3.13 virtual environment active (3.12 recommended).

1. Install: `python -m pip install -r dashboard/requirements.txt`.
2. Terminal 1: `make run` (or the existing Uvicorn command on port 8000).
3. Terminal 2: `make generate` then `make process` to populate `var/events.db`. When the API and dashboard run in Docker, use `make process-docker` instead; it drains the inbox in the container's volume, which `make process` does not touch.
4. Terminal 2: `python -m streamlit run dashboard/app.py --server.address 127.0.0.1 --server.port 8501`.
5. Open http://127.0.0.1:8501. Enable auto-refresh if desired. To add more events, run the generator and processor again in a third terminal.

The API and dashboard are separate processes. `make demo` deletes its temporary database; it does not populate the dashboard. The local worker runs once per invocation, not continuously. The dashboard reads processed rows through SQLite in read-only mode. It never inserts or deletes events. Use `SQLITE_PATH` consistently in all processes if overriding the database. Set `DASHBOARD_API_URL` if using a different local API URL.

Styling: the theme (`.streamlit/config.toml`, read from the directory you launch Streamlit in, so run from the repository root) and `dashboard/style.py` mirror the web dashboard's design tokens (see `UI-DESIGN-SYSTEM.md`). Restart Streamlit to pick up theme changes.

Viewer counts represent distinct IDs with playback-start events, not concurrent viewers. Error event share is the proportion of processed events labelled playback_error, not a playback failure rate. The generator produces independent synthetic events, not realistic sessions. API liveness is only a point-in-time health check. The local dashboard does not read BigQuery or replace production monitoring. It has no authentication and is intended for loopback use only. Do not expose it publicly.

Branding: the logo is stored at `assets/images/media_streaming_data_platform_icon.png`. It is used for the sidebar logo, the Overview header and the favicon. Reusable UI lives in `components/`. See [docs/design-system.md](../docs/design-system.md) and [docs/ui-components.md](../docs/ui-components.md). If the logo file is missing, the dashboard falls back to the `:material/database:` Material Symbol.

Tests: `python -m pytest tests/test_dashboard.py tests/test_branding.py`. The Streamlit rendering tests in `test_branding.py` are skipped unless `dashboard/requirements.txt` is installed.
