# Deployment

## Local development (port 8051)

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e '.[dev]'
cp .env.example .env            # then export values, or: set -a; . ./.env; set +a
export ADMIN_API_KEY=$(python -c "import secrets; print(secrets.token_urlsafe(32))")
make dev                        # http://localhost:8051  (dashboard)   /docs (Swagger UI)
make tv-refresh                 # one ingestion pass from the CLI
make test lint                  # quality gates
```

Without keys configured, protected endpoints return 401. For throw-away local work only, set
`ADMIN_AUTH_REQUIRED=false`; this is ignored when `VERCEL_ENV=production` or on Cloud Run (`K_SERVICE`).

The Streamlit dashboard for the synthetic event stream is unchanged (`make` targets / `compose.dashboard.yml`, port 8501).

## Vercel (public, read-only dashboard)

* Entry point: `services.ingestion.main:app` (`[tool.vercel]` in `pyproject.toml`). `vercel.json` adds an hourly cron.
* Set environment variables in the Vercel project (Production): `ADMIN_API_KEY`, `OPERATOR_API_KEY`, `CRON_SECRET`
  (Vercel sends it automatically as a Bearer token to cron paths), plus any values from `.env.example`.
* Serverless limits: functions have no persistent process and only `/tmp` is writable. Each instance keeps its own
  SQLite file and cache, and refreshes lazily from TVmaze when data is older than `TVMAZE_REFRESH_INTERVAL`
  (`TV_LAZY_REFRESH=true`). Dashboard visitors therefore always see data from TVmaze, but instances do not share it.
* **Scheduling:** Vercel Hobby crons may run only once per day; hourly needs Pro. The repository also contains
  `.github/workflows/scheduled-ingestion.yml` (hourly) which calls `POST /api/v1/ingestion/refresh`. Add the repository
  secrets `APP_URL` and `OPERATOR_API_KEY`. Nothing runs as a background thread inside Vercel.
* For durable shared history use BigQuery (below); SQLite on Vercel is a cache, not a system of record.

## Docker

```bash
docker build -t media-platform .
docker run --rm -p 127.0.0.1:8051:8080 -e ADMIN_API_KEY=... media-platform
```

The image runs as a non-root user and includes the dashboard assets.

## Google Cloud (Terraform)

`infrastructure/tv.tf` provisions: a `tv` BigQuery dataset (`tv_programmes`, `tv_episodes` and de-duplicating `*_latest`
views), Secret Manager secret *containers* (values are added out-of-band so they never enter Terraform state), a
least-privilege job service account (BigQuery `dataEditor` on the `tv` dataset + `jobUser`), a Cloud Run Job that runs
`python -m services.tv.cli refresh`, and an hourly Cloud Scheduler trigger.

```bash
cd infrastructure
terraform init && terraform plan -var project_id=MY_PROJECT -var container_image=REGION-docker.pkg.dev/...@sha256:...
printf '%s' "$(python -c 'import secrets;print(secrets.token_urlsafe(32))')" | \
  gcloud secrets versions add tv-admin-api-key --data-file=-
```

Review the plan before applying. Provisioning and deployment rights should stay with a small admin group; the job
and scheduler accounts cannot modify infrastructure.

## BigQuery

Set `BIGQUERY_TV_DATASET=project.tv` and install the cloud extra (`pip install '.[cloud]'`). Each ingestion run appends
rows (best-effort insert-id de-duplication); query `tv_programmes_latest` / `tv_episodes_latest` for exact de-duplication.
A BigQuery failure never fails the local ingestion; it is logged and recorded on the run.

## CI/CD

`ci.yml` (lint, tests, Docker builds, dashboard render smoke test, Terraform validate), `security.yml` (pip-audit, bandit,
CodeQL, weekly), `scheduled-ingestion.yml` (hourly refresh), `dependabot.yml` (pip, Actions, Terraform, Docker).
