<p align="center">
  <img
    src="./dashboard/assets/images/media_streaming_data_platform_icon.png"
    alt="Media Streaming Data Platform Logo"
    width="120"
  />
</p>

<h1 align="center">Media Streaming Data Platform</h1>

<p align="center">
  Self-Service Internal Developer Platform
</p>

[![Python](https://img.shields.io/badge/python-3.11%20%7C%203.12%20%7C%203.13-3776AB?logo=python&logoColor=white)](pyproject.toml)
[![Licence: MIT](https://img.shields.io/github/license/domwokorach/media-streaming-data-platform)](LICENSE)
[![Release](https://img.shields.io/github/v/release/domwokorach/media-streaming-data-platform?include_prereleases&sort=semver)](https://github.com/domwokorach/media-streaming-data-platform/releases)
[![CI](https://github.com/domwokorach/media-streaming-data-platform/actions/workflows/ci.yml/badge.svg?branch=master)](https://github.com/domwokorach/media-streaming-data-platform/actions/workflows/ci.yml)
[![Publish containers](https://github.com/domwokorach/media-streaming-data-platform/actions/workflows/publish-containers.yml/badge.svg?branch=master)](https://github.com/domwokorach/media-streaming-data-platform/actions/workflows/publish-containers.yml)
[![Docker](https://img.shields.io/badge/Docker-containerised-2496ED?logo=docker&logoColor=white)](#docker-containerisation)
[![Terraform](https://img.shields.io/badge/Terraform-%3E%3D1.6-7B42BC?logo=terraform&logoColor=white)](infrastructure/)
[![Google Cloud](https://img.shields.io/badge/Google%20Cloud-europe--west2-4285F4?logo=googlecloud&logoColor=white)](#google-cloud-deployment)
[![GHCR](https://img.shields.io/badge/GHCR-container%20images-181717?logo=github)](#github-container-registry)

A cloud-native, event-driven, containerised data platform for synthetic media streaming audience events, with a **self-service internal developer platform** on top. It ingests viewing events through a validated FastAPI service and processes them into analytical data products. The Streamlit platform UI and the `platform` CLI then let engineers discover, request, review and provision data products (BigQuery, Pub/Sub, IAM and monitoring) through validated manifests, approvals and GitHub Actions. It runs fully on a laptop or in Google Cloud Shell without a cloud account, and it includes Terraform for an optional Google Cloud deployment.

![Platform overview](docs/screenshots/overview-light.png)

> **Independent portfolio project.** This repository was built by an individual engineer to demonstrate platform and software engineering practice. It is inspired by general media streaming requirements. It is not affiliated with, endorsed by or representative of ITV or any other broadcaster, and it contains no proprietary infrastructure, data or branding. Ingested viewing events are synthetic. The separate [Reported UK Viewing](docs/REPORTED_UK_VIEWING.md) page uses attributed, publicly reported Barb / Ofcom aggregate statistics, not live audience data.

## Contents

- [Project introduction](#project-introduction)
- [Business use cases](#business-use-cases)
- [Technology stack](#technology-stack)
- [Self-service platform](#self-service-platform)
- [System architecture](#system-architecture)
- [Repository structure](#repository-structure)
- [Getting started](#getting-started)
- [UK TV and streaming data (TVmaze)](#uk-tv-and-streaming-data-tvmaze)
- [Ofcom datasets (Amazon S3)](#ofcom-datasets-amazon-s3)
- [Application endpoints](#application-endpoints)
- [Reported UK Viewing (Barb / Ofcom)](docs/REPORTED_UK_VIEWING.md)
- [Docker containerisation](#docker-containerisation)
- [GitHub Container Registry](#github-container-registry)
- [Google Cloud deployment](#google-cloud-deployment)
- [Testing and quality assurance](#testing-and-quality-assurance)
- [CI/CD](#cicd)
- [Engineering coverage summary](#engineering-coverage-summary)
- [Known limitations](#known-limitations)
- [Troubleshooting](#troubleshooting)
- [Roadmap](#roadmap)
- [Documentation](#documentation)
- [Licence](#licence)
- [Maintainer](#maintainer)

## Project introduction

### Business problem

Streaming services generate high volumes of small, independent events: playback starts and ends, errors and advertisement impressions. Product, content, advertising and operations teams need these events turned into trustworthy, timely aggregates. Raw events arrive out of order, can be duplicated by client retries and can be malformed. The platform has to accept events reliably, reject bad data without leaking it, deduplicate and publish well-defined data products.

### Engineering objectives

- Accept events through a versioned, validated contract and acknowledge them only after they are durably stored or published.
- Keep local development free, fast and reproducible, with the same contract as the cloud path.
- Describe all cloud infrastructure as code, with least-privilege service accounts.
- Deliver events at least once and deduplicate explicitly using immutable event IDs.
- Automate linting, testing, image builds and image publishing in CI.
- Be honest about what is verified, what is configured and what is planned.

### Scope

| In scope | Out of scope |
| --- | --- |
| Synthetic event generation, HTTP ingestion and schema validation | Real viewer data or personal information |
| Local SQLite processing, analytics and Streamlit dashboard | Production operation or availability guarantees |
| Terraform for Pub/Sub, Dataflow, BigQuery, Cloud Run, IAM and monitoring | Multi-region disaster recovery |
| dbt data products and data tests | Realistic viewer session modelling |
| CI, container builds and GHCR publishing | Automated cloud deployment (deliberately manual) |

### Key capabilities

- **Validated ingestion:** `POST /v1/events` accepts a strict Pydantic v2 contract (`schema_version` 1, unknown fields rejected, timezone-aware UTC timestamps).
- **Interchangeable publishers:** a durable SQLite inbox locally, or Google Cloud Pub/Sub in the cloud, selected by `EVENT_BACKEND`.
- **Idempotent processing:** the local worker drains the inbox atomically. Primary keys make replays harmless, and invalid payloads go to a `rejected_events` table.
- **Streaming pipeline:** an Apache Beam job reads Pub/Sub, validates, writes to BigQuery and routes rejects to a sanitised topic.
- **Data products:** dbt views deduplicate raw events and build daily programme viewership with data tests.
- **Internal developer platform:** a 15-page Streamlit UI (overview, catalogue, self-service, infrastructure, pipelines, analytics, observability, deployments, CI/CD, security, governance, cost, docs, settings, component gallery) built from reusable components, Google Material Symbols and a token-based light and dark theme.
- **Self-service provisioning:** `platform/v1` `DataProduct` manifests validated against a schema and an organisational policy; requests, approvals (two for production), dry runs, decommissioning and an append-only audit log, shared by the UI and the `platform` CLI; a Terraform module and a gated GitHub Actions workflow for apply.
- **Infrastructure as code:** Terraform provisions all Google Cloud resources, IAM bindings, an alert policy and a dashboard.
- **Automation:** GitHub Actions lints, tests, runs the demo, builds both images, validates Terraform and publishes images to GHCR.

### Target users and stakeholders

| Stakeholder | Interest |
| --- | --- |
| Data analysts and data scientists | Daily programme viewership, engagement and error data products |
| Data engineers | Event contract, pipeline, deduplication and dbt models |
| Platform engineers | Infrastructure as code, CI/CD, containers, IAM and observability |
| Product and advertising teams | Popularity, watch time and advertisement impression trends |
| Reviewers and hiring managers | Evidence of engineering practice across the stack |

## Business use cases

All use cases are served by synthetic data. "Local" means the SQLite path and Streamlit dashboard; "Cloud" means the dbt model `daily_viewership` in BigQuery, which is configured but not yet deployed.

| Use case | How it is supported | Where |
| --- | --- | --- |
| Television audience analytics | Distinct viewer IDs with a `playback_started` event, per programme | Local and cloud |
| Programme popularity | Playback starts and events per `programme_id` | Local and cloud |
| Audience engagement | Starts, watch time and viewer counts per programme | Local and cloud |
| Viewing duration | Sum of `watch_seconds` on `playback_ended` events | Local and cloud |
| Advertisement impressions | Count of `ad_impression` events | Local dashboard and cloud |
| Playback errors | Count and share of `playback_error` events | Local and cloud |
| Device distribution | `device_type` breakdown and filter (`smart_tv`, `mobile`, `web`, `tablet`) | Local dashboard |
| Regional viewing statistics | `region` breakdown and filter | Local dashboard |
| Platform operational monitoring | API liveness locally; Pub/Sub backlog alert and Cloud Monitoring dashboard in the cloud | Local and cloud (cloud not deployed) |

The generator creates independent events rather than realistic sessions, so retention, concurrency and session-level metrics cannot be inferred.

## Technology stack

Status key: **Verified** means it was executed and checked; **Configured** means the code or configuration exists but has not been run against real infrastructure; **Planned** means it is not implemented yet.

| Technology | Purpose | Status |
| --- | --- | --- |
| Python 3.11–3.13 (3.12 preferred) | All application, pipeline and tooling code | Verified on 3.12 locally and 3.11 in CI |
| FastAPI | Ingestion API (`services/ingestion/main.py`) | Verified |
| Pydantic v2 | Event contract (`services/ingestion/contracts.py`) | Verified |
| Uvicorn | ASGI server for the API | Verified |
| Streamlit and pandas | Local analytics dashboard (`dashboard/`) | Verified by tests and container build |
| SQLite (WAL mode) | Local inbox, processed events and rejects | Verified |
| Docker | API image (`Dockerfile`) and dashboard image (`Dockerfile.dashboard`) | Verified: built and published by CI |
| Docker Compose | Local API with a persistent volume, plus a dashboard overlay | Configuration validated |
| Terraform (`hashicorp/google` ~> 6.0) | All Google Cloud resources and IAM | Configured |
| Google Cloud Platform | Target cloud, project `media-streaming-data-platform`, region `europe-west2` | Configured |
| Cloud Run | Managed hosting for the ingestion API | Configured |
| Pub/Sub | Event topic, processing subscription and rejected-events topic | Configured |
| Artifact Registry | Private Docker repository `media-platform` | Configured |
| Apache Beam and Dataflow | Streaming validation and BigQuery load (`pipelines/streaming.py`) | Configured |
| BigQuery | Partitioned, clustered raw table and analytics dataset | Configured |
| Cloud Storage | Private Dataflow staging bucket with 14-day lifecycle | Configured |
| dbt (BigQuery adapter) | Deduplicated staging view, daily viewership view and data tests | Configured |
| Cloud Monitoring | Backlog-age alert policy and operations dashboard | Configured |
| Cloud Logging | Default Cloud Run and Dataflow logs; the API logs event IDs only | Configured |
| IAM | Separate ingestion and Dataflow service accounts with scoped roles | Configured |
| GitHub Actions | CI, GHCR publishing and opt-in Artifact Registry publishing | Verified (CI and GHCR) |
| GitHub Container Registry | Public API and dashboard images | Verified |
| Pytest | Unit and in-process end-to-end tests | Verified: 33 passed |
| Ruff | Linting (`E4`, `E7`, `E9`, `F`, `I`) | Verified: lint passes |
| Bash | Demo and Dataflow launch scripts | Demo verified |
| Makefile | Developer command shortcuts | Verified for the local targets |

## Self-service platform

The platform UI and the `platform` CLI share one service layer (`catalog/`), so a manifest is validated, requested and approved the same way everywhere.

| Self-service form with live validation | Confirmation before submitting |
| --- | --- |
| ![Self-service form](docs/screenshots/self-service-form.png) | ![Submit confirmation](docs/screenshots/submit-confirmation.png) |
| **Approved request with a sanitised dry-run log** | **Data product catalogue (dark theme)** |
| ![Approved request and dry run](docs/screenshots/approved-dry-run.png) | ![Data product catalogue](docs/screenshots/data-products-dark.png) |

```mermaid
flowchart TD
  U[Engineer] --> UI[Self-Service UI] & CLI[platform CLI]
  UI & CLI --> V[Schema + policy + duplicate validation]
  V --> R[Provisioning request<br/>append-only audit]
  R --> A{Approvers<br/>1, or 2 for prod}
  A -->|approved| D[Dry run: plan preview]
  V --> S[Scaffolding: manifest,<br/>Terraform root, docs]
  S --> PR[Pull request] --> CI[CI: validate, render,<br/>terraform validate]
  CI --> W[provision-data-product workflow<br/>plan → environment approval → apply]
  W -->|WIF, no keys| GCP[(BigQuery · Pub/Sub · IAM · Monitoring)]
  W -. run URL + SHA recorded by admin .-> C[Catalogue status: Active]
```

```bash
platform init > my-product.yaml          # the compact platform/v1 example
platform validate my-product.yaml        # schema, policy and duplicate checks with fixes
platform plan my-product.yaml            # resources the module would create
platform scaffold my-product.yaml --out . # files for the pull request
```

- **Catalogue:** `catalogue/products/*.yaml`, searchable and filterable by owner, domain, environment and classification, with an 11-state lifecycle (Draft to Archived). A product is **Active** only with recorded deployment evidence.
- **Controls:** required monitoring and IAM, approved projects, regions and principals, retention by classification, two distinct approvers for production, typed confirmation for decommissioning, `prevent_destroy` on datasets, sanitised logs, and no Terraform or shell execution in the browser.
- **Default mode:** local demonstration. Identities are unauthenticated and provisioning stops at a dry run. Cloud provisioning needs Workload Identity Federation, protected GitHub Environments and a state bucket, none of which are configured here.
- **Design:** Streamlit-native components, a [central Material Symbols registry](docs/material-symbols.md), [design tokens](docs/design-system.md) applied to light and dark themes, WCAG 2.2 AA contrast checked in tests, and status always shown as text and icon.
- **Honest numbers:** every metric is labelled *measured*, *proposed target*, *estimate* or *not available*, with its source. Synthetic data is marked. Nothing is invented.

Read [docs/self-service.md](docs/self-service.md) for the manifest schema, workflow and configuration, [docs/architecture.md](docs/architecture.md) for the design and trust boundaries, and [docs/onboarding.md](docs/onboarding.md) to get started.

## System architecture

```mermaid
flowchart LR
  subgraph Clients
    G[Synthetic event generator]
  end
  subgraph Ingestion
    A[FastAPI ingestion API<br/>Pydantic validation]
  end
  subgraph Local["Local path (verified)"]
    I[(SQLite inbox)]
    W[Local batch worker]
    S[(SQLite viewing_events<br/>and rejected_events)]
    D[Streamlit dashboard]
  end
  subgraph Cloud["Google Cloud path (configured, not deployed)"]
    P[Pub/Sub topic]
    F[Apache Beam on Dataflow]
    B[(BigQuery raw table)]
    R[Rejected-events topic]
    T[dbt data products]
    M[Cloud Monitoring and Logging]
  end
  subgraph Delivery["Delivery and governance"]
    TF[Terraform]
    CI[GitHub Actions CI]
    REG[GHCR / Artifact Registry]
    IAM[IAM service accounts]
  end
  G -->|HTTP POST /v1/events| A
  A -->|EVENT_BACKEND=sqlite| I --> W --> S --> D
  A -->|EVENT_BACKEND=pubsub| P --> F --> B --> T
  F --> R
  P -. metrics .-> M
  A -. logs and metrics .-> M
  TF -. provisions .-> Cloud
  CI -->|images| REG
  IAM -. least privilege .-> Cloud
```

*Diagram description:* synthetic clients send events to the FastAPI API, which validates them. Locally, events go to a SQLite inbox, a worker processes them into analytical tables and the Streamlit dashboard reads them. In the cloud path, the API publishes to Pub/Sub, a Beam job on Dataflow writes valid events to BigQuery and rejects to a separate topic, and dbt builds data products. Terraform provisions the cloud resources, GitHub Actions builds and publishes images, and IAM service accounts restrict access.

See [ARCHITECTURE.md](ARCHITECTURE.md) for context, container, data-flow, CI/CD, security and reliability detail.

## TVmaze catalogue

Full TVmaze coverage (search, lookups, schedules, shows, seasons, episodes, people, credits, updates, embedding) is served through validated, cached routes under `/api/v1/tvmaze`, with new dashboard pages: Broadcasters, Streaming Schedule, People Directory, Search, API Explorer, Data Sources, and programme / episode / person detail pages. Incremental sync (`/updates`, resumable index ingestion), schedule coverage tracking and per-endpoint API monitoring are included. See [docs/TVMAZE.md](docs/TVMAZE.md) and the [endpoint coverage report](docs/TVMAZE_COVERAGE.md). Data © TVmaze, licensed [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) (separate from this project's MIT licence). TVmaze provides no audience figures.

## Frontend (React)

The default dashboard at `/` is a React + TypeScript app shell (Vite, Tailwind, shadcn/ui, ReUI, TanStack Table, Recharts, Google Material Symbols): collapsible sidebar, breadcrumbs, command search, reporting-period picker, provider status, refresh and light/dark themes, with responsive layouts from 320px phones to 1920px monitors. About 25 pages are React; the rest are hosted from the original dashboard inside the shell until migrated. The original dashboard remains at `/?legacy=1`. Source is in `frontend/`; the build is committed to `dashboard/web/react`, so FastAPI, Docker and Vercel serve it with no Node step. Commands, the component report, tested API connections and deployment notes are in [docs/FRONTEND.md](docs/FRONTEND.md).

## Repository structure

```text
.
├── .github/workflows/
│   ├── ci.yml                    # Lint, tests, coverage, scans, image builds, Terraform validation
│   ├── publish-containers.yml    # Verify, then build and push both images to GHCR
│   ├── provision-data-product.yml # Gated plan and apply for a data product
│   └── cloud-image.yml           # Manual, OIDC-authenticated push to Artifact Registry
├── services/ingestion/
│   ├── main.py                   # FastAPI app: /, /healthz, /v1/events
│   ├── contracts.py              # ViewingEvent contract (schema_version 1)
│   └── store.py                  # SQLite and Pub/Sub publishers
├── pipelines/
│   ├── local_worker.py           # Atomic SQLite inbox drain
│   ├── streaming.py              # Apache Beam / Dataflow streaming job
│   └── requirements.txt          # Beam dependencies
├── event-generator/generate.py   # Synthetic HTTP event client
├── catalog/                      # Self-service service layer and `platform` CLI
├── catalogue/
│   ├── products/                 # Registered DataProduct manifests
│   └── policy.yaml               # Teams, approvers, projects, regions, principals, retention
├── templates/data-product/       # Terraform root and product doc templates
├── dashboard/
│   ├── app.py                    # Multipage entry point (st.navigation)
│   ├── navigation.py             # Page registry: titles, icons, sections
│   ├── context.py                # Settings, identity, caches, notifications
│   ├── views/                    # One module per page (15 pages)
│   ├── components/               # Reusable UI components and the icon registry
│   ├── adapters/                 # Local, Cloud Monitoring, GitHub and repository data
│   ├── theme/tokens.py           # Design tokens
│   ├── queries.py                # Read-only SQLite queries and quality checks
│   └── assets/images/            # Application logo (also used as the favicon)
├── data-products/                # dbt project: sources, staging and daily models
├── infrastructure/               # Terraform: resources, IAM, monitoring, outputs
│   └── modules/data-product/     # BigQuery, Pub/Sub, IAM and alert per data product
├── monitoring/                   # Dashboard JSON and proposed SLOs
├── scripts/
│   ├── demo.sh                   # Self-contained local demo
│   ├── analytics.py              # Local SQL report
│   └── deploy-dataflow.sh        # Launch the Dataflow job
├── tests/                        # Pytest suites for the API and dashboard
├── docs/
│   ├── adr/                      # Architecture decision records
│   ├── runbooks/                 # Backlog and teardown runbooks
│   ├── architecture.md           # Self-service platform architecture
│   ├── self-service.md           # Manifest schema, workflow, CLI, configuration
│   ├── onboarding.md             # Ten-minute start for new users
│   ├── design-system.md          # Tokens, themes, accessibility, logo
│   ├── material-symbols.md       # Icon registry and licensing
│   ├── ui-components.md          # Component reference
│   ├── screenshots/              # Real application screenshots
│   └── verification.md           # Verification record
├── security/README.md            # Pointer to SECURITY.md
├── Dockerfile                    # API image (Python 3.11, non-root, port 8080)
├── Dockerfile.dashboard          # Dashboard image (Python 3.12, non-root, port 8501)
├── docker-compose.yml            # Local API with persistent volume
├── compose.dashboard.yml         # Dashboard overlay for docker-compose.yml
├── Makefile                      # Developer shortcuts
├── pyproject.toml                # Package metadata, dependencies, Ruff and Pytest config
├── setup.py                      # Shim for Dataflow --setup_file staging
├── .streamlit/config.toml        # Light and dark themes from the design tokens
├── ARCHITECTURE.md  SECURITY.md  CONTRIBUTING.md  CHANGELOG.md  LICENSE  LICENSE.md  README.md
```

| Path | Responsibility |
| --- | --- |
| `services/ingestion/` | The HTTP boundary. It owns the event contract and the publisher abstraction. |
| `pipelines/` | Event consumers: a one-shot local worker and the Beam streaming job. |
| `event-generator/` | Produces synthetic, reproducibly shaped events with no real audience data. |
| `dashboard/` | The platform UI: pages, reusable components, data adapters and theme. Analytics stay read-only over the processed SQLite tables. |
| `data-products/` | Cloud analytical models and tests in dbt. |
| `catalog/` | Shared self-service service layer: schema, policy, validation, catalogue, provisioning requests and audit, Terraform rendering, log sanitising, and the `platform` CLI |
| `catalogue/` | Registered data product manifests and the organisational policy (teams, approvers, projects, regions, principals, retention) |
| `templates/`, `infrastructure/modules/data-product/` | The fixed Terraform root template and the reusable data-product module used for every product |
| `infrastructure/` | The single source of truth for cloud resources. State and `terraform.tfvars` are Git-ignored. |
| `monitoring/` | Dashboard definition and proposed service level objectives. |
| `.github/workflows/` | CI, image publishing and the opt-in cloud image workflow. |
| `pyproject.toml` | Supported Python range, runtime and optional dependencies (`cloud`, `dev`), Ruff and Pytest configuration. |
| `.gitignore` / `.dockerignore` | Exclude virtual environments, local data, Terraform state, variables files and credentials. |

## Getting started

### Prerequisites

| Tool | Version | Needed for |
| --- | --- | --- |
| Python | 3.11, 3.12 or 3.13 (3.12 preferred) | Everything local |
| Git | Any recent | Cloning |
| Bash and curl | Any recent | `make demo` |
| Make | Optional | Shortcuts; every target has a plain command |
| Docker with Compose v2 | Optional | Container workflow |
| Terraform | 1.6 or later, below 2.0 | Cloud deployment only |
| Google Cloud CLI | Any recent | Cloud deployment only |

Check the Python version first with `python3 --version`.

- **macOS:** `brew install python@3.12`, then use `python3.12` in place of `python3` below.
- **Debian or Ubuntu Linux:** `sudo apt-get install python3.12 python3.12-venv` (or your distribution's supported 3.11–3.13 package).
- **Google Cloud Shell:** Python 3, Git, Docker, Terraform and the Google Cloud CLI are preinstalled. Confirm that `python3 --version` reports 3.11–3.13 before continuing.

### 1. Clone the repository

```bash
git clone https://github.com/domwokorach/media-streaming-data-platform.git
cd media-streaming-data-platform
```

Run every command below from this repository root.

### 2. Create a virtual environment and install dependencies

macOS, Linux and Cloud Shell use the same commands:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e '.[dev,dashboard]'          # API, worker, platform CLI, dashboard, tests, Ruff
# or simply: make install
```

### 3. Configure the environment

No configuration is needed for local use. The defaults are:

| Variable | Default | Used by |
| --- | --- | --- |
| `EVENT_BACKEND` | `sqlite` | API: `sqlite` or `pubsub` |
| `SQLITE_PATH` | `var/events.db` | API, worker, analytics, dashboard |
| `PUBSUB_TOPIC` | none | API when `EVENT_BACKEND=pubsub` (full topic ID) |
| `DASHBOARD_API_URL` | `http://127.0.0.1:8000` | Dashboard liveness check |
| `DEMO_PORT` | `8765` | `scripts/demo.sh` |
| `ID_TOKEN` | none | Generator, for authenticated Cloud Run |
| `PLATFORM_MODE` | `demo` | Platform UI: `demo` (unauthenticated demo identities) or `production` (OIDC sign-in) |
| `PLATFORM_DB` | `var/platform.db` | Provisioning requests, deployments and audit log |

The platform's other settings (policy path, integrations, icon fonts) are listed in [docs/self-service.md](docs/self-service.md#configuration).

Use the same `SQLITE_PATH` in every process if you override it. `var/` and `.env` files are Git-ignored.

### 4. Run the complete demonstration

```bash
make demo        # or: bash scripts/demo.sh
```

The demo starts the API on `127.0.0.1:8765` with a temporary database, sends 100 synthetic events, processes them, prints a per-programme report and deletes the temporary database. It does not populate the dashboard.

### 5. Run the backend, generate and process events

Terminal 1, the API:

```bash
make run         # or: python -m uvicorn services.ingestion.main:app --port 8000
```

Terminal 2, generate, process and report:

```bash
make generate    # or: python event-generator/generate.py --count 100
make process     # or: python -m pipelines.local_worker   (drains up to 1,000 events per run)
make analytics   # or: python -m scripts.analytics
```

### 6. Run the frontend

With the API running and events processed:

```bash
make dashboard   # or: python -m streamlit run dashboard/app.py --server.address 127.0.0.1 --server.port 8501
```

Open <http://127.0.0.1:8501>. The dashboard works without events too; pages say what is not available. Run it with `python -m` from the repository root so that the `dashboard` package can be imported. See [dashboard/README.md](dashboard/README.md) for metric definitions.

**Google Cloud Shell:** start the API and dashboard exactly as above, then use **Web Preview** (the eye icon in the Cloud Shell toolbar), choose **Change port** and enter `8000` for the API or `8501` for the dashboard. Web Preview connects to the Cloud Shell VM's loopback interface, so you do not need to bind to `0.0.0.0`.

### 7. Run the automated tests and lint

```bash
make test               # or: python -m pytest
make lint               # or: python -m ruff check .
make coverage           # tests with a coverage report
make validate-products  # or: platform validate   (all of catalogue/products)
make infra-validate     # Terraform fmt and validate, including the data-product module
```

## Data providers and YouTube livestreams

`GET /api/v1/providers` reports every source with one of eleven states (Connected, Connecting, Synchronising, API key required, Authentication failed,
Rate limit exceeded, No active livestream, Licence required, Stale data, Provider disabled, Connection failed), a plain-language message, the last
successful sync, the refresh frequency and the licence. The dashboard header, Overview and System Health show them, and an unavailable metric says *why*
(for example "BARB is optional and disabled; a BARB licence is required for viewing figures") instead of a generic label.

The **YouTube Live** page shows concurrent viewers of live streams on the five official UK news channels, with stored history for day, week, month,
quarter and year views. These are platform-reported YouTube numbers: they are never added to, or compared with, UK television audience or BARB figures.
Channel identity is verified (country must be GB) before any number is shown. Set `YOUTUBE_ENABLED=true` and `YOUTUBE_API_KEY` in the server environment;
see [docs/deployment.md](docs/deployment.md) for polling modes and quota.

## Dashboard UI

The SPA in `dashboard/web/` has a token-based design system (light, dark, system), a responsive shell (drawer and bottom navigation on mobile,
icon rail on tablet, collapsible sidebar on desktop), 33 reusable components, 23 views in three navigation groups, global search, a news page
and optional broadcaster logos. See [UI-DESIGN-SYSTEM.md](UI-DESIGN-SYSTEM.md).

```bash
make dev                                   # dashboard + API on http://localhost:8000 (PORT=... to change; the Streamlit dashboard uses 8501, or 8051 if you start it there)
node tests/js/charts.test.js               # component tests (jsdom)
node tests/e2e/responsive.cjs --full --shots=docs/screenshots   # real-browser layout + axe checks (needs playwright, axe-core)
```

Optional settings: `NEWS_ENABLED` (default true), `BRANDFETCH_ENABLED` / `BRANDFETCH_CLIENT_ID` (logos; check broadcaster brand guidelines first),
`GITHUB_REPOSITORY` (Deployment History).

## UK TV and streaming data (TVmaze)

The platform also ingests the UK television and streaming schedule from the free [TVmaze API](https://www.tvmaze.com/api)
(no credentials) and serves it through a read-only dashboard and a versioned REST API.

```mermaid
flowchart LR
  TVM[TVmaze API] -->|retry, backoff, throttle| ING[Ingestion pipeline<br/>validate · normalise · dedupe]
  ING --> DB[(SQLite store<br/>UTC timestamps)]
  ING -.optional.-> BQ[(BigQuery)]
  DB --> API[FastAPI /api/v1]
  API --> UI[Dashboard SPA<br/>10 sections · dark/light]
  SCH[Vercel Cron · GitHub Actions · Cloud Scheduler] -->|authenticated refresh| API
```

* **Dashboard** at `/` (local: `make dev` → <http://localhost:8000>; the separate Streamlit event dashboard is <http://localhost:8501>, styled with the same tokens): Platform Overview, UK Television, Streaming Platforms, TV Schedule,
  Programme Catalogue, Audience Analytics, Data Ingestion, API Monitoring, Data Quality, System Health.
* **API** under `/api/v1` with Swagger UI at `/docs`; see [docs/uk-tv-api.md](docs/uk-tv-api.md).
* **Public and read-only.** Refreshing data and reading logs need an API key (operator/admin roles); with no key configured these fail closed.
* **Ratings are not viewing figures.** TVmaze offers community ratings only. No audience counts are shown, and no estimated or
  simulated figures are presented as official data. BARB is optional and disabled until you hold a licence; Netflix is a ranking source; YouTube livestream viewers are real but platform-reported and kept separate (see below).
* Data attribution: *Data provided by TVmaze.com* (CC BY-SA 4.0).

```bash
pip install -e '.[dev]'
export ADMIN_API_KEY=$(python -c "import secrets; print(secrets.token_urlsafe(32))")
make dev                     # TV dashboard + API on http://localhost:8000 (PORT=8061 make dev to change)
make tv-refresh              # ingest from TVmaze via the CLI
curl localhost:8000/api/v1/tv/schedule?limit=3
curl -X POST -H "X-API-Key: $ADMIN_API_KEY" localhost:8000/api/v1/ingestion/refresh
```

## AWS deployment (Lambda + Function URL)

The FastAPI backend can run on AWS Lambda (container image, HTTPS Function URL, about $0 at demo traffic) with the Vite/React frontend on Vercel proxying to it. Template: [infrastructure/aws/lambda-api.yml](infrastructure/aws/lambda-api.yml); image: [Dockerfile.lambda](Dockerfile.lambda); runbook, cost and limits: [docs/deployment.md](docs/deployment.md#aws-lambda-backend-free-tier-friendly).

Configuration is in [.env.example](.env.example); deployment (Vercel, Docker, Terraform, scheduling) is in
[docs/deployment.md](docs/deployment.md). The earlier synthetic-event snapshot page remains available at `/snapshot`.

### Television and audience analytics

The dashboard has a global date filter (Today … Last year, custom range), Day/Week/Month/Quarter/Year granularity and
previous-period comparison. Sections: Platform Overview, TV Channels (discovered from the schedule), Weekly, Monthly and Yearly
Analytics, UK Population & Audience (ONS population by nation and age band, with an official ONS-boundary choropleth),
UK Television, Streaming Platforms, TV Schedule, Programme Catalogue, Audience Analytics and the operational pages.

| Data | Source | Classification | Status |
| --- | --- | --- | --- |
| Schedules, channels, programmes | TVmaze | Live API metadata | Live, hourly |
| Population by nation and age band | ONS mid-year estimates (OGL v3.0) | Official population statistics | Live, load via `population` refresh |
| Netflix UK Top 10 | Netflix published TSV | Streaming popularity rankings | Live, weekly. Rankings, **not** viewers |
| YouTube livestream concurrent viewers | YouTube Data API v3 (BBC News, ITV News, Channel 4 News, 5 News, Sky News) | Platform-reported livestream viewers: **not UK TV audience** | Needs `YOUTUBE_ENABLED=true` + `YOUTUBE_API_KEY` (server-side only); polled every 60 s subject to quota |
| YouTube video views | YouTube Data API | Streaming popularity rankings | Optional `YOUTUBE_VIDEO_IDS` |
| Audience viewers, share, viewing hours, demographics, regions | BARB | Official audience measurement | **N/A until you import BARB data** (admin CSV import) or add a licensed adapter |
| Demo audience figures | Deterministic generator | Synthetic demonstration data | Off. `DEMO_MODE_ENABLED=true` + the "Demo Mode" toggle; every view is bannered |

* Audience metrics show **N/A**, never an estimate. Unique viewers (reach) are non-additive and shown only for the exact period they were
  measured for; viewing hours are summed, average audiences are averaged, channel audiences are never summed into a total.
* Population reach is computed only when a measured reach exists for the same nation **and** age band as the ONS population.
* Load real BARB figures with `python -m services.tv.cli import-audience file.csv --source BARB --classification "Official audience measurement" --measurement-type "..."`
  (CSV columns: `date, period_type, channel, programme, region, age_group, measure, value, unit`). Check BARB's licence terms first.
* History accumulates as the hourly job runs; `python -m services.tv.cli backfill --start YYYY-MM-DD --end YYYY-MM-DD` loads past schedule days (max 31 per call).
* **Broadcaster logos (optional):** set `BRANDFETCH_ENABLED=true` and `BRANDFETCH_CLIENT_ID` (public by design, never use the Brandfetch *API key* in
  this app). Logos are broadcaster-level (e.g. `bbc.co.uk` for every BBC channel), matched only for BBC, ITV, Channel 4 group, Channel 5 and Sky;
  everything else keeps initials, and a failed image load falls back to initials. They are third-party trademarks: check each broadcaster's brand
  guidelines before enabling on a public deployment. The CSP allows `cdn.brandfetch.io` only when this is enabled.
* Full endpoint list: [docs/uk-tv-api.md](docs/uk-tv-api.md).

## Audience, viewing hours and YouTube live (Barb / ONS / YouTube)

New read routes (public when `DASHBOARD_PUBLIC=true`): `GET /api/audience`, `/api/audience/history`, `/api/viewing-hours`, `/api/population`,
`/api/youtube/live`, `/api/sources/status`, and the existing `GET /healthz`. `POST /api/audience/import` is admin-only.

| Dataset | Source | How it arrives | Status without data |
| --- | --- | --- | --- |
| UK TV audience, broadcaster share, viewing minutes | [Barb weekly viewing summary](https://www.barb.co.uk/viewing-data/weekly-viewing-summary-new/) | Authorised CSV import (no public API; the site is not scraped) | `available: false`, UI shows an empty state |
| UK population | ONS mid-year estimates (Beta API, newest edition covering all four nations) | Lazy refresh + `POST /api/v1/ingestion/population/refresh` | `available: false` |
| Live news viewers | YouTube Data API v3 (`search.list` `eventType=live`, `videos.list` `snippet,liveStreamingDetails,statistics`) | Server-side polling, quota-guarded | Explicit status (see below) |
| Schedules and metadata | TVmaze | Scheduled ingestion | Unchanged; TVmaze ratings are never audience |

**Importing Barb data.** Download the CSV from the Barb page, then (admin key):

```bash
curl -X POST "$API/api/audience/import?period_type=week&period_start=2026-12-07&basis=C7%20TV%20Set%20(As%20Broadcast)&universe=UK%20TV%20Households&reach_unit=thousands&minutes_basis=per_person&universe_size=NNNN" \
  -H "X-API-Key: $ADMIN_API_KEY" --data-binary @weekly-viewing-summary.csv
```

You supply what the page states beside the table: the Monday the period starts, the basis, the universe name, whether reach is in
`thousands`, `percent` or `people`, whether minutes are `per_person` or `per_viewer`, and (optionally) the universe size. A CSV with both
the weekly and four-week column groups stores the group named by `period_type`. Blank, `-`, `*` and `n/a` cells stay missing; they are
never stored as zero. Persistence follows `SQLITE_PATH`: on Lambda (`/tmp`) imported data does not survive a cold start, so run the import against a
durable backend (ECS with a volume, or local) for a persistent deployment.

**Rules enforced in code** (`services/tv/change.py`, `services/tv/barb_weekly.py`, tests in `tests/test_barb_weekly.py`):

- Change = `((current - previous) / previous) * 100`; absolute change alongside; `None`, NaN or a zero previous value give no percentage and a stated reason.
- Only like-for-like periods are compared (same type, length, basis and universe); otherwise change is `unavailable` with the reason.
- Hours = minutes / 60; weekly = daily x 7. Aggregate viewing hours need per-person minutes and the matching universe size, otherwise they are `null`.
- Reach is never summed across channels. A broadcaster's share is the sum of its channels only when every channel has a published share.
- ONS population and Barb's universe are returned separately; reach % is relative to the universe Barb states, never the ONS total.

**YouTube channel status** (`status` on each channel of `/api/youtube/live`): `live`, `viewers_unavailable`, `scheduled`, `not_live`,
`stale`, `api_key_missing`, `quota_exceeded`, `api_error`, `connection_error`, `unverified`, `disabled`. `not_live` is returned only when the
latest poll succeeded and is recent; a failed or old poll can never produce it. Channel IDs are resolved by handle and verified (country `GB`)
before use. Discovery uses a cheap uploads-playlist check plus a cached `search.list`; viewer counts are refreshed in 50-ID batches.

## Ofcom datasets (Amazon S3)

Five Ofcom industry datasets live at the root of the S3 bucket `media-streaming-ofcom-data` (region `eu-west-2`). The platform reads them with
Boto3, validates each schema, aggregates them once and serves cached analytics. **These are industry statistics (revenue, spend, output hours,
telecoms), not audience viewing figures**: they are never mixed with Barb or YouTube metrics, and every response says so
(`is_audience_measurement: false`).

| Dataset id | File | Format | Rows | Reporting period |
| --- | --- | --- | --- | --- |
| `tv-industry` | `tv-industry-revenue-output-spend.csv` | CSV | 728 | 2013–2025 |
| `commercial-radio` | `commercial-radio-revenue-spend-stats-calendar.csv` | CSV | 73 (incl. footnotes) | 2012–2025 |
| `psb-hours-spend` | `psb-hours-spend-for-website.csv` (73 MB) | CSV | 308,412 | 2008–2025 |
| `psb-spend-by-source` | `psb-spend-by-source.xlsx` | Excel | 89 | 2010–2024 |
| `telecoms` | `telecoms-data.xlsx` | Excel (wide) | 129 | 2007–2025 |

Row counts and periods were measured against the real bucket on 20 December 2026.

### Credentials (never in the repository)

**Identities** ([infrastructure/aws/identities.yml](infrastructure/aws/identities.yml), stack `media-platform-identities`): nobody uses the AWS root user or an access key.
People sign in with IAM Identity Center (`aws sso login --sso-session portfolio`) and receive temporary credentials from one of two permission sets:

| Profile | Permission set | Can |
| --- | --- | --- |
| `media-platform` (local development) | `MediaPlatformS3ReadOnly`, 8 h | read objects in the bucket; nothing else |
| `media-platform-deploy` | `MediaPlatformDeployer`, 4 h | manage only the `media-platform-lambda` stack, its ECR repository, function, log group and execution role, in `eu-west-2` |

The deployer cannot escalate: roles may only be created with the permissions boundary `media-platform-lambda-boundary` (S3 on this bucket and the function's own log
group), only `AWSLambdaBasicExecutionRole` can be attached, `PassRole` is limited to Lambda, and removing the boundary is denied. The Lambda execution role is created by
the stack with CloudWatch logging and the S3 access described below.


- **Production (AWS Lambda):** the function's IAM role (`infrastructure/aws/lambda-api.yml`) grants `s3:GetObject` on the bucket's objects and
  `s3:ListBucket` on the bucket, nothing else. There is no access key in the template, image or environment.
- **Local development:** a named AWS CLI profile. `aws login` profiles need the CRT extension, which is a project dependency
  (`botocore[crt]`).

```bash
aws sso login --sso-session portfolio        # browser sign-in; temporary credentials, no key
aws sts get-caller-identity --profile media-platform
cp .env.example .env                        # OFCOM_AWS_PROFILE=media-platform, OFCOM_S3_BUCKET, OFCOM_AWS_REGION
pip install -e '.[dev]'
python -m services.ofcom validate           # stats and schema-checks all five files, prints one line per dataset
python -m services.ofcom ingest --force     # re-ingest everything; without --force only changed files are read
make run                                    # then open http://127.0.0.1:8000/#/ofcom
```

### Schema validation

Every file is checked on ingestion: required columns (error, no analytics are published), unexpected columns, declared versus observed column
types, plausible row counts, duplicate keys, non-numeric values and per-column null/distinct/range profile. Findings are exposed at
`GET /api/v1/ofcom/datasets/{id}` and in the dashboard's "Datasets and schema" tab. Notable things found in the real files and how they are handled:

- Radio CSV ends with blank rows and a footnote: kept as a dataset note, not loaded as data.
- Telecoms workbook is wide, has a repeated `Landline` header (suffixed `(2)`) and uses `-` for "not published": treated as **missing, never zero**.
- TV values are CPI-adjusted at **2025 prices for revenue and 2024 prices for spend** (read from each row's own source note); `Nominal value` is kept separately.
- PSB CSV states no spend unit and its `Source` column contains the unresolved text `Nominal-CPI text`. Spend is read as £ thousand (inferred from magnitude:
  2023 total ≈ 2,985,464) and is flagged `unit_basis: inferred` / `price_basis: unspecified` everywhere it is shown. The by-channel and by-genre views are
  the same totals sliced two ways and are reconciled on every ingestion (192 groups, 0 mismatches on the current file).

### Processing and caching

- CSV files are **streamed** (1 MiB buffer, one row at a time) and aggregated while reading. Measured on the real bucket: all five files ingest in ≈ 6.5 s with
  a peak of ≈ 100 MB resident for the whole Python process; the 73 MB file is never held in memory or written to disk.
- Excel workbooks are small and read in openpyxl read-only mode (25 MB hard limit).
- Processed analytics are cached: memory → local disk (`OFCOM_CACHE_DIR`) → optional shared copy in the bucket (`OFCOM_PROCESSED_PREFIX`).
  A cached record is valid while the S3 object's ETag and size are unchanged, checked with **one HEAD request at most every `OFCOM_CHECK_INTERVAL` seconds**
  (default 1 h). The large CSV is downloaded again only when it changes. Cold first request ≈ 7 s; cached requests ≈ 0.15 s.
- If S3 is unreachable the last good data is served and flagged `stale` with the reason; with nothing cached the API returns `503` with a `Retry-After`.

### API (`/api/v1/ofcom/*`, public read-only, same access rules as the other read routes)

| Path | Purpose |
| --- | --- |
| `GET /status` | Pipeline state and per-dataset freshness (no bucket name, profile or credentials are returned) |
| `GET /datasets`, `/datasets/{id}`, `/datasets/{id}/schema` | Catalogue, schema report, validation issues, row sample |
| `GET /analytics/overview` | Headline figures; each is one published row with its year, unit and change |
| `GET /analytics/tv?chart=&metric=&year_from=&year_to=` | TV revenue, spend, output hours |
| `GET /analytics/radio?segment=&year_from=&year_to=` | Commercial radio revenue by segment |
| `GET /analytics/psb?scope=&time_of_day=&genre=&year_from=&year_to=` | PSB hours and spend by channel/genre, first-run spend by source |
| `GET /analytics/telecoms?sector=&title=&year_from=&year_to=` | Telecoms series |
| `POST /refresh?dataset_id=&force=` | Operator key: check S3 and re-ingest what changed. `GET /api/v1/ingestion/cron` also does this |

Every analytics response carries `datasets[]` with `attribution`, `reporting_period`, `freshness` (`current` / `stale`, ingested, last checked, file last modified,
latest year) and validation counts. Unknown filter values return `422` listing the valid ones; nothing is silently empty.

### Barb weekly viewing summary from S3

The Barb export `barb/raw/Weekly-Viewing-Summary-Report.csv` is imported with the **existing importer** (`services/tv/barb_weekly.py`); `services/ofcom/barb_s3.py`
adds verification, duplicate prevention and durable storage around it. Barb has no public API and its site is never scraped.

**What the file defines (verified, not assumed).** Read from the file and cross-checked against its own numbers on import:

| Item | Value in the file | How it is verified |
| --- | --- | --- |
| Measurement | Total Four Screen Viewing (As Viewed) | read from the title row |
| Period type | Four-week (28 days, Monday start) | column headings |
| Reach | thousands (000s) and % | units row; reach % = reach / universe on all 304 rows (largest difference 0.006 points) |
| Universe | 63,231,000 ("UK TV & Broadband Households") | `Reporting Universe` row |
| Share | % of total TV viewing time | channel minutes / `Total TV` minutes on 300 rows (largest difference 0.009 points) |
| Minutes | average daily minutes **per person**, MM:SS | follows from the share check (per-viewer minutes would not reproduce the shares) |

The file states **no reporting dates**, and the S3 upload time is not a reporting period, so the period start (a Monday) must be supplied; nothing is imported
without it. The universe is labelled "Households" but its size is a count of individuals, not households (UK households are roughly 28 million); it is recorded as
published and flagged in the inspection output.

```bash
python -m services.ofcom barb-inspect                              # verify units / universe / definitions, no import
python -m services.ofcom barb-import --period-start 2026-MM-DD     # import (a Monday). Refuses without dates
python -m services.ofcom barb-status                               # ledger and S3 object state
# or upload barb/raw/Weekly-Viewing-Summary-Report.period.json  ->  {"period_start": "YYYY-MM-DD"}  (written by a person)
```

- **No duplicates.** A ledger keyed by the file's SHA-256 (and the S3 ETag, so an unchanged object is not even downloaded) refuses a second import. A *different*
  file for an already-imported period is a `409 conflict` until `replace` is given, and the revision is recorded.
- **Comparable periods only.** Change is computed against the immediately preceding period of the same type, length, measurement basis and universe
  (`services/tv/change.py`). If that period was not imported, change is "unavailable", never zero and never taken from a different period.
- **Durable.** Each imported period is also written to `barb/processed/` in S3 and restored into SQLite on a cold start (Lambda's disk is ephemeral).
- **Never real-time.** Barb data is an imported historical reporting period; the API (`update_method: authorised_import`) and the dashboard say so.
- `/api/audience`, `/history`, `/viewing-hours` now default to the most recent imported period type (weekly or four-week) instead of always weekly.

`GET /api/v1/ingestion/s3/status` reports Barb and the five Ofcom datasets (state, S3 object time, imports, freshness; never the bucket name or credentials);
`POST /api/v1/ingestion/s3/barb/import?period_start=&replace=` and `GET /api/v1/ingestion/s3/barb/inspect` are operator-only. The dashboard shows this under
**Ofcom Analytics → S3 ingestion**.

**Bucket privacy** (checked 20 December 2026): all four S3 Block Public Access settings on, no bucket policy, ACL owner only, default encryption AES-256.
The Lambda role can read the whole bucket but write only `processed/ofcom/` and `barb/processed/`; the raw files cannot be overwritten by the function.

### Dashboard

**Ofcom Analytics** (`#/ofcom`, under Analytics) is a responsive React page built with Shadcn UI, Tailwind CSS and ReUI components: Overview, TV, Radio,
Public service broadcasters, Telecoms and Datasets and schema. Each tab shows the source attribution, reporting period and freshness above its charts.

## Application endpoints

These paths were checked against `services/ingestion/main.py` and `dashboard/app.py`.

| Method and path | Purpose | Success | Errors |
| --- | --- | --- | --- |
| `GET /` | Service information, version and docs link | `200` with `application`, `status`, `version` (`0.1.0`) and `documentation` | – |
| `GET /healthz` | Liveness check, used by Compose health checks | `200 {"status": "ok"}` | – |
| `POST /v1/events` | Ingest one `ViewingEvent` | `202 {"event_id": "...", "status": "accepted"}` | `422` invalid contract; `503` publisher unavailable |
| `GET /docs` | Swagger UI (FastAPI default) | `200` | – |
| `GET /redoc` | ReDoc (FastAPI default) | `200` | – |
| `GET /openapi.json` | OpenAPI schema (FastAPI default) | `200` | – |

| How it runs | API base URL | Dashboard |
| --- | --- | --- |
| `make run` | `http://127.0.0.1:8000` | – |
| `make demo` | `http://127.0.0.1:8765` (temporary) | – |
| Docker Compose | `http://127.0.0.1:8000`, mapped to container port 8080 | `http://127.0.0.1:8501` (health: `/_stcore/health`) |
| Streamlit locally | – | `http://127.0.0.1:8501` |
| Cloud Shell | Web Preview on port 8000 | Web Preview on port 8501 |
| Cloud Run (when deployed) | `terraform -chdir=infrastructure output -raw api_url` | Not deployed to the cloud |

Example request:

```bash
curl -i -X POST http://127.0.0.1:8000/v1/events \
  -H 'Content-Type: application/json' \
  -d '{"event_id":"6f1c2b0e-8f7a-4f55-9d0c-2f1d3c4b5a69","event_type":"playback_started",
       "viewer_id":"synthetic-1","programme_id":"show-1","device_type":"web",
       "region":"London","timestamp":"2026-01-01T20:00:00Z"}'
```

**Authenticated Cloud Run access:** the Terraform configuration never grants `allUsers`. Grant one principal `roles/run.invoker` through `invoker_member`, then send an identity token:

```bash
curl -H "Authorization: Bearer $(gcloud auth print-identity-token)" "$API_URL/healthz"
```

## Docker containerisation

### Images

| Image | Dockerfile | Base | Port | Runs as |
| --- | --- | --- | --- | --- |
| API (`media-platform`) | `Dockerfile` | `python:3.11-slim` | 8080 (`PORT`) | `appuser`, UID 10001 |
| Dashboard (`media-platform-dashboard`) | `Dockerfile.dashboard` | `python:3.12-slim` | 8501 | `appuser`, UID 10001 |

The API image installs the package with the `cloud` extra, so the same image runs locally with SQLite and on Cloud Run with Pub/Sub. `.dockerignore` keeps `.git`, virtual environments, `var/`, Terraform state and variables, and `.env` files out of the build context.

### Compose configuration

- `docker-compose.yml` defines the `api` service: SQLite backend, port `127.0.0.1:8000` mapped to `8080`, the named volume `events` at `/app/var` and a `/healthz` health check.
- `compose.dashboard.yml` is an overlay that adds the `dashboard` service. It shares the `events` volume, reaches the API at `http://api:8080` on the default Compose network and waits for the API to be healthy.
- Both ports bind to `127.0.0.1` only, so neither service is exposed on your network.

### Build and start

```bash
# API only
make docker-up    # or: docker compose up --build -d --wait

# API and dashboard
docker compose -f docker-compose.yml -f compose.dashboard.yml up --build -d --wait
```

### Generate and process events in containers

```bash
python3 event-generator/generate.py --count 100   # from the host, to 127.0.0.1:8000
make process-docker                               # runs the worker inside the api container
```

`make process` does not work here, because the containers keep their database in the `events` volume rather than in `var/events.db` on the host.

### Inspect, view logs and shut down

```bash
docker compose ps
docker compose logs -f api
docker compose -f docker-compose.yml -f compose.dashboard.yml logs -f dashboard
docker compose -f docker-compose.yml -f compose.dashboard.yml down   # keeps the data volume
docker compose -f docker-compose.yml -f compose.dashboard.yml down -v  # also deletes the database
```

Use `down -v` only when you intend to delete the local data.

### Troubleshooting containers

- **Unhealthy container:** run `docker compose ps` and `docker compose logs api`.
- **Port already in use:** see [Docker port conflicts](#docker-port-conflicts).
- **Images built on Apple silicon for Cloud Run:** build with `--platform linux/amd64`.

## GitHub Container Registry

The [Publish containers](.github/workflows/publish-containers.yml) workflow publishes both images to GHCR.

| Package | Source | Verified tags (16 December 2026) |
| --- | --- | --- |
| `ghcr.io/domwokorach/media-platform` | `Dockerfile` | `latest`, `sha-<full commit SHA>` |
| `ghcr.io/domwokorach/media-platform-dashboard` | `Dockerfile.dashboard` | `latest`, `sha-<full commit SHA>` |

- **Visibility:** both packages can be pulled anonymously, which was checked against the registry API. No login is needed to pull.
- **Publishing authentication:** the workflow uses the built-in `GITHUB_TOKEN` with `packages: write`. No personal access token is stored.
- **Triggers:** pushes to `master`, tags matching `v*` and manual runs.
- **Tags:** `sha-<commit>` (immutable, preferred), `latest` (the default branch only) and, for `v*` tags, `X.Y.Z` and `X.Y`. No semantic-version image tags exist yet, because the `v0.1.0` tag was created before the workflow.
- **Platform:** images are built on GitHub's Linux runners for `linux/amd64`.

```bash
docker pull ghcr.io/domwokorach/media-platform:latest
docker run --rm -p 127.0.0.1:8000:8080 ghcr.io/domwokorach/media-platform:latest
curl http://127.0.0.1:8000/healthz
```

Pin a `sha-...` tag or a digest when reproducibility matters. To push manually, authenticate with `echo "$GHCR_TOKEN" | docker login ghcr.io -u <github-user> --password-stdin`, using a token that has `write:packages`. Never commit that token.

## Google Cloud deployment

> **Current blocker:** billing is **not enabled** on the project `media-streaming-data-platform` (checked with `gcloud billing projects describe` on 16 December 2026). Nothing has been deployed. Every Google Cloud step below is unverified until billing is linked and the steps are run.

Cloud resources cost money. A budget alert only **notifies** you; it does **not** stop spending. Dataflow workers run continuously until you drain or cancel the job. Use a dedicated sandbox project and follow [the teardown runbook](docs/runbooks/teardown.md) when you are finished.

### Prerequisites

- A project (`media-streaming-data-platform`) linked to an open billing account. Linking requires `roles/billing.user` on the billing account and `roles/billing.projectManager` or owner on the project:
  ```bash
  gcloud billing accounts list
  gcloud billing projects link media-streaming-data-platform --billing-account=XXXXXX-XXXXXX-XXXXXX
  ```
- A deploying identity that can enable services, create service accounts and IAM bindings, and manage Pub/Sub, BigQuery, Cloud Storage, Artifact Registry, Cloud Run and Monitoring resources. Project owner is the simplest choice in a disposable sandbox; use narrower roles elsewhere.
- Terraform 1.6 or later, below 2.0 (`terraform version`), Docker and the Google Cloud CLI.

### 1. Authenticate and configure Terraform

Terraform uses Application Default Credentials (ADC). No service account key is needed.

```bash
export GCP_PROJECT=media-streaming-data-platform
export GCP_REGION=europe-west2
gcloud auth login
gcloud auth application-default login
gcloud auth application-default set-quota-project "$GCP_PROJECT"
gcloud config set project "$GCP_PROJECT"
cp infrastructure/terraform.tfvars.example infrastructure/terraform.tfvars
# Edit infrastructure/terraform.tfvars and set project_id = "media-streaming-data-platform"
```

### 2. Initialise, validate, plan and apply the foundation

```bash
terraform -chdir=infrastructure init
terraform -chdir=infrastructure fmt -check
terraform -chdir=infrastructure validate
terraform -chdir=infrastructure plan -out=foundation.tfplan
terraform -chdir=infrastructure apply foundation.tfplan
```

The first apply enables the required APIs and creates Artifact Registry, the service accounts, Pub/Sub, BigQuery, the staging bucket, IAM bindings, the alert policy and the dashboard. It does not create Cloud Run until an image exists. State is local and Git-ignored. Use a protected remote backend, such as a GCS bucket with versioning, for any shared environment. Plan files can contain sensitive values and are Git-ignored; delete them after use.

### 3. Publish the image to Artifact Registry and deploy Cloud Run

```bash
REGISTRY=$(terraform -chdir=infrastructure output -raw registry)
gcloud auth configure-docker "${REGISTRY%%/*}"
docker build --platform linux/amd64 -t "$REGISTRY/ingestion:$(git rev-parse --short HEAD)" .
docker push "$REGISTRY/ingestion:$(git rev-parse --short HEAD)"
```

Record the pushed digest in `infrastructure/terraform.tfvars`:

```hcl
container_image = "europe-west2-docker.pkg.dev/media-streaming-data-platform/media-platform/ingestion@sha256:..."
invoker_member  = "user:<your-google-account>"
```

```bash
terraform -chdir=infrastructure plan -out=run.tfplan
terraform -chdir=infrastructure apply run.tfplan
API_URL=$(terraform -chdir=infrastructure output -raw api_url)
```

Keep these values in the tfvars file. Otherwise later plans will propose removing Cloud Run. The [Publish cloud image](.github/workflows/cloud-image.yml) workflow can push instead, after Workload Identity Federation is set up (see [CI/CD](#cicd)).

### 4. Launch the Dataflow streaming job

Use a separate Python 3.11 environment for Beam. The submitting identity needs permission to create Dataflow jobs, access to the staging bucket and `iam.serviceAccounts.actAs` on the worker service account. The job assumes a usable default VPC network.

```bash
python3.11 -m venv .venv-beam
source .venv-beam/bin/activate
pip install -e . -r pipelines/requirements.txt
bash scripts/deploy-dataflow.sh
```

The script launches a continuously running job with 1–2 workers. Do not launch duplicate jobs on the same subscription. Confirm that the job is running in the Dataflow console before you send traffic.

### 5. Send events and build the BigQuery data products

```bash
ID_TOKEN=$(gcloud auth print-identity-token) python event-generator/generate.py --url "$API_URL" --count 100
bq --location="$GCP_REGION" query --use_legacy_sql=false \
  "SELECT COUNT(*) FROM \`$GCP_PROJECT.media_raw.viewing_events\`"

python3 -m venv .venv-dbt && source .venv-dbt/bin/activate
pip install -r data-products/requirements.txt
mkdir -p ~/.dbt && cp -n data-products/profiles.yml.example ~/.dbt/profiles.yml
(cd data-products && dbt build)
```

The dbt identity needs BigQuery job creation, read access to `media_raw` and write access to `media_analytics`.

### 6. Monitoring and logging

- **Cloud Monitoring:** Terraform creates the alert policy *Media platform: oldest unacknowledged event > 5m* and an operations dashboard. Set `notification_channels` in tfvars to receive alerts. See [monitoring/README.md](monitoring/README.md) and the [backlog runbook](docs/runbooks/backlog.md).
- **Cloud Logging:** Cloud Run request logs and Dataflow worker logs are collected by default. The API logs event IDs only, never payloads.

### 7. Tear down

Drain or cancel the Dataflow job first, then follow [docs/runbooks/teardown.md](docs/runbooks/teardown.md), which covers deletion protection, emptying buckets and datasets, and `terraform destroy`. Check the billing console afterwards.

## Testing and quality assurance

Results below were executed on 16 December 2026 with Python 3.12.3 on Linux, unless stated otherwise. See [docs/verification.md](docs/verification.md).

| Check | Command | Result |
| --- | --- | --- |
| Unit and in-process end-to-end tests | `python -m pytest` | 33 passed, 1 warning |
| Linting | `python -m ruff check .` | All checks passed |
| Formatting | `python -m ruff format --check .` | Not enforced: 12 existing files would be reformatted |
| Data product manifest | `make validate-products` | `product.yaml` valid |
| Local demo | `make demo` | 100 accepted, 100 processed, 0 rejected, 5 programmes reported |
| Terraform | `terraform fmt -check`, `init -backend=false`, `validate` | Valid (Terraform 1.12.2) |
| Compose files | `docker compose ... config --quiet` | Valid |
| CI on `master` | GitHub Actions | Passing; both images built and published to GHCR |

What the tests cover:

- **API (`tests/test_ingestion.py`):** the end-to-end local flow from API to inbox to worker; idempotent replay; five invalid-event cases (negative watch time, missing timezone, unknown event type, unsupported schema version, unexpected extra field), each returning `422`; publisher failure returning `503` without leaking internal error details; a corrupt inbox row routed to `rejected_events`.
- **Data product manifests (`tests/test_catalog.py`):** the repository `product.yaml` is valid; 18 invalid variations are rejected; personal data requires a `confidential` or `restricted` classification; the CLI exit codes and error messages.
- **Dashboard (`tests/test_dashboard.py`):** the dashboard never creates a missing database; aggregation and filters; API liveness failure handling.
- **Data quality:** the Pydantic contract at ingestion, the local worker's re-validation and the dbt tests (`not_null`, `unique`, `accepted_values`), which are configured but not run.

Not implemented or not measured: integration tests against real Pub/Sub, Dataflow or BigQuery; test coverage measurement; performance and load testing; dependency vulnerability scanning; dependency lock files (version ranges are bounded but not locked).

## CI/CD

| Workflow | Trigger | What it does | Status |
| --- | --- | --- | --- |
| [CI](.github/workflows/ci.yml) | Every push and pull request | Python 3.11: install, `ruff check`, `pytest`, the demo, `validate-products`, build both images. Terraform 1.10.5: `fmt -check`, `init -backend=false`, `validate` | Running and passing |
| [Publish containers](.github/workflows/publish-containers.yml) | Push to `master`, `v*` tags, manual | Build both images with Buildx and GHA cache, then push them to GHCR with SHA, `latest` and semantic-version tags | Running and passing |
| [Publish cloud image](.github/workflows/cloud-image.yml) | Manual only | Authenticate with Workload Identity Federation (OIDC, no keys), then push the API image to Artifact Registry | Configured; not run. Requires the `GCP_REGISTRY`, `GCP_WORKLOAD_IDENTITY_PROVIDER` and `GCP_DEPLOY_SERVICE_ACCOUNT` variables and a `sandbox` environment, none of which exist yet |

- **Release tagging:** releases are Git tags (`v0.1.0` is a GitHub pre-release). Pushing a new `v*` tag publishes matching image tags.
- **Deployment approval:** cloud deployment is deliberately manual through a reviewed `terraform plan`. The cloud image workflow is intended to run behind a protected `sandbox` environment with required reviewers.
- **Planned:** branch protection with required checks on `master` (not enabled today), automated `terraform plan` on pull requests and a gated apply.

## Engineering coverage summary

| Engineering capability | Implementation | Verification status | Repository evidence |
| --- | --- | --- | --- |
| Software engineering | Typed FastAPI service, Pydantic contract, publisher protocol, application factory | Implemented and verified | `services/ingestion/`, `tests/test_ingestion.py` |
| Platform engineering | Containerised services, shared contract, local and cloud paths, Make targets | Implemented and verified (local) | `Dockerfile*`, `docker-compose.yml`, `Makefile` |
| DevOps engineering | CI, image builds and GHCR publishing | Implemented and verified | `.github/workflows/`, Actions runs on `master` |
| Cloud engineering | Cloud Run, Pub/Sub, Dataflow, BigQuery, GCS and Artifact Registry in Terraform | Blocked (billing) | `infrastructure/main.tf` |
| Data engineering | Inbox and worker, Beam pipeline, dbt deduplication and daily model | Local implemented and verified; cloud configuration available | `pipelines/`, `data-products/` |
| Site reliability engineering | Health checks, backlog alert, dashboard, runbooks, proposed SLOs | Configuration available | `infrastructure/monitoring.tf`, `monitoring/`, `docs/runbooks/` |
| Infrastructure as code | Terraform with provider lock file, validated in CI | Implemented and verified (validate only); not applied | `infrastructure/`, `ci.yml` |
| Security and governance | Separate service accounts, scoped IAM, no public invoker, non-root images, OIDC, secret scanning | Implemented but not verified (cloud); verified (repository settings) | `infrastructure/main.tf`, [SECURITY.md](SECURITY.md) |
| Developer experience | One-command demo, Make targets, Compose, Cloud Shell support | Implemented and verified | `scripts/demo.sh`, `Makefile` |
| Testing and quality assurance | Pytest, Ruff and dbt tests | Implemented and verified (Pytest, Ruff); dbt configuration available | `tests/`, `pyproject.toml`, `data-products/models/sources.yml` |
| Self-service platform | `platform/v1` `DataProduct` manifest with schema validation in CI; provisioning from manifests is planned | Implemented and verified (validation only) | `catalog/`, `product.yaml`, `tests/test_catalog.py` |

## Troubleshooting

### Unsupported Python version

Symptom: `ERROR: Package 'media-streaming-data-platform' requires a different Python`. The project supports Python 3.11 to 3.13. Install 3.12, then recreate the environment: `rm -rf .venv && python3.12 -m venv .venv`.

### `ModuleNotFoundError: No module named 'services'`

Run commands from the repository root with the virtual environment active, after `pip install -e '.[dev]'`. Use `python -m uvicorn`, `python -m pipelines.local_worker` and `python -m streamlit` rather than calling scripts by path, because `python -m` puts the current directory on the import path.

### FastAPI root endpoint returns HTTP 404

Versions before the root endpoint was added returned `404` for `/`. Update to the current `master`. The API documentation is always at `/docs` and liveness at `/healthz`.

### Nested Git repositories

Symptom: `git status` in a parent folder shows the project as a single modified entry, or commits land in the wrong repository. Run `git rev-parse --show-toplevel` to see which repository you are in, and `git remote -v` to check where it pushes. Work only in the clone whose top level is the project root. Before removing an outer `.git` directory, confirm that it has no unpushed work (`git -C <outer> log --branches --not --remotes`).

### Missing Docker images and containers

`docker compose ps -a` lists containers and `docker images` lists images. Run `make docker-up` to rebuild, or pull the published images from [GHCR](#github-container-registry). Containers started with the dashboard overlay must be listed and stopped with the same `-f` flags.

### Docker port conflicts

Symptom: `Bind for 127.0.0.1:8000 failed: port is already allocated`. Find the process with `ss -ltnp | grep 8000` on Linux or `lsof -i :8000` on macOS, and stop it. A local `make run` and the Compose API both use port 8000, so run only one of them. Use `DEMO_PORT` to move the demo.

### `terraform: command not found`

Install Terraform 1.6 or later, below 2.0: `brew tap hashicorp/tap && brew install hashicorp/tap/terraform` on macOS, or the HashiCorp apt repository on Debian and Ubuntu. Confirm with `terraform version`.

### Cloud Shell Terraform placeholder

If `terraform` in Cloud Shell prints installation guidance instead of running, or reports an unexpected version, check `type -a terraform`. Download a supported release from HashiCorp into `~/bin`, which persists in Cloud Shell's home directory, and put it first on `PATH`.

### Terraform configuration files not found

Symptom: `Terraform initialized in an empty directory!` or `No configuration files`. The configuration lives in `infrastructure/`. Run from the repository root with `terraform -chdir=infrastructure ...`.

### GCP billing account not found

Symptoms include `Billing account for project ... is not found` or `billing must be enabled` errors from `terraform apply`. Check with `gcloud billing projects describe media-streaming-data-platform`. If `billingEnabled` is `False`, list accounts with `gcloud billing accounts list` and link an open one, as described in [Google Cloud deployment](#google-cloud-deployment). You need billing permissions on both the account and the project.

### GitHub release tag errors

- **`tag already exists`:** tags are immutable by convention, so create a new version such as `v0.1.1` rather than moving an existing tag.
- **The release cannot find the tag:** push the tag first (`git push origin v0.1.1`), then run `gh release create v0.1.1 --verify-tag`.
- Use annotated tags: `git tag -a v0.1.1 -m "v0.1.1"`.

### GitHub Container Registry publishing errors

- **`denied: permission_denied: write_package`:** the workflow needs `permissions: packages: write`. If the package was first created manually, grant this repository Actions access in the package settings.
- **`repository name must be lowercase`:** image names and owners must be lowercase.
- **`unauthorized` when pulling:** the package is private, or the tag does not exist. Check the tags under the repository's **Packages** section.

## Roadmap

| Release | Theme | Scope | Status |
| --- | --- | --- | --- |
| v0.1.0 | Local software implementation | API, contract, SQLite worker, generator, dashboard, tests, demo | Released (pre-release) |
| v0.2.0 | Docker containerisation | API and dashboard images, Compose, CI image builds, GHCR publishing | Done on `master`, not yet tagged |
| v0.3.0 | Cloud infrastructure | Link billing, apply Terraform, deploy Cloud Run behind IAM, remote state | Blocked by billing |
| v0.4.0 | Cloud data processing | Run Dataflow end to end, run dbt build, cloud integration tests | Planned |
| v0.5.0 | Observability and reliability | Latency and error alerts, SLO burn-rate alerts, synthetic heartbeat, load test | Planned |
| v0.6.0 | Self-service platform capabilities | `DataProduct` manifest schema and CI validation (done); generate Terraform and IAM from manifests; templates for new event types | In progress |
| v1.0.0 | Stable portfolio release | Branch protection, supply chain controls, verified cloud run, complete docs | Planned |

## Documentation

- [ARCHITECTURE.md](ARCHITECTURE.md): system architecture and design trade-offs
- [SECURITY.md](SECURITY.md): security policy, controls and threat model
- [LICENSE](LICENSE) (canonical) and [LICENSE.md](LICENSE.md)
- Architecture decision records: [0001 managed services](docs/adr/0001-managed-services.md), [0002 at-least-once delivery](docs/adr/0002-at-least-once.md)
- Operational runbooks: [Pub/Sub backlog](docs/runbooks/backlog.md), [teardown](docs/runbooks/teardown.md)
- Deployment documentation: [Google Cloud deployment](#google-cloud-deployment) and [docs/deployment.md](docs/deployment.md)
- [Verification record](docs/verification.md)
- UK TV and streaming: [API reference](docs/uk-tv-api.md) and [deployment guide](docs/deployment.md)
- [CHANGELOG](CHANGELOG.md), [design system](docs/design-system.md) (logo, colour and icon usage) and [UI components](docs/ui-components.md)
- [Observability and SLOs](monitoring/README.md) and the [dashboard guide](dashboard/README.md)

## Licence

Released under the [MIT License](LICENSE). Third-party dependencies, including FastAPI, Pydantic, Streamlit, Apache Beam and dbt, are installed from PyPI under their own licences and are not redistributed in this repository. Published container images include those packages and the Debian-based `python` base image, each under its own licence. No broadcaster data or branding is included.

## Maintainer

Maintained by Dominic Olanya ([@domwokorach](https://github.com/domwokorach)). Use [GitHub Issues](https://github.com/domwokorach/media-streaming-data-platform/issues) for bugs and questions. Report security issues as described in [SECURITY.md](SECURITY.md), not in public issues.
