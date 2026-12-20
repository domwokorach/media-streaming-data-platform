# Deployment

## Local development

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e '.[dev]'
cp .env.example .env            # then export values, or: set -a; . ./.env; set +a
export ADMIN_API_KEY=$(python -c "import secrets; print(secrets.token_urlsafe(32))")
make dev                        # http://localhost:8000  (TV dashboard)  /docs (Swagger UI); PORT=8061 make dev to change
make tv-refresh                 # one ingestion pass from the CLI
make test lint                  # quality gates
```

Without keys configured, protected endpoints return 401. For throw-away local work only, set
`ADMIN_AUTH_REQUIRED=false`; this is ignored when `VERCEL_ENV=production` or on Cloud Run (`K_SERVICE`).

The Streamlit dashboard for the synthetic event stream keeps its behaviour and now shares the web dashboard's design tokens (`.streamlit/config.toml`, `dashboard/style.py`). If you run it on port 8051 or 8501
(`streamlit run dashboard/app.py --server.port 8051`) it keeps that port; the TV dashboard defaults to 8000 so the two do not collide.
The container image serves the TV dashboard on its `PORT` (8080).

## Vercel (public, read-only dashboard)

* Entry point: `services.ingestion.main:app` (`[tool.vercel]` in `pyproject.toml`). `vercel.json` adds a once-daily cron safety net (a Hobby plan rejects any cron that runs more than once a day and fails the whole deployment; on Pro change it to `0 * * * *`).
* Set environment variables in the Vercel project (Production): `ADMIN_API_KEY`, `OPERATOR_API_KEY`, `CRON_SECRET`
  (Vercel sends it automatically as a Bearer token to cron paths), plus any values from `.env.example`.
* Serverless limits: functions have no persistent process and only `/tmp` is writable. Each instance keeps its own
  SQLite file and cache, and refreshes lazily from TVmaze when data is older than `TVMAZE_REFRESH_INTERVAL`
  (`TV_LAZY_REFRESH=true`). Dashboard visitors therefore always see data from TVmaze, but instances do not share it.
* **Scheduling:** Vercel Hobby crons may run only once per day; hourly needs Pro. The repository also contains
  `.github/workflows/scheduled-ingestion.yml` (hourly) which calls `POST /api/v1/ingestion/refresh`. Add the repository
  secrets `APP_URL` and `OPERATOR_API_KEY`. Nothing runs as a background thread inside Vercel.
* For durable shared history use BigQuery (below); SQLite on Vercel is a cache, not a system of record.


## AWS Lambda backend (free-tier friendly)

The FastAPI backend also runs on AWS Lambda as a container image (`Dockerfile.lambda`, AWS Lambda Web Adapter, port 8080) behind an HTTPS Function URL, defined in `infrastructure/aws/lambda-api.yml`. Vercel serves the static frontend and proxies `/api/*`, `/healthz` and `/docs` to it through `API_ORIGIN` (`scripts/vercel-build.mjs`). There is no load balancer, NAT gateway or Secrets Manager.

**Cost (approximate; confirm in your account):** Lambda's always-free tier covers 1M requests and 400,000 GB-seconds per month; the Function URL is free; CloudWatch Logs stay inside the 5 GB free tier at demo traffic (14-day retention). ECR private storage is free for 500 MB for the first 12 months, then about $0.10/GB-month (the 215 MB image is roughly $0.02/month). Expected demo cost: about $0.

**Identities first.** Deploy `infrastructure/aws/identities.yml` once from an administrator session (see the template header). Then use `aws sso login --sso-session portfolio` and the `media-platform-deploy` profile for everything below; pass `PermissionsBoundaryArn=<LambdaBoundaryArn output>` to the application stack. Update an existing stack with `UsePreviousValue` for `OperatorApiKey`, `AdminApiKey` and `CronSecret` so the secrets are never re-typed.

**Runbook** (replace region and account):

1. `aws sts get-caller-identity` must succeed. Stop otherwise.
2. Create the repository only: `aws cloudformation deploy --template-file infrastructure/aws/lambda-api.yml --stack-name media-platform-lambda`.
3. Build and push: `aws ecr get-login-password | docker login --username AWS --password-stdin <acct>.dkr.ecr.<region>.amazonaws.com`, then `docker build --platform linux/amd64 -f Dockerfile.lambda -t <repoUri>:v1 .` and `docker push <repoUri>:v1` (use `--provenance=false` if Lambda rejects the manifest).
4. Create the function: redeploy with `--capabilities CAPABILITY_IAM --parameter-overrides ImageUri=<repoUri>:v1 OperatorApiKey=... AdminApiKey=... CronSecret=...`. Read `ApiOrigin` from the stack outputs.
5. Verify: `curl -fsS $ApiOrigin/healthz`, `$ApiOrigin/api/v1/status`, and an unauthenticated `POST $ApiOrigin/api/v1/ingestion/refresh` returns 401.
6. Preview: point `buildCommand` at `node scripts/vercel-build.mjs` locally, `vercel deploy --build-env API_ORIGIN=$ApiOrigin`, then test `/`, `/healthz`, `/api/v1/status` through the preview URL.
7. Promote: set `API_ORIGIN` (Production), merge the `vercel.json` change, and check production. Roll back with `vercel rollback`.
8. Tear down any time with `aws cloudformation delete-stack --stack-name media-platform-lambda` (the ECR repository is emptied on delete).

**Vercel routing (current production).** Production Vercel runs the FastAPI backend itself (BigQuery, YouTube, Brandfetch, ONS settings), so it is **not** fully proxied to Lambda. `vercel.json` rewrites `/api/v1/ofcom/*` and `/api/v1/ingestion/s3/*` to the Lambda Function URL, because those routes need the IAM role that reads S3, and also the read-only Barb audience routes `/api/audience`, `/api/audience/history` and `/api/viewing-hours`: Vercel's disk is ephemeral and has no AWS credentials, so imported Barb periods (persisted under `barb/processed/` and restored on a cold start) are only served from Lambda. A test pins the rewrite list. Set `OFCOM_ENABLED=false` on Vercel so its own daily cron does not try to reach S3 without credentials. If the Lambda stack is recreated the Function URL changes: update `vercel.json`.

**Importing Barb.** The export states no reporting dates, so the person importing supplies the Monday the period starts. Use **Actions → Barb import (manual)** (needs the `APP_URL` and `OPERATOR_API_KEY` repository secrets; the key must equal the Lambda's `OperatorApiKey` stack parameter, which is empty, and therefore fail-closed, unless set at deploy time), or `POST /api/v1/ingestion/s3/barb/import?period_start=YYYY-MM-DD` with an operator key.

Limits: Lambda's filesystem is read-only except `/tmp`, so SQLite is a per-instance cache (`TV_LAZY_REFRESH=true`); cold starts add about 1 to 3 seconds. Secrets are stack parameters stored as Lambda environment variables (encrypted at rest, hidden by `NoEcho`); move them to SSM or Secrets Manager before treating this as production.

### Shared schedule archive (S3)

Serverless instances start with an empty SQLite file, so fetched TVmaze days are shared through S3 (one object per kind, country and date under `tv/schedule/`). A cold instance restores them before it spends any TVmaze requests; days nobody has fetched stay `missing` and are never shown as zero.

- **Vercel has no AWS credentials.** It reaches the archive through the Lambda routes `GET`/`POST /api/v1/ingestion/s3/schedule`. Set `SCHEDULE_ARCHIVE_URL` (the Lambda Function URL) and a sensitive `SCHEDULE_ARCHIVE_KEY` in Vercel, and pass the same value as the `ScheduleArchiveKey` stack parameter. The key opens only these routes; it is not an operator key.
- **Lambda** has `SCHEDULE_ARCHIVE_S3_BUCKET` and may `s3:PutObject` on `tv/schedule/*`. The permissions boundary (`media-platform-lambda-boundary`, `identities.yml`) must allow the same prefix, so changing it needs an administrator session; the deployer role cannot.
- **Writes** are on by default only on deployed hosts. Local development reads the archive (set `SCHEDULE_ARCHIVE_S3_BUCKET` with the read-only `media-platform` profile) and never writes unless `SCHEDULE_ARCHIVE_WRITES=true`.
- **Do not set `SQLITE_PATH` on Vercel or Lambda** to a path outside `/tmp`: the filesystem is read-only and the setting is ignored with a warning.
- **Local frontend against production data:** `PROD_API_ORIGIN=https://<production host> pnpm dev` in `frontend/` proxies `/api` read-only (GET only; cookies and credentials are stripped).
- **Checking convergence:** `/api/v1/analytics/{weekly,monthly,yearly}` return `coverage` (`complete_days`, `missing_days`, `pending_days`); a period converges once `complete` is true. Period-over-period change appears only when both sides are complete.

## Docker

```bash
docker build -t media-platform .
docker run --rm -p 127.0.0.1:8000:8080 -e ADMIN_API_KEY=... media-platform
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

Set `BIGQUERY_TV_DATASET=project.tv` (`google-cloud-bigquery` is a core dependency, so Vercel installs it). Each ingestion run appends
rows (best-effort insert-id de-duplication); query `tv_programmes_latest` / `tv_episodes_latest` for exact de-duplication.
A BigQuery failure never fails the local ingestion; it is logged and recorded on the run.

### Netflix rankings as shared storage

Serverless instances have separate, temporary stores, so rankings loaded on one instance were invisible to the next. With BigQuery configured:

1. `POST /api/v1/ingestion/rankings/refresh` (operator) downloads the Netflix file, stores it locally **and appends it to `fact_streaming_rankings`**
   with a batch load job (free, atomic, and available even without billing). A repeated load adds duplicate rows that the read query removes
   exactly (latest ingestion wins). A warehouse failure does not fail the refresh; the response reports `warehouse.status`.
2. Every instance that has no rankings reads the newest week from BigQuery (a small de-duplicating query, retried at most once a minute; a
   populated instance re-checks every 30 minutes). Nothing is downloaded on page load.
3. If BigQuery is unreachable the provider shows *Connection failed* (or *Stale data* while the last good copy is still served), with the error
   type only. Without `BIGQUERY_TV_DATASET` the provider says the rankings exist on that instance only.

Credentials: on Google Cloud (Cloud Run, Cloud Run Jobs) the attached service account is used via Application Default Credentials. On Vercel there
is no ADC, so supply a **least-privilege** service-account key as the sensitive variable `BIGQUERY_CREDENTIALS_JSON` (BigQuery Data Editor on the `tv`
dataset and Job User on the project, nothing else) and rotate it; or use workload identity federation if you prefer no long-lived key.
`terraform apply` must have created the `tv` dataset and `fact_streaming_rankings` table (`infrastructure/tv.tf`, `warehouse.tf`) first. Targeted apply used for this
project: `terraform apply -target=google_bigquery_dataset.tv -target=google_bigquery_table.wh_fact -target=google_bigquery_table.wh_dim
-target=google_bigquery_table.tv_programmes -target=google_bigquery_table.tv_episodes -target=google_service_account.tv_vercel
-target=google_bigquery_dataset_iam_member.tv_vercel_data -target=google_project_iam_member.tv_vercel_jobs`. Create the Vercel key with
`gcloud iam service-accounts keys create` (never through Terraform, which would store it in state), verify it, store it, then revoke older keys.

**Billing and the BigQuery sandbox.** Without billing a project is in sandbox mode: tables and partitions expire after 60 days and streaming inserts and
DML are unavailable. Rankings use load jobs, so they work in the sandbox; the schedule sink streams, and backs off for the process after the first
"streaming not allowed" error. Enable billing to keep data beyond 60 days and to stream the schedule tables. Terraform will then also show the dataset's
default expiry settings as drift; they were applied by the sandbox, not by this configuration.

## CI/CD

`ci.yml` (lint, tests, Docker builds, dashboard render smoke test, Terraform validate), `security.yml` (pip-audit, bandit,
CodeQL, weekly), `scheduled-ingestion.yml` (hourly refresh), `dependabot.yml` (pip, Actions, Terraform, Docker).

## Data providers, YouTube polling and quota

Provider states (Connected, Connecting, Synchronising, API key required, Authentication failed, Rate limit exceeded, No active livestream, Licence
required, Stale data, Provider disabled, Connection failed) are served by `GET /api/v1/providers` and shown in the header, on Overview and on System Health.

| Where it runs | How YouTube is polled | Notes |
|---|---|---|
| Local (`make dev`, uvicorn) | Background thread every `YOUTUBE_REFRESH_INTERVAL` s (60) | Started by the app lifespan; stops with it |
| Cloud Run | Same thread, **if** the service has at least one instance and CPU always allocated (`cpu_idle = false`) | Otherwise the thread is throttled between requests; use a minimum-instance service for steady polling |
| Vercel | On read: `GET /analytics/youtube/live` polls at most once per interval per instance | No background process on serverless. State is per instance and ephemeral, so history and the quota counter are not shared; search discovery is off by default. Use BigQuery or a Cloud Run service for durable history |

Quota (default 10,000 units/day): steady state is about 1 unit/min for viewer polling plus about 1,440 units/day for discovery. The 100-unit `search.list`
discovery runs every 3 h and finds long-running streams such as 24/7 news channels. The server pauses at 90 % and shows "Rate limit exceeded" with the reset time.
The key lives only in the server environment: in GCP add the value to the `tv-youtube-api-key` secret (`gcloud secrets versions add tv-youtube-api-key --data-file=-`);
on Vercel set `YOUTUBE_API_KEY` as a sensitive environment variable. The Terraform creates the empty secret container only.

## Analytics data sources and scheduling

| Job | Command / endpoint | Suggested cadence |
|---|---|---|
| TV schedule (TVmaze) | `POST /api/v1/ingestion/refresh` or `python -m services.tv.cli refresh` | hourly |
| ONS population | `POST /api/v1/ingestion/population/refresh` or `... cli population` | weekly (data changes annually) |
| Netflix UK Top 10 | `POST /api/v1/ingestion/rankings/refresh` or `... cli rankings` | weekly (downloads a ~33 MB file: use the CLI/Cloud Run Job rather than a serverless request when possible) |
| YouTube | `POST /api/v1/ingestion/youtube/refresh` | per quota |
| History backfill | `POST /api/v1/ingestion/backfill?start_date=&end_date=` | on demand |
| Real audience data | `POST /api/v1/ingestion/audience/import` (admin, CSV) | when BARB data is released |

`.github/workflows/scheduled-ingestion.yml` runs the hourly schedule refresh and a weekly rankings + population refresh.

## Warehouse (BigQuery)

`infrastructure/warehouse.tf` defines `dim_date` (generated view), `dim_channel`, `dim_programme`, `dim_platform`, `dim_region`,
`dim_demographic` and the day-partitioned, clustered facts `fact_tv_schedule`, `fact_audience_viewing`, `fact_population`,
`fact_streaming_rankings`, `fact_api_ingestion`. The sink validates every row against the column contract before loading (schema
drift fails loudly), loads only rows from the current run (incremental) with row-id de-duplication, and `fact_tv_schedule_latest`
de-duplicates exactly. `audience_daily_additive` exposes only additive measures, so unique viewers cannot be double counted by
mistake. Currently the schedule facts and `dim_channel` are loaded automatically; loaders for the other facts are defined as
contracts but not yet wired (see Known limitations in the PR description).
