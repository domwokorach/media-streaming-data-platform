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

## Hybrid: Vercel + ECS Fargate

Status: **optional and not used; it costs money (ALB and Fargate have no free tier).** The free default is Vercel Hobby serving the frontend and FastAPI together, with `vercel.json` unchanged. To adopt this option, point `buildCommand` in `vercel.json` at `node scripts/vercel-build.mjs` and set `API_ORIGIN`. The existing deployment (FastAPI on Vercel, standalone ECS service `media-platform-api`) is untouched until every check below passes.

### Estimated additional AWS cost (approximate, us-east-1 on-demand list prices; confirm in the AWS Pricing Calculator for your region)

| Item | Monthly |
| --- | --- |
| Application Load Balancer (about 730 h x $0.0225) | about $16.40 |
| Load balancer capacity units (about 1 LCU at low traffic, $0.008/h) | about $6 |
| Public IPv4 addresses on the ALB (2 AZs x $0.005/h) | about $7.30 |
| ACM public certificate | $0 |
| Route 53 hosted zone (only if a new zone is needed) + queries | about $0.50 |
| Data transfer out (first 100 GB/month free across services, then about $0.09/GB) | $0 to a few dollars |
| **Steady state total** | **about $30 to $35** |
| Second Fargate service during cut-over (e.g. 0.25 vCPU / 0.5 GB), until the old service is removed | about $9 to $12 while both run |
| EventBridge Scheduler (if adopted) | about $0 (free tier) |

The tasks already run; the new service replaces the old one, so Fargate cost is unchanged after cut-over. Approval is required before provisioning.

### Runbook

1. **Credentials.** `aws sts get-caller-identity` must succeed for the intended account and region. Do not continue otherwise.
2. **Inspect.** `aws ecs describe-task-definition --task-definition media-platform-task` (container name, port 8080, `secrets` for the keys, log group); `aws ec2 describe-subnets` (two public AZs); confirm the domain and hosted zone.
3. **Review.** `aws cloudformation deploy --no-execute-changeset ...` or `create-change-set`, then review.
4. **Provision** (after approval): `aws cloudformation deploy --template-file infrastructure/aws/ecs-alb-https.yml --stack-name media-platform-https --parameter-overrides VpcId=... AlbSubnetIds=... TaskSubnetIds=... DomainName=api.example.com HostedZoneId=...`. Use a new stack name; leave the old one running.
5. **Verify AWS side:** certificate `ISSUED`; target group healthy (`aws elbv2 describe-target-health`); `curl -fsS https://api.example.com/healthz` returns `{"status":"ok"}`; `curl -I http://api.example.com` redirects to HTTPS; port 8080 on the task's public IP times out (security group closed).
6. **Preview.** `vercel deploy --build-env API_ORIGIN=https://api.example.com`; verify `/`, `/healthz`, `/api/v1/status`, `/api/v1/tv/...` through the preview URL; confirm an unauthenticated `POST /api/v1/ingestion/refresh` returns 401 and a keyed one succeeds.
7. **Promote.** Add `API_ORIGIN` (and `LOGO_CDN_HOST=cdn.brandfetch.io` if the backend has logos enabled, so the static pages' CSP allows them) to the Production environment and promote the verified preview (`vercel promote`); roll back with `vercel rollback`. Then repeat the checks on the production domain.
8. **Retire** the old ECS stack and remove the Vercel-hosted Python env vars once production is verified.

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
