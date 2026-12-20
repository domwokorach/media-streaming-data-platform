<p align="center">
  <img
    src="./dashboard/assets/images/media_streaming_data_platform_icon.png"
    alt="Media Streaming Data Platform logo"
    width="120"
  />
</p>

<h1 align="center">Media Streaming Data Platform</h1>

<p align="center">
  A UK television and streaming analytics dashboard, a FastAPI data platform and a self-service internal developer platform.<br/>
  Scheduled broadcasts, Ofcom industry statistics and imported Barb audience data, kept strictly separate and honestly labelled.
</p>

[![CI](https://github.com/domwokorach/media-streaming-data-platform/actions/workflows/ci.yml/badge.svg?branch=master)](https://github.com/domwokorach/media-streaming-data-platform/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/python-3.11%20%7C%203.12%20%7C%203.13-3776AB?logo=python&logoColor=white)](pyproject.toml)
[![React](https://img.shields.io/badge/React-19-61DAFB?logo=react&logoColor=black)](frontend/package.json)
[![Licence: MIT](https://img.shields.io/github/license/domwokorach/media-streaming-data-platform)](LICENSE)

**Live dashboard:** <https://media-streaming-data-platform.vercel.app/>

### Dashboard previews

![Overview dashboard: broadcaster cards, scheduled airtime and programme distribution, with audience figures shown as N/A](docs/images/overview.webp)

![Weekly Analytics dashboard: scheduled broadcasts over time compared with the previous period](docs/images/weekly-analytics.webp)

![Television Channels dashboard: channels discovered in the TVmaze schedule, grouped by broadcaster, with audience figures shown as N/A](docs/images/television-channels.webp)

![Yearly Analytics dashboard: monthly scheduled broadcasts with year-over-year comparison and an incomplete-history notice](docs/images/yearly-analytics.webp)

![Ofcom Analytics dashboard: industry revenue, spend and output headline figures from Ofcom datasets](docs/images/ofcom-analytics.webp)

> **Independent portfolio project.** Built by an individual engineer to demonstrate platform and software engineering practice. It is not affiliated with, endorsed by or representative of any broadcaster or data provider, and contains no proprietary infrastructure or data. Ingested viewing events are synthetic.

## Contents

- [Project overview](#project-overview)
- [Live demonstration](#live-demonstration)
- [Key features](#key-features)
- [Data accuracy: scheduled airtime is not audience](#data-accuracy-scheduled-airtime-is-not-audience)
- [Platform architecture](#platform-architecture)
- [Technology stack](#technology-stack)
- [Data sources and API integrations](#data-sources-and-api-integrations)
- [Data ingestion and processing](#data-ingestion-and-processing)
- [Platform engineering capabilities](#platform-engineering-capabilities)
- [AWS cloud infrastructure](#aws-cloud-infrastructure)
- [Vercel deployment](#vercel-deployment)
- [Local development and installation](#local-development-and-installation)
- [Environment variable configuration](#environment-variable-configuration)
- [API documentation](#api-documentation)
- [Testing and code coverage](#testing-and-code-coverage)
- [Security and data governance](#security-and-data-governance)
- [Project structure](#project-structure)
- [Known limitations](#known-limitations)
- [Further documentation](#further-documentation)
- [Licence](#licence)

## Project overview

The repository contains three things that share one codebase:

1. **A UK TV and streaming analytics dashboard.** A React single-page app, served by FastAPI, that shows the UK television schedule (from TVmaze), industry statistics (from Ofcom), imported audience measurement (from Barb), UK population (ONS), Netflix Top 10 rankings and YouTube news livestream status. It has weekly, monthly and yearly views, a reporting-period picker with previous-period comparison, and light and dark themes.
2. **A validated event-ingestion platform.** A FastAPI service accepts synthetic viewing events through a strict Pydantic contract, stores them in SQLite (local) or Pub/Sub (Google Cloud), and processes them with a local worker or an Apache Beam job into analytical data products (dbt).
3. **A self-service internal developer platform.** A Streamlit UI and the `platform` CLI let engineers discover, request, review and dry-run data products from validated manifests, with approvals and an append-only audit log.

The guiding principle is **data honesty**: every figure names its source and classification, unavailable measurements are shown as **N/A** (never estimated), and scheduled broadcasts are never presented as viewing figures.

## Live demonstration

| What | Where |
| --- | --- |
| Dashboard (React) | <https://media-streaming-data-platform.vercel.app/> |
| Interactive API documentation (Swagger UI) | <https://media-streaming-data-platform.vercel.app/docs> |

The live deployment is a public, read-only dashboard. Provider badges in the header report the real state of each source (for example *Licence required* for Barb, or *Rate limit exceeded* when an upstream quota is exhausted); the screenshots above show those states as they appeared. Operator and admin endpoints require API keys and are not available to visitors.

## Key features

- **Analytics dashboard (React 19, Vite, TypeScript):** about 25 React pages under three navigation groups (Analytics, Platform Engineering, Administration), collapsible sidebar, breadcrumbs, command search, reporting-period picker with previous-period comparison, Shadcn UI, Tailwind CSS 4 and ReUI components, Recharts charts with tooltips, server-driven data grids, and light and dark themes. See [UI-DESIGN-SYSTEM.md](UI-DESIGN-SYSTEM.md).
- **TVmaze coverage:** search, lookups, schedules, shows, seasons, episodes, people, credits and incremental updates through validated, cached, read-only routes under `/api/v1/tvmaze`, plus schedule coverage tracking. See [docs/TVMAZE.md](docs/TVMAZE.md).
- **Ofcom Analytics:** five Ofcom industry datasets read from Amazon S3, schema-validated, aggregated once and served from a cache, with attribution, reporting period and freshness on every figure.
- **Barb weekly viewing summary import:** an authorised CSV import (Barb has no public API and its site is never scraped) with unit and universe verification, duplicate prevention, like-for-like change calculation and durable storage.
- **YouTube Live status:** concurrent viewers of the five UK news channels' livestreams, with eleven explicit status states. These are platform-reported numbers and are never combined with television audience.
- **Provider status model:** `GET /api/v1/providers` reports every source with one of eleven states, a plain-language message, last sync and licence.
- **Event ingestion:** `POST /v1/events` with a strict `schema_version` 1 contract, idempotent processing and a rejected-events table.
- **Self-service platform:** `platform/v1` `DataProduct` manifests, policy validation, approvals (two for production), dry runs and audit, shared by a Streamlit UI and the `platform` CLI.
- **Infrastructure as code:** Terraform for Google Cloud, and CloudFormation templates for the AWS Lambda backend and least-privilege AWS identities.

## Data accuracy: scheduled airtime is not audience

The dashboard separates four kinds of data and never merges them.

| Kind | Source | What it measures | Shown as |
| --- | --- | --- | --- |
| **Scheduled broadcasts and scheduled airtime** | TVmaze schedule | What a channel *planned to air*, and for how long | "Scheduled broadcasts", "Scheduled hours", labelled *Airtime, not viewing* |
| **Measured television audience** | Barb | People actually viewing: reach, share, viewing minutes | Audience viewers, share and viewing hours; **N/A** when no authorised data has been imported |
| **Industry statistics** | Ofcom | Revenue, spend, output hours, telecoms | Labelled *Industry statistics, not audience data* (`is_audience_measurement: false`) |
| **Platform-reported livestream viewers** | YouTube Data API | Concurrent viewers of a YouTube livestream | Own page and tables, never added to television audience |

Rules enforced in code and tests:

- **Scheduled broadcasts are never presented as viewing figures.** A broadcast count or scheduled hour is airtime only. In the screenshots, *Audience viewers*, *Audience share* and *Viewing hours* show **N/A** next to a non-zero *Scheduled hours* value.
- **Barb requires authorised data access.** Barb audience measurement is licensed. This project has no Barb API licence; it can only import a CSV that an authorised person has downloaded. If the provider is disabled, unauthorised or has no imported period, the API returns `available: false` and the UI shows **N/A** with the reason (for example *Licence required*), never a made-up number.
- **No estimation.** Blank, `-`, `*` and `n/a` cells in imported files stay missing and are never stored as zero. TVmaze ratings are community ratings, not viewers.
- **Reach is never summed across channels**, and a change figure is only computed between like-for-like periods (same type, length, measurement basis and universe).
- **Synthetic demonstration data** exists only behind `DEMO_MODE_ENABLED=true` and a request flag, is bannered on every view, and is off by default.

## Platform architecture

```mermaid
flowchart LR
  subgraph Sources
    TVM[TVmaze API]
    YT[YouTube Data API v3]
    ONS[ONS population]
    NFX[Netflix Top 10]
    S3[(Amazon S3<br/>Ofcom CSV / XLSX<br/>Barb CSV export)]
  end
  subgraph Vercel
    UI[React dashboard<br/>static build]
    PY[FastAPI<br/>Python function]
  end
  subgraph AWS["AWS eu-west-2"]
    LMB[Lambda container<br/>FastAPI + Function URL]
  end
  BQ[(BigQuery<br/>optional shared store)]
  DB[(SQLite cache<br/>per instance)]

  UI -->|/api/*| PY
  PY -->|/api/v1/ofcom/*<br/>/api/v1/ingestion/s3/*| LMB
  LMB -->|IAM role, read-only on raw files| S3
  PY --> TVM & YT & ONS & NFX
  PY --- DB
  PY -.optional.-> BQ
  CRON[Vercel Cron · GitHub Actions] -->|authenticated refresh| PY
```

*Diagram description:* the browser loads a static React build from Vercel and calls the FastAPI backend under `/api`. That backend reads TVmaze, YouTube, ONS and Netflix data and caches it in SQLite. The Ofcom and Barb-from-S3 routes are rewritten by Vercel to an AWS Lambda function whose IAM role can read the S3 bucket; the same FastAPI app runs in both places. BigQuery is an optional shared store.

The event-ingestion and self-service parts of the platform have their own architecture (SQLite or Pub/Sub, Beam, BigQuery, dbt, Terraform). They are described in [ARCHITECTURE.md](ARCHITECTURE.md) and [docs/architecture.md](docs/architecture.md).

## Technology stack

| Layer | Technology |
| --- | --- |
| Frontend | React 19, TypeScript, Vite, Tailwind CSS 4, Shadcn UI (`base-nova` style on Base UI), ReUI, TanStack Table, Recharts, `lucide-react`, Google Material Symbols |
| Frontend tests | Vitest, Testing Library, jsdom, ESLint, `tsc` |
| Backend | Python 3.11–3.13, FastAPI, Pydantic v2, Uvicorn, Boto3, openpyxl, PyYAML |
| Storage | SQLite (WAL, per instance), optional BigQuery, Amazon S3 (source files and processed caches) |
| Event path | SQLite inbox or Google Cloud Pub/Sub, Apache Beam / Dataflow, dbt (BigQuery) |
| Platform UI | Streamlit and pandas (self-service platform and event dashboard) |
| Infrastructure | Terraform (Google Cloud), AWS CloudFormation (Lambda, IAM Identity Center permission sets), Docker, Docker Compose |
| Hosting | Vercel (frontend and Python function), AWS Lambda behind a Function URL |
| CI and quality | GitHub Actions, Pytest and pytest-cov, Ruff, Bandit, pip-audit, CodeQL, gitleaks, Trivy, Dependabot |

## Data sources and API integrations

| Source | Used for | Access | Notes |
| --- | --- | --- | --- |
| [TVmaze](https://www.tvmaze.com/api) | Schedules, channels, programmes, people | Public API, no key | CC BY-SA 4.0, attribution shown. Ratings only, no audience figures |
| [Barb](https://www.barb.co.uk/viewing-data/weekly-viewing-summary-new/) weekly viewing summary | Audience, share, viewing hours | **Authorised CSV import only** | No public API; site never scraped. `BARB_ENABLED` only marks a licensed API as configured, which is not implemented |
| [Ofcom](https://www.ofcom.org.uk/) industry datasets | TV, radio, public service broadcaster and telecoms statistics | Files in a private S3 bucket | Five datasets; industry statistics, not audience |
| ONS mid-year estimates | UK population by nation and age band | Public API (OGL v3.0) | Used only for population context |
| Netflix UK Top 10 | Streaming popularity rankings | Published TSV | Rankings, not viewers |
| YouTube Data API v3 | Livestream concurrent viewers for BBC News, ITV News, Channel 4 News, 5 News, Sky News | Server-side API key | Needs `YOUTUBE_ENABLED=true` and a key; quota-guarded |
| BBC, Sky, Channel 4 RSS | News headlines | Public feeds | Text only, links to the original article |
| Brandfetch (optional) | Broadcaster logos | Public client ID, off by default | Third-party trademarks; check brand guidelines before enabling |
| Google BigQuery (optional) | Shared storage across serverless instances | Service account or ADC | Off unless `BIGQUERY_TV_DATASET` is set |

Details for the Barb import rules, YouTube states and Ofcom schemas are in [docs/REPORTED_UK_VIEWING.md](docs/REPORTED_UK_VIEWING.md), [docs/deployment.md](docs/deployment.md) and the [API reference](docs/uk-tv-api.md).

## Data ingestion and processing

**TVmaze schedule.** An ingestion pipeline fetches schedules with retry, backoff and a shared request budget (default 15 calls per 10 seconds against TVmaze's allowance), validates and normalises records, deduplicates them and stores UTC timestamps. It refreshes lazily on read when data is older than `TVMAZE_REFRESH_INTERVAL`, on a daily Vercel Cron, and through an hourly GitHub Actions workflow (`scheduled-ingestion.yml`). History can be backfilled (up to 31 days per call). Fetched schedule days can also be archived to S3 (`SCHEDULE_ARCHIVE_S3_BUCKET`, `services/tv/archive.py`) so a cold serverless instance restores history instead of re-requesting it from TVmaze.

**Ofcom datasets.** Each file is checked on ingestion (required columns, unexpected columns, types, row counts, duplicate keys, non-numeric values, per-column profile). CSVs are streamed and aggregated while reading, so the 73 MB file is never held in memory. Workbooks are read in read-only mode with a 25 MB limit. Processed analytics are cached (memory, local disk, optional copy in the bucket) and revalidated with one S3 `HEAD` request at most every `OFCOM_CHECK_INTERVAL` seconds. If S3 is unreachable, the last good data is served and flagged `stale`.

**Barb import.** The importer verifies units, universe and share definitions against the file's own numbers. The CSV states no reporting dates, so the period start (a Monday) must be supplied; dates are never inferred. A ledger keyed by SHA-256 and S3 ETag prevents duplicate imports, a different file for an already-imported period needs an explicit `replace`, and each period is stored durably so a Lambda cold start can restore it.

**Refreshing Barb data from S3 (operator procedure).** Authentication is the Lambda execution role in production and a read-only AWS SSO profile locally; the bucket stays private and no key is stored or sent to the browser.

1. Upload the Barb export to `barb/raw/Weekly-Viewing-Summary-Report.csv` (`OFCOM_BARB_KEY`).
2. Tell the platform which period it covers. The export states **no dates** and they are never inferred, so supply the Monday the period starts either as a sidecar object `barb/raw/Weekly-Viewing-Summary-Report.period.json` containing `{"period_start": "YYYY-MM-DD"}`, or per call: `python -m services.ofcom barb-import --period-start YYYY-MM-DD`, or `POST /api/v1/ingestion/s3/barb/import?period_start=YYYY-MM-DD` with an operator key.
   From GitHub: **Actions → Barb import (manual) → Run workflow**, entering the period start. It validates the Monday, calls the operator endpoint with the `APP_URL` and `OPERATOR_API_KEY` repository secrets (the key the Lambda was deployed with) and then confirms `/api/audience` serves records; it fails if it does not.
3. Check `GET /api/v1/ingestion/s3/status`: `state` is `imported` once records are stored; `needs_period` means step 2 is outstanding (the dashboard shows the same reason). Scheduled runs (`/api/v1/ingestion/cron`, hourly workflow) pick up a new file once its sidecar exists; an unchanged object (same ETag or content hash) is never imported twice.

Troubleshooting: `needs_period` (supply the date), `rejected` (units or definitions failed verification: see the message; nothing is stored), `conflict` (a different file already exists for that period: re-run with `replace=true` to record a revision), `source_unavailable` (S3 not readable: check the role, region and key). On Vercel the audience routes (`/api/audience`, `/api/audience/history`, `/api/viewing-hours`) are proxied to the Lambda backend, which restores imported periods from `barb/processed/`; Vercel's own disk is never used for Barb data.

**Event pipeline.** `POST /v1/events` validates the `ViewingEvent` contract (unknown fields rejected, timezone-aware UTC timestamps) and returns `202` only after the event is durably stored or published. The local worker drains the SQLite inbox atomically; primary keys make replays harmless, and invalid payloads go to `rejected_events` without the payload being logged. The cloud path (Pub/Sub, Beam on Dataflow, BigQuery, dbt) is configured in Terraform but has not been deployed.

## Platform engineering capabilities

The **Platform Engineering** section of the dashboard and the self-service platform provide:

- **Data Catalogue, Data Products, Data Pipelines, API Monitoring, Data Quality, System Health** pages, each reporting real state or an explicit "not available".
- **Self-service provisioning:** `platform/v1` manifests validated against a schema and organisational policy (`catalogue/policy.yaml`), requests, two approvers for production, dry runs that never execute Terraform in the browser, decommissioning with typed confirmation, and an append-only audit log. The `platform` CLI shares the same service layer (`catalog/`).
- **Guarded cloud provisioning:** a `provision-data-product` GitHub Actions workflow using Workload Identity Federation, protected environments and plan-then-apply. It is configured but has not been run against a real project.
- **Observability:** provider status, per-endpoint API monitoring, structured JSON logs with secret redaction, a Cloud Monitoring alert policy and dashboard definition (Terraform, not deployed).
- **CI/CD:** lint, tests with coverage, frontend typecheck/test/build with a check that the committed build matches the sources, browser layout checks, dependency, secret and container scans, and image publishing to GHCR.

Start with [docs/self-service.md](docs/self-service.md) and [docs/onboarding.md](docs/onboarding.md).

```bash
platform init > my-product.yaml           # compact platform/v1 example
platform validate my-product.yaml         # schema, policy and duplicate checks
platform plan my-product.yaml             # resources the module would create
```

## AWS cloud infrastructure

The same FastAPI app runs on **AWS Lambda** as a container image (AWS Lambda Web Adapter, port 8080) behind an HTTPS Function URL in `eu-west-2`. It exists so the Ofcom and Barb-from-S3 routes can use an IAM role to read S3 without any stored access key.

| Template | Purpose |
| --- | --- |
| [infrastructure/aws/lambda-api.yml](infrastructure/aws/lambda-api.yml) | ECR repository, Lambda function, Function URL, log group and execution role |
| [infrastructure/aws/identities.yml](infrastructure/aws/identities.yml) | IAM Identity Center permission sets: a read-only S3 profile for local development and a deployer profile |
| [infrastructure/aws/ecs-public-api.yml](infrastructure/aws/ecs-public-api.yml) | Alternative ECS deployment template |

Key properties (see [SECURITY.md](SECURITY.md) for the full list):

- No root user and no long-lived access keys: people sign in with IAM Identity Center and receive temporary credentials.
- The Lambda execution role has CloudWatch logging, read on the data bucket, and write only on the processed-cache and schedule-archive prefixes. Raw source files cannot be overwritten by the function.
- The deployer can manage only the application stack, and roles it creates must carry a permissions boundary.
- The data bucket has all four Block Public Access settings on and default encryption.
- 14-day log retention; an optional reserved-concurrency cap limits cost.

The runbook, cost notes and limits are in [docs/deployment.md](docs/deployment.md#aws-lambda-backend-free-tier-friendly). The Google Cloud path (Terraform for Pub/Sub, Dataflow, BigQuery, Cloud Run, IAM and monitoring) is in [infrastructure/](infrastructure/) and is **configured, not deployed**.

## Vercel deployment

Vercel hosts the committed React build and the FastAPI app (`services.ingestion.main:app`, set under `[tool.vercel]` in `pyproject.toml`).

- The frontend is built with Vite into `dashboard/web/react`, which is **committed**; CI fails if the committed build differs from the sources, so Vercel needs no Node build step.
- [vercel.json](vercel.json) defines a once-daily cron (`/api/v1/ingestion/cron`) and rewrites `/api/v1/ofcom/*` and `/api/v1/ingestion/s3/*` to the AWS Lambda Function URL. Everything else runs in Vercel's own Python function.
- Secrets (`ADMIN_API_KEY`, `OPERATOR_API_KEY`, `CRON_SECRET`, `YOUTUBE_API_KEY`, and optionally BigQuery credentials) are set as Vercel environment variables, never in the repository.
- Serverless instances keep SQLite in `/tmp` as a cache, not a system of record. Use BigQuery for shared history.
- A Hobby plan allows cron jobs at most once a day; the hourly GitHub Actions workflow covers the gap.

See [docs/deployment.md](docs/deployment.md#vercel-public-read-only-dashboard).

## Local development and installation

**Prerequisites:** Python 3.11–3.13, Git, and for the frontend Node.js 22 with pnpm 9. Docker, Terraform and cloud CLIs are only needed for the optional container and cloud workflows.

```bash
git clone https://github.com/domwokorach/media-streaming-data-platform.git
cd media-streaming-data-platform

python3 -m venv .venv && source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e '.[dev,dashboard]'        # or: make install

cp .env.example .env                                # defaults work without credentials
export ADMIN_API_KEY=$(python -c "import secrets; print(secrets.token_urlsafe(32))")
make dev                                            # dashboard and API on http://localhost:8000
make tv-refresh                                     # ingest the TVmaze schedule
```

Other useful targets (`make help` lists all):

```bash
make run          # ingestion API only, port 8000
make demo         # API, generator, worker and analytics end to end with a temporary store
make dashboard    # Streamlit platform UI on http://127.0.0.1:8501
make test         # pytest
make lint         # Ruff
```

**Frontend** (only needed to change the UI; the committed build is already served):

```bash
cd frontend
pnpm install --frozen-lockfile
pnpm dev          # Vite dev server
pnpm typecheck && pnpm test && pnpm build   # build writes to dashboard/web/react
```

Docker images (`Dockerfile`, `Dockerfile.dashboard`, `Dockerfile.lambda`) and Compose files (`docker-compose.yml`, `compose.dashboard.yml`) are described in [docs/deployment.md](docs/deployment.md#docker).

## Environment variable configuration

All variables are documented in [.env.example](.env.example). `.env` is git-ignored; never commit real values. Common ones:

| Variable | Default | Purpose |
| --- | --- | --- |
| `TVMAZE_ENABLED`, `TVMAZE_COUNTRY`, `TVMAZE_REFRESH_INTERVAL` | `true`, `GB`, `3600` | TVmaze ingestion |
| `TV_LAZY_REFRESH` | `true` | Refresh stale data on read (serverless-friendly) |
| `DASHBOARD_PUBLIC` | `true` | Public read-only dashboard; `false` requires a key |
| `ADMIN_AUTH_REQUIRED` | `true` | Ignored (forced on) in production |
| `ADMIN_API_KEY`, `OPERATOR_API_KEY`, `CRON_SECRET` | empty | **Secrets.** Protected routes fail closed when unset |
| `BARB_ENABLED` | `false` | Marks a licensed Barb API as configured (not implemented). CSV import needs no flag |
| `YOUTUBE_ENABLED`, `YOUTUBE_API_KEY` | `false`, empty | YouTube livestream status. **Key is a secret** |
| `DEMO_MODE_ENABLED` | `false` | Allows clearly labelled synthetic audience demo data. Keep off in production |
| `OFCOM_ENABLED`, `OFCOM_S3_BUCKET`, `OFCOM_AWS_REGION`, `OFCOM_AWS_PROFILE` | `true`, your bucket, `eu-west-2`, local profile | Ofcom datasets. Credentials are never variables: Lambda uses its IAM role, local use an AWS CLI profile |
| `SCHEDULE_ARCHIVE_S3_BUCKET`, `SCHEDULE_ARCHIVE_WRITES` | empty | Optional S3 archive of fetched schedule days. Writes default on only for deployed hosts |
| `SQLITE_PATH` | `var/events.db` (`/tmp` on serverless) | Local store |
| `BIGQUERY_TV_DATASET`, `BIGQUERY_CREDENTIALS_JSON` | unset | Optional shared store. Credentials JSON is a **secret** |
| `CORS_ORIGINS`, `RATE_LIMIT_PER_MINUTE` | empty, `120` | Cross-origin allow-list and rate limit |
| `BRANDFETCH_ENABLED`, `BRANDFETCH_CLIENT_ID` | `false`, empty | Optional broadcaster logos |
| `EVENT_BACKEND`, `PUBSUB_TOPIC` | `sqlite`, unset | Event backend: `sqlite` or `pubsub` |
| `PLATFORM_MODE` | `demo` | Self-service UI: `demo` (unauthenticated identities) or `production` |

## API documentation

Interactive documentation is generated by FastAPI at `/docs` (Swagger UI), `/redoc` and `/openapi.json`, for example <https://media-streaming-data-platform.vercel.app/docs>. The full TV route list is in [docs/uk-tv-api.md](docs/uk-tv-api.md).

| Area | Routes (read-only unless noted) |
| --- | --- |
| Health and sources | `GET /healthz`, `GET /api/v1/status`, `GET /api/v1/providers`, `GET /api/sources/status` |
| TV schedule and analytics | `/api/v1/tv/*`, `/api/v1/analytics/*` |
| TVmaze catalogue | `/api/v1/tvmaze/*` |
| Audience (Barb, ONS, YouTube) | `/api/audience`, `/api/audience/history`, `/api/viewing-hours`, `/api/population`, `/api/youtube/live`; `POST /api/audience/import` is **admin only** |
| Ofcom | `/api/v1/ofcom/status`, `/datasets`, `/datasets/{id}`, `/analytics/{overview,tv,radio,psb,telecoms}`; `POST /api/v1/ofcom/refresh` is **operator only** |
| S3 ingestion | `GET /api/v1/ingestion/s3/status`; Barb `inspect` and `import` are **operator only** |
| Event ingestion | `POST /v1/events` returns `202` accepted, `422` invalid contract, `503` publisher unavailable |

Protected routes use `X-API-Key` (or a Bearer token) with `public < operator < admin` roles and fail closed when no key is configured. Every Ofcom analytics response carries `datasets[]` with attribution, reporting period and freshness, and unknown filter values return `422` listing the valid ones.

```bash
curl -s https://media-streaming-data-platform.vercel.app/api/v1/providers
curl -s "http://localhost:8000/api/v1/tv/schedule?limit=3"
curl -X POST -H "X-API-Key: $ADMIN_API_KEY" http://localhost:8000/api/v1/ingestion/refresh
```

## Testing and code coverage

Measured on 20 December 2026 against `master`:

| Suite | Command | Result |
| --- | --- | --- |
| Python (unit, API, in-process end-to-end, Streamlit AppTest) | `python -m pytest --cov` | 827 passed, 1 skipped, **1 failed** |
| Python coverage | `python -m pytest --cov` | **92 %** of 9,371 statements across `catalog`, `dashboard`, `services`, `pipelines` |
| Frontend | `pnpm test` (Vitest) | 12 files, 113 tests passed |
| Lint | `ruff check .` | Passed |

The one failure is `tests/test_components.py::test_filter_sort_and_paginate`, a case-ordering assertion in the Streamlit table helper that is unrelated to the dashboard behaviour described here. It is open on `master` and is not hidden.

CI ([.github/workflows/ci.yml](.github/workflows/ci.yml)) also runs `pnpm typecheck` and `pnpm build` with a check that `dashboard/web/react` is up to date, Playwright responsive layout checks, jsdom smoke tests of every dashboard route, `pip-audit`, a gitleaks history scan, Trivy image scans and data-product validation. [security.yml](.github/workflows/security.yml) adds Bandit and CodeQL (Python and JavaScript). The browser suite (`tests/e2e`) and accessibility checks are described in [UI-DESIGN-SYSTEM.md](UI-DESIGN-SYSTEM.md#accessibility).

## Security and data governance

- **Secrets:** none in the repository, images or logs. Keys come from environment variables or a secret store; `.env` and Terraform state are git-ignored; a test scans for committed credentials; gitleaks runs in CI.
- **Access control:** public read-only routes; operator and admin routes need an API key compared in constant time and fail closed. Rate limiting, input validation, parameterised SQL, a strict Content Security Policy and security headers are applied.
- **AWS:** no root or long-lived keys, least-privilege roles, permissions boundary, private S3 bucket.
- **Data governance:** every metric carries its source and classification; audience figures are N/A without authorised data; third-party licences (TVmaze CC BY-SA 4.0, ONS OGL v3.0, Ofcom and Barb terms) are respected and attributed; no personal data is processed.

The full policy, including supported versions and how to report a vulnerability, is in [SECURITY.md](SECURITY.md).

## Project structure

```text
.
├── frontend/                  # React + TypeScript + Vite source (Shadcn UI, Tailwind, ReUI)
├── dashboard/
│   ├── web/                   # Design tokens, original SPA and committed React build (web/react)
│   ├── app.py, views/ ...     # Streamlit self-service platform UI
│   └── assets/images/         # Application logo
├── services/
│   ├── ingestion/             # FastAPI app and event contract (main.py, contracts.py, store.py)
│   ├── tv/                    # TVmaze, audience, Barb, YouTube, providers, analytics
│   └── ofcom/                 # Ofcom S3 readers, schema validation, cache, Barb-from-S3
├── pipelines/                 # Local worker and Apache Beam streaming job
├── catalog/, catalogue/       # Self-service service layer, `platform` CLI, manifests and policy
├── data-products/             # dbt project
├── infrastructure/            # Terraform (Google Cloud), aws/ CloudFormation templates
├── templates/                 # Data product Terraform templates
├── monitoring/                # Dashboard JSON and proposed SLOs
├── event-generator/           # Synthetic event client
├── scripts/                   # Demo, analytics, Dataflow and Vercel build scripts
├── tests/                     # Pytest, jsdom and Playwright suites
├── docs/                      # Guides, ADRs, runbooks, images and screenshots
├── .github/workflows/         # CI, security, container publishing, scheduled ingestion
├── Dockerfile, Dockerfile.dashboard, Dockerfile.lambda
├── vercel.json, pyproject.toml, Makefile, .env.example
└── ARCHITECTURE.md, SECURITY.md, UI-DESIGN-SYSTEM.md, CONTRIBUTING.md, CHANGELOG.md, LICENSE, LICENSE.md
```

## Known limitations

- **No live Barb audience data.** Audience figures appear only after an authorised person imports a Barb export, and Barb data is historical, never real time. Without it the dashboard shows N/A.
- **Scheduled airtime is not viewing.** TVmaze provides schedules and community ratings only.
- **Serverless state is per instance.** SQLite on Vercel and Lambda lives in `/tmp` and does not survive cold starts. Imported Barb data and archived schedule days are restored from S3 on Lambda; other history needs BigQuery.
- **Rate limits are per instance** and do not bound total invocations. A concurrency cap and a budget alert are recommended.
- **Google Cloud path not deployed.** The event pipeline in the cloud (Pub/Sub, Dataflow, BigQuery, dbt, Cloud Run) and the provisioning workflow are configured and validated, not run against real infrastructure.
- **Some pages are still hosted from the original dashboard** inside the React shell (for example Data Products, Infrastructure, Settings). See [docs/FRONTEND.md](docs/FRONTEND.md).
- **Self-service demo mode is unauthenticated** by design; production mode needs OIDC sign-in, which is untested.
- **Synthetic events** are independent, not realistic viewing sessions, so retention or concurrency cannot be inferred.
- **No independent security review** has been carried out. See [SECURITY.md](SECURITY.md#known-limitations).
- **One failing test** on `master` (see [Testing](#testing-and-code-coverage)).

## Further documentation

[ARCHITECTURE.md](ARCHITECTURE.md) · [CONTRIBUTING.md](CONTRIBUTING.md) · [CHANGELOG.md](CHANGELOG.md) · [UI-DESIGN-SYSTEM.md](UI-DESIGN-SYSTEM.md) · [docs/deployment.md](docs/deployment.md) · [docs/FRONTEND.md](docs/FRONTEND.md) · [docs/TVMAZE.md](docs/TVMAZE.md) · [docs/uk-tv-api.md](docs/uk-tv-api.md) · [docs/REPORTED_UK_VIEWING.md](docs/REPORTED_UK_VIEWING.md) · [docs/self-service.md](docs/self-service.md) · [docs/runbooks/teardown.md](docs/runbooks/teardown.md)

## Licence

Released under the [MIT Licence](LICENSE), Copyright (c) 2026 Dominic Wokorach. `LICENSE.md` is an identical copy. Third-party dependencies are installed under their own licences. TVmaze data is licensed [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) and ONS data under the Open Government Licence v3.0, separately from this project. No broadcaster data or branding is included.

Maintained by [@domwokorach](https://github.com/domwokorach). Use [GitHub Issues](https://github.com/domwokorach/media-streaming-data-platform/issues) for bugs and questions; report security issues as described in [SECURITY.md](SECURITY.md), not in public issues.
