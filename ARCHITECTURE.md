# Architecture

This document describes the architecture of the Media Streaming Data Platform for engineering review. It separates what is **implemented and verified**, what is **configured but not deployed** and what is **proposed**. As of 16 December 2026, no Google Cloud resources have been deployed, because billing is not enabled on the project `media-streaming-data-platform`. See [Known limitations](#known-limitations).

Related documents: [README.md](README.md), [SECURITY.md](SECURITY.md), [ADR 0001](docs/adr/0001-managed-services.md), [ADR 0002](docs/adr/0002-at-least-once.md), [runbooks](docs/runbooks/) and the [verification record](docs/verification.md).

## Contents

1. [Architecture overview](#architecture-overview)
2. [System context](#system-context)
3. [Container architecture](#container-architecture)
4. [Google Cloud architecture](#google-cloud-architecture)
5. [Data flow architecture](#data-flow-architecture)
6. [Data architecture](#data-architecture)
7. [Infrastructure architecture](#infrastructure-architecture)
8. [CI/CD architecture](#cicd-architecture)
9. [Ofcom data pipeline (Amazon S3)](#ofcom-data-pipeline-amazon-s3)
10. [Security architecture](#security-architecture)
11. [Reliability and scalability](#reliability-and-scalability)
12. [Observability architecture](#observability-architecture)
13. [Architecture decisions](#architecture-decisions)
14. [Known limitations](#known-limitations)

## Architecture overview

### Business context

Streaming services emit playback, error and advertisement events from many devices. Analysts need daily programme-level aggregates they can trust. Operators need to know when the pipeline falls behind. This platform demonstrates that flow end to end with synthetic data: a local path that runs at no cost and a Google Cloud path described in Terraform.

### Functional requirements

| ID | Requirement | Implementation |
| --- | --- | --- |
| F1 | Accept viewing events over HTTP | `POST /v1/events` in `services/ingestion/main.py` |
| F2 | Reject events that break the contract | Pydantic `ViewingEvent` with `extra="forbid"`; `422` responses |
| F3 | Acknowledge only after a durable write or publish | `202` is returned after `publish()` succeeds; otherwise `503` |
| F4 | Process events into analytical tables | `pipelines/local_worker.py` (local); `pipelines/streaming.py` (cloud) |
| F5 | Tolerate duplicate submissions | Event ID primary keys locally; `id_label` and a dbt deduplication view in the cloud |
| F6 | Publish daily programme metrics | `scripts/analytics.py`, the dashboard and the dbt model `daily_viewership` |
| F7 | Keep invalid data separate and sanitised | `rejected_events` table; `rejected-events` Pub/Sub topic with reasons only |

### Non-functional requirements

| Quality | Target | Status |
| --- | --- | --- |
| Reproducibility | Local demo runs with Python alone and no cloud account | Verified |
| Security | No public cloud endpoint, no long-lived keys, least-privilege service accounts | Configured |
| Cost control | Scale-to-zero API; bounded Dataflow workers; retention limits on all stores | Configured |
| Availability | 99.9% ingestion availability (proposed SLO) | Not measured |
| Freshness | 99% of events in the warehouse within 5 minutes (proposed SLO) | Not measured |
| Operability | Alerting on backlog age; runbooks for backlog and teardown | Configured |

### Architectural objectives and design principles

- **Principle of least astonishment:** one event contract is shared by the API, local worker and Beam job. Environment variables select behaviour, and the defaults are safe (SQLite, loopback binding).
- **KISS:** a single FastAPI service, a single-file worker and views rather than incremental tables. There is no orchestration layer where none is needed.
- **Separation of concerns:** contract (`contracts.py`), transport (`store.py`), HTTP (`main.py`), processing (`pipelines/`), presentation (`dashboard/`) and infrastructure (`infrastructure/`).
- **Loose coupling:** the API depends on a `Publisher` protocol, not on SQLite or Pub/Sub. Pub/Sub decouples producers from consumers in the cloud.
- **High cohesion:** each module has one reason to change, for example the contract changing only with a schema version.
- **Secure by default:** loopback-only local ports, no `allUsers` Cloud Run access, non-root containers and sanitised rejects.
- **Infrastructure as code:** every cloud resource and IAM binding is in Terraform; nothing is created by hand.
- **Operational ownership:** an alert links directly to a runbook, and teardown is documented as a first-class procedure.

### Engineering constraints and assumptions

- A single engineer maintains a portfolio budget; Dataflow is optional because workers incur continuous cost.
- Region `europe-west2` (London) is used for all regional resources.
- Terraform state is local for a single-user sandbox.
- Events are synthetic; `viewer_id` values are generated labels (`synthetic-N`), not personal data.
- Clients retry with the same `event_id`; conflicting payloads for one ID are invalid by contract.
- The default VPC is acceptable for Dataflow in the sandbox.

## System context

```mermaid
flowchart TB
  clients["Synthetic streaming clients<br/>(event-generator)"]
  analysts["Data analysts and data scientists"]
  dataeng["Data engineers"]
  plateng["Platform engineers"]
  platform["Media Streaming Data Platform<br/>(ingestion, processing, data products, dashboard)"]
  gcp["Google Cloud managed services<br/>Cloud Run, Pub/Sub, Dataflow, BigQuery, Cloud Storage, Monitoring"]
  github["GitHub<br/>Actions, Container Registry"]

  clients -->|"POST /v1/events (HTTPS in cloud)"| platform
  analysts -->|"Query data products, use dashboard"| platform
  dataeng -->|"Maintain contract, pipelines, dbt models"| platform
  plateng -->|"Terraform, CI/CD, monitoring, runbooks"| platform
  platform -->|"Runs on (configured, not deployed)"| gcp
  platform -->|"Source, CI and images"| github
```

*Diagram description:* synthetic clients send events to the platform. Analysts and data scientists consume its data products and dashboard, data engineers maintain the contract and models, and platform engineers operate its infrastructure and delivery. The platform depends on Google Cloud managed services and on GitHub for source control, CI and image hosting.

## Container architecture

This is the local runtime, which is implemented and verified.

```mermaid
flowchart LR
  subgraph host["Developer host or Cloud Shell"]
    gen["Python event generator<br/>event-generator/generate.py"]
    subgraph compose["Docker Compose project (default network)"]
      api["api container<br/>FastAPI + Uvicorn :8080<br/>image: Dockerfile"]
      dash["dashboard container<br/>Streamlit :8501<br/>image: Dockerfile.dashboard"]
      vol[("named volume: events<br/>/app/var/events.db")]
    end
  end
  gen -->|"HTTP 127.0.0.1:8000 → :8080"| api
  api -->|"inbox writes"| vol
  worker["Local processing worker<br/>docker compose exec api python -m pipelines.local_worker"] -->|"drain inbox, write viewing_events"| vol
  dash -->|"read-only SQLite (mode=ro)"| vol
  dash -->|"GET /healthz via http://api:8080"| api
  user["Browser"] -->|"127.0.0.1:8501"| dash
```

*Diagram description:* the generator on the host posts to the API container through a loopback-only port. The API writes to a SQLite inbox on a named volume. The worker runs as a one-off process inside the API container and moves validated events into analytical tables. The dashboard container mounts the same volume read-only at the query level and checks API liveness over the Compose network.

| Component | Runtime | State | Notes |
| --- | --- | --- | --- |
| FastAPI backend | `api` container, or `make run` on the host | Writes `inbox` | `EVENT_BACKEND=sqlite`; health check `/healthz` |
| Streamlit frontend | `dashboard` container, or `streamlit` on the host | Read-only | Opens SQLite with `mode=ro`; never creates the database |
| Event generator | Host Python process | None | Fixed random seed for the event shape; new UUIDs every run |
| Local worker | One-shot process | Moves `inbox` to `viewing_events` or `rejected_events` | `BEGIN IMMEDIATE` transaction; up to 1,000 events per run |
| SQLite | File in `var/` or the `events` volume | WAL mode | Single-node convenience, not a cloud emulator |

## Frontend architecture

A React app shell (`frontend/`, built to `dashboard/web/react`) is the default page at `/`. It owns routing (hash routes, unchanged URLs), navigation, header, theme and reporting period; each page is a lazy chunk that calls only the existing same-origin REST API through a typed, cancellable, cached client. Pages not yet migrated render from the original dashboard in a same-origin frame (`/?legacy=1&embed=1`), which also keeps their API-key handling and access checks. Tailwind maps semantic colours onto the existing design tokens, so both UIs share one palette and both themes. Secrets and BigQuery credentials stay on the server; the bundle contains none. FastAPI serves the committed build through the existing `/assets` mount, so Vercel and Docker need no Node build. Details: [docs/FRONTEND.md](docs/FRONTEND.md).

## TVmaze catalogue layer

`services/tv/catalogue.py` is an allow-listed adapter over the TVmaze API (cache, stale fallback, embedding, sanitising, persistence); `catalogue_store.py` normalises and upserts entities; `sync.py` runs incremental `/updates`, resumable index ingestion, schedule coverage and backfill; `migrations.py` applies additive, versioned SQLite migrations; `tvmaze_api.py` exposes it under `/api/v1/tvmaze`. Details, data dictionary and sync rules: [docs/TVMAZE.md](docs/TVMAZE.md).

## Google Cloud architecture

All resources below are **configured in Terraform and validated, but not deployed**.

```mermaid
flowchart LR
  client["Authorised client<br/>(identity token)"] -->|HTTPS| run["Cloud Run: media-ingestion<br/>0–5 instances, 1 vCPU, 512 MiB<br/>SA: media-ingestion"]
  ar["Artifact Registry<br/>media-platform (Docker)"] -. image .-> run
  run -->|"publish (roles/pubsub.publisher on topic)"| topic["Pub/Sub topic<br/>viewing-events"]
  topic --> sub["Subscription<br/>viewing-events-processing<br/>7-day retention, 60 s ack"]
  sub -->|"roles/pubsub.subscriber"| df["Dataflow (Apache Beam)<br/>1–2 workers, Streaming Engine<br/>SA: media-dataflow"]
  df -->|"streaming inserts (dataEditor on media_raw)"| bq[("BigQuery media_raw.viewing_events<br/>daily partitions, 30-day expiry<br/>clustered by programme_id, event_type")]
  df -->|"sanitised reasons"| rej["Pub/Sub topic rejected-events<br/>→ rejected-events-review"]
  df -. staging .-> gcs[("Cloud Storage<br/>PROJECT-media-stage<br/>private, 14-day lifecycle")]
  bq --> dbt["dbt views in media_analytics<br/>stg_viewing_events, daily_viewership"]
  sub -. metrics .-> mon["Cloud Monitoring<br/>backlog alert, dashboard"]
  run -. logs .-> log["Cloud Logging"]
  df -. logs .-> log
  tf["Terraform"] -. provisions .-> run
  tf -.-> topic
  tf -.-> sub
  tf -.-> bq
  tf -.-> gcs
  tf -.-> ar
  tf -.-> mon
```

*Diagram description:* an authorised client calls Cloud Run with an identity token. Cloud Run publishes to the `viewing-events` topic. Dataflow consumes the subscription, writes valid rows to a partitioned BigQuery table and publishes sanitised rejects to a separate topic, using a private bucket for staging. dbt builds analytical views. Cloud Monitoring and Cloud Logging observe the services, and Terraform provisions all of it.

| Resource | Terraform address | Status |
| --- | --- | --- |
| 11 Google APIs | `google_project_service.api` | Configured; local state contains API-enablement entries only |
| Artifact Registry `media-platform` | `google_artifact_registry_repository.images` | Configured |
| Service accounts `media-ingestion`, `media-dataflow` | `google_service_account.*` | Configured |
| Pub/Sub topics and subscriptions | `google_pubsub_topic.*`, `google_pubsub_subscription.*` | Configured |
| BigQuery `media_raw`, `media_analytics`, `viewing_events` | `google_bigquery_*` | Configured |
| Staging bucket | `google_storage_bucket.staging` | Configured |
| Cloud Run `media-ingestion` | `google_cloud_run_v2_service.ingestion` (only when `container_image` is set) | Configured |
| Alert policy and dashboard | `google_monitoring_*` in `monitoring.tf` | Configured |
| Dataflow job | Launched by `scripts/deploy-dataflow.sh`, not by Terraform | Configured; not run |
| dbt views | `dbt build` in `data-products/` | Configured; not run |

## Data flow architecture

### Stages

1. **Generation:** `event-generator/generate.py` builds events with a fresh UUID `event_id`, a UTC timestamp and synthetic dimension values.
2. **Ingestion:** `POST /v1/events`; FastAPI parses the JSON body into `ViewingEvent`.
3. **Schema validation:** unknown fields, naive timestamps, unsupported enumerations, out-of-range `watch_seconds` and an unsupported `schema_version` all produce `422`. Nothing is stored.
4. **Publication:** the configured `Publisher` writes the event. SQLite uses `INSERT OR IGNORE` into `inbox`; Pub/Sub publishes the JSON with an `event_id` attribute and waits up to 10 seconds for the acknowledgement. The API returns `202` only after this succeeds, and `503` otherwise.
5. **Consumption:** the local worker drains the inbox in one transaction. Beam reads the subscription with `id_label="event_id"`.
6. **Transformation and re-validation:** both consumers re-validate against the same contract and normalise to JSON-compatible types.
7. **Duplicate detection:** local primary keys on `inbox` and `viewing_events`; in the cloud, Pub/Sub ID-based deduplication in Dataflow plus the dbt `row_number()` view.
8. **Rejected events:** local rows go to `rejected_events(event_id, reason)`. Cloud rejects publish `{"reason": ...}` only, for both contract failures and permanent BigQuery insert failures. Raw payloads are never kept.
9. **Raw storage:** SQLite `viewing_events`, or BigQuery `media_raw.viewing_events`, append-only.
10. **Curated data products:** the local report and dashboard aggregates; `media_analytics.daily_viewership` in BigQuery.
11. **Analytical consumption:** the Streamlit dashboard, the `make analytics` report and BigQuery SQL.

### Local processing sequence (verified)

```mermaid
sequenceDiagram
  autonumber
  participant G as Event generator
  participant A as FastAPI API
  participant I as SQLite inbox
  participant W as Local worker
  participant V as viewing_events / rejected_events
  participant D as Streamlit dashboard
  G->>A: POST /v1/events (JSON)
  A->>A: Validate ViewingEvent
  alt invalid contract
    A-->>G: 422 Unprocessable Entity
  else valid
    A->>I: INSERT OR IGNORE (event_id, payload)
    alt write fails
      A-->>G: 503 publication unavailable
    else stored
      A-->>G: 202 accepted
    end
  end
  W->>I: BEGIN IMMEDIATE, SELECT up to 1,000
  W->>W: Re-validate, check event_id matches
  W->>V: INSERT OR IGNORE valid rows / rejected reasons
  W->>I: DELETE drained rows, COMMIT
  D->>V: Read-only aggregate queries
```

### Cloud processing sequence (configured, not deployed)

```mermaid
sequenceDiagram
  autonumber
  participant C as Authorised client
  participant R as Cloud Run API
  participant P as Pub/Sub viewing-events
  participant F as Dataflow (Beam)
  participant B as BigQuery media_raw
  participant X as Pub/Sub rejected-events
  participant T as dbt (media_analytics)
  C->>R: POST /v1/events with identity token
  R->>R: IAM check (run.invoker), validate contract
  R->>P: publish(payload, event_id attribute)
  P-->>R: message ID (within 10 s)
  R-->>C: 202 accepted
  P->>F: Deliver (at least once)
  F->>F: Deduplicate on event_id attribute, re-validate
  alt valid
    F->>B: Streaming insert (retry transient errors)
    opt permanent insert failure
      F->>X: Reason only: bigquery insert failed
    end
  else invalid
    F->>X: Reason only: invalid contract
  end
  T->>B: dbt build: deduplicate, aggregate, test
```

## Data architecture

### Event schema and data contract (`schema_version` 1)

| Field | Type | Constraint |
| --- | --- | --- |
| `schema_version` | integer | Literal `1`; default `1` |
| `event_id` | UUID | Required; immutable; reuse it on retry |
| `event_type` | enumeration | `playback_started`, `playback_ended`, `playback_error`, `ad_impression` |
| `viewer_id` | string | 1–100 characters; synthetic label |
| `programme_id` | string | 1–100 characters |
| `device_type` | enumeration | `smart_tv`, `mobile`, `web`, `tablet` |
| `region` | string | 1–100 characters |
| `timestamp` | datetime | Must include a timezone; normalised to UTC |
| `watch_seconds` | integer | 0–86,400; default 0 |

Unknown fields are rejected. The contract is defined once, in `services/ingestion/contracts.py`, and is imported by the API, the local worker and the Beam job. BigQuery's schema in `infrastructure/main.tf` mirrors it, with every column `REQUIRED`.

### Data models and data products

| Model | Grain | Location | Status |
| --- | --- | --- | --- |
| `inbox` | One row per accepted event ID | SQLite | Verified |
| `viewing_events` | One row per event | SQLite; BigQuery `media_raw` | Verified locally; configured in the cloud |
| `rejected_events` | One row per rejected event ID (reason only) | SQLite; Pub/Sub `rejected-events` in the cloud | Verified locally |
| `stg_viewing_events` | Deduplicated events | dbt view in `media_analytics` | Configured |
| `daily_viewership` | Date × programme: unique viewers, starts, watch seconds, errors, ad impressions | dbt view | Configured |

"Unique viewers" means distinct synthetic IDs with a `playback_started` event. It is not concurrent viewers or reach.

### Schema evolution

New versions should add a new `schema_version` literal and keep accepting earlier versions until producers migrate. Breaking changes require a new BigQuery column strategy. The raw table uses `CREATE_NEVER`, so its schema is changed in Terraform first. Schema evolution is a documented approach; it is not yet exercised by a second version.

### Lineage, quality, freshness and retention

- **Lineage:** generator → API → inbox or topic → worker or Dataflow → raw table → `stg_viewing_events` → `daily_viewership`. dbt records model lineage through `source()` and `ref()`.
- **Quality:** the contract is checked at ingestion and again at consumption. dbt tests check `not_null` and `unique` on `event_id`, `accepted_values` on `event_type` and `not_null` on daily keys.
- **Freshness:** not measured. The Pub/Sub oldest-unacknowledged-message age acts as a proxy. True freshness needs a warehouse arrival timestamp, which is planned.
- **Retention:** Pub/Sub 7 days; BigQuery raw partitions 30 days; staging objects 14 days; local SQLite until deleted.

### Idempotency, deduplication and delivery semantics

- Delivery is **at least once** end to end. Exactly-once delivery is **not** claimed (see [ADR 0002](docs/adr/0002-at-least-once.md)).
- The API is idempotent on `event_id` locally (`INSERT OR IGNORE`). In Pub/Sub mode a retry publishes a second message, which downstream deduplication removes.
- Dataflow's `id_label` deduplication is best effort within its deduplication window. The dbt view is the authoritative deduplication, and the raw table may contain duplicates.
- A timeout during publication leaves the outcome uncertain. Clients should retry with the same `event_id`.
- Local and cloud handling of conflicting payloads for the same ID can differ: locally the first write wins, while dbt picks the row deterministically by timestamp and content.

## Infrastructure architecture

### Terraform layout

| File | Contents |
| --- | --- |
| `versions.tf` | Terraform `>= 1.6, < 2.0`; provider `hashicorp/google ~> 6.0`; provider configuration |
| `variables.tf` | `project_id`, `region` (default `europe-west2`), `container_image`, `invoker_member` (validated: no public principals), `notification_channels` |
| `main.tf` | APIs, Artifact Registry, service accounts, Pub/Sub, BigQuery, staging bucket, IAM, Cloud Run |
| `monitoring.tf` | Backlog-age alert policy and operations dashboard |
| `outputs.tf` | `api_url`, `registry`, `subscription`, `rejected_topic`, `worker_service_account`, `staging_bucket`, `raw_table` |
| `.terraform.lock.hcl` | Committed provider lock file |
| `terraform.tfvars.example` | Template; the real `terraform.tfvars` is Git-ignored |

There are no modules yet; the configuration is a single root module sized for one environment.

### Environment configuration and state

- One sandbox environment, configured through `terraform.tfvars`.
- State is **local** (`infrastructure/terraform.tfstate`, Git-ignored). A remote GCS backend with versioning and locking is recommended before collaboration.
- `google_project_service` uses `disable_on_destroy = false`, so APIs remain enabled after a destroy.

### Resource dependencies and lifecycle

1. APIs are enabled first; every resource depends on `google_project_service.api`.
2. Service accounts, topics, datasets and the bucket are created next, then their IAM bindings.
3. Cloud Run is created only when `container_image` is set, and the invoker binding only when `invoker_member` is also set.
4. The Dataflow job is launched outside Terraform and must be drained before teardown.
5. `deletion_protection = true` on the raw table and `force_destroy = false` on the bucket prevent accidental data loss. Teardown deliberately disables them (see [teardown](docs/runbooks/teardown.md)).

### Container image management

- **GHCR:** the CI-built API and dashboard images (`latest`, `sha-<commit>`, plus version tags on `v*`). Verified.
- **Artifact Registry:** the image that Cloud Run runs, either pushed manually or by the OIDC workflow. Deploy by digest, not by a mutable tag. Configured.

### Service accounts and IAM boundaries

| Principal | Role | Scope |
| --- | --- | --- |
| `media-ingestion` (Cloud Run runtime) | `roles/pubsub.publisher` | Topic `viewing-events` only |
| `media-dataflow` (worker) | `roles/pubsub.subscriber` | Subscription `viewing-events-processing` only |
| `media-dataflow` | `roles/pubsub.publisher` | Topic `rejected-events` only |
| `media-dataflow` | `roles/bigquery.dataEditor` | Dataset `media_raw` only |
| `media-dataflow` | `roles/storage.objectAdmin` | Staging bucket only |
| `media-dataflow` | `roles/dataflow.worker` | Project (required by Dataflow) |
| `invoker_member` (one user, group or service account) | `roles/run.invoker` | Service `media-ingestion` only |

## CI/CD architecture

```mermaid
flowchart LR
  src["Source code"] --> gh["GitHub<br/>push / pull request"]
  gh --> ci["CI validation<br/>Ruff lint"]
  ci --> tests["Automated tests<br/>Pytest + demo"]
  tests --> build["Docker build<br/>API + dashboard"]
  build --> tfv["Terraform fmt + validate"]
  gh -->|"push to master or v* tag"| pub["Publish containers<br/>Buildx"]
  pub --> ghcr["GHCR<br/>media-platform, media-platform-dashboard"]
  gh -.->|"manual dispatch"| oidc["Publish cloud image<br/>OIDC / Workload Identity Federation"]
  oidc -.-> ar["Artifact Registry"]
  ar -.-> approve["Deployment approval<br/>reviewed terraform plan"]
  approve -.-> deploy["Cloud deployment<br/>terraform apply → Cloud Run"]

  classDef done fill:#d4edda,stroke:#2e7d32,color:#1b1b1b;
  classDef future fill:#f3f3f3,stroke:#9e9e9e,stroke-dasharray:4 3,color:#1b1b1b;
  class src,gh,ci,tests,build,tfv,pub,ghcr done;
  class oidc,ar,approve,deploy future;
```

*Diagram description:* solid green stages are implemented and running on GitHub Actions: lint, tests, the demo, both Docker builds and Terraform validation on every push and pull request, and GHCR publishing from `master` and version tags. Dashed grey stages are configured or manual: the OIDC push to Artifact Registry, a reviewed `terraform plan` and a manual `terraform apply` to deploy Cloud Run.

| Stage | Implementation | Status |
| --- | --- | --- |
| Validation and tests | `ci.yml` job `python` (Python 3.11) | Running |
| Docker build | `ci.yml` builds both images | Running |
| Infrastructure validation | `ci.yml` job `terraform` (Terraform 1.10.5) | Running |
| Container registry | `publish-containers.yml` to GHCR | Running |
| Artifact Registry push | `cloud-image.yml`, manual, `sandbox` environment | Configured; prerequisites missing |
| Deployment approval | Manual review of `terraform plan` output | Manual process |
| Cloud deployment | Manual `terraform apply` | Not automated (deliberate) |

## Dashboard UI architecture

```mermaid
flowchart LR
  subgraph Browser
    TI[theme-init.js<br/>sets theme before paint] --> SH[ui-shell.js<br/>AppShell · Sidebar · MobileNav · GlobalSearch · Auth]
    SH --> APP[app.js<br/>routing · filters · views]
    APP --> CMP[components.js + ui-extra.js<br/>33 components, SVG charts]
    APP --> PV[views-platform.js<br/>news · catalogue · pipelines · infrastructure]
    TOK[tokens.css semantic tokens] --> SHC[shell.css layout 4/8/12 col] --> CMP
  end
  APP -- fetch /api/v1 --> API[FastAPI<br/>services/tv/api.py]
  API --> NEWS[NewsService<br/>BBC · Sky · C4 RSS, text only, cached]
  API --> PLAT[platform.py<br/>broadcasters · catalogue · deployments]
  CMP -. img .-> BF[(cdn.brandfetch.io<br/>only if enabled)]
```

Decision: the SPA stays framework-free (no build step, strict CSP, nothing to break on Vercel); Streamlit remains the separate internal dashboard.
Role gating is server-side (`/platform/infrastructure` admin, `/platform/deployments` operator); the browser only hides what it can't fetch.

## Data provider and YouTube architecture

```mermaid
flowchart LR
  subgraph Server
    BG[Background poller<br/>local / Cloud Run] --> YT
    READ[GET /analytics/youtube/live<br/>polls on read when serverless] --> YT
    YT[YouTubeLive<br/>discover · poll · roll-up · quota guard] --> DB[(SQLite / BigQuery<br/>youtube_streams · samples · daily)]
    YT --> BOOK[ProviderBook<br/>11 states + messages]
    ONS[ONS loader<br/>background, on first need] --> BOOK
    TVM[TVmaze pipeline] --> BOOK
  end
  YT -- key stays here --> API[(YouTube Data API v3)]
  BOOK --> PROV[GET /providers]
  DB --> LIVE[GET /analytics/youtube/live and /history]
  PROV --> UI[Dashboard: header · overview · health · YouTube Live]
  LIVE --> UI
```

Discovery cost is bounded: viewer polling is one 1-unit `videos.list` call per interval for all tracked streams; new streams are found through each channel's
uploads playlist every 5 minutes and, less often, through `search.list` (100 units) for long-running 24/7 streams. Daily roll-ups (peak, mean, samples) feed
the week/month/quarter/year charts so raw samples can be pruned (default 35 days) without losing history.

## UK TV and streaming architecture

```mermaid
flowchart TB
  subgraph Sources
    TVM[TVmaze REST API]
    AUD[Planned audience providers<br/>BARB · YouTube · Netflix Top 10<br/>disabled, unimplemented]
  end
  subgraph App[FastAPI app - services/ingestion/main.py]
    MW[Middleware: rate limit · security headers · request id · CORS]
    R[Router /api/v1 - services/tv/api.py]
    SVC[TVService: read-through refresh · TTL cache · stale fallback]
    PIPE[Pipeline: Pydantic validate · transform · dedupe · incremental]
    CL[TVmazeClient: throttle · exponential backoff · Retry-After]
  end
  TVM --> CL --> PIPE --> ST[(SQLite store)]
  PIPE -.optional.-> BQ[(BigQuery tv dataset)]
  R --> SVC --> ST
  SVC --> CL
  MW --> R
  UI[Dashboard SPA /assets] --> R
  SCH[Cron / Actions / Cloud Scheduler] -->|key or cron secret| R
  AUD -.-> SVC
```

Key decisions:

* **Serverless-safe ingestion.** No background threads. Refresh runs (a) when triggered by an external scheduler through an
  authenticated endpoint or the CLI (`python -m services.tv.cli refresh`, used by the Cloud Run Job) and (b) lazily on read when
  data is older than the refresh interval, with a retry cooldown so a failing upstream is not hammered.
* **Resilience.** Retries on network errors, HTTP 429 (honouring `Retry-After`) and 5xx with capped exponential backoff and jitter; an
  outgoing token-bucket style throttle keeps requests within TVmaze limits; on total failure the last stored data keeps being served and
  the run is recorded as `failed` with `served_from_cache`.
* **Idempotency and de-duplication.** `programme_id` / `episode_id` are primary keys and every write is an upsert; duplicates inside a
  fetch are counted and skipped; BigQuery views keep the newest row per id.
* **Time.** Ingestion and broadcast instants are stored in UTC; `broadcast_date` / `broadcast_time` are pre-converted to `APP_TIMEZONE`
  (Europe/London, DST-aware) so range filters match what viewers see.
* **Honest data model.** Missing fields stay `NULL`. Ratings (community score) and audience viewing figures are different datasets; the
  audience provider registry labels source, measurement type, refresh frequency, classification and licence for each.
* **Frontend.** A dependency-free SPA (`dashboard/web`) renders only through DOM text nodes, so upstream text cannot inject markup; the CSP
  forbids inline scripts and restricts images to `static.tvmaze.com`.

### Analytics layer

```mermaid
flowchart LR
  subgraph Sources
    TVM[TVmaze schedule]:::live
    ONS[ONS population + boundaries]:::official
    NFX[Netflix Top 10 TSV]:::rank
    YT[YouTube Data API]:::rank
    BARB[BARB CSV import / licensed adapter]:::off
    DEMO[Demo generator]:::demo
  end
  TVM --> ST[(tv_episodes / tv_programmes)]
  ONS --> POP[(population)]
  NFX --> RK[(streaming_rankings)]
  YT --> OBS[(audience_observations)]
  BARB --> OBS
  ST --> AN[Analytics: periods · aggregation rules · provenance]
  POP --> AN
  RK --> AN
  OBS --> AN
  DEMO -.explicit, labelled.-> AN
  AN --> API[/api/v1/analytics/*/]
  API --> UI[Dashboard components]
  classDef live fill:#1d5fd6,color:#fff
  classDef official fill:#188038,color:#fff
  classDef rank fill:#7b42bc,color:#fff
  classDef off fill:#555,color:#fff
  classDef demo fill:#7a3e00,color:#fff
```

* **Provenance is part of the data.** Every response lists its datasets with source, measurement type, refresh frequency and one of seven
  classifications (official audience measurement, official population statistics, live API metadata, historical viewing data, streaming
  popularity rankings, synthetic demonstration data, unavailable data).
* **Aggregation rules** (`services/tv/analytics.py`): viewing hours are summed; average audiences averaged; reach/unique viewers are
  non-additive and only emitted for the exact period measured; channel audiences overlap so they are never summed into a "total viewers".
* **Calendar.** Ranges are inclusive Europe/London dates, weeks start on Monday, the previous period is calendar-aligned for whole months
  and years (otherwise the same length immediately before). Percentage change is N/A when either side is missing or the base is 0.
* **Warehouse.** Dimensional model in `infrastructure/warehouse.tf` with partitioned and clustered facts and exact de-duplication views.
* **UI.** `dashboard/web/components.js` is a dependency-free component library (23 components, SVG charts with keyboard-focusable points).

## AWS Lambda backend

```mermaid
flowchart LR
  U[Browser] --> V["Vercel · static Vite/React<br/>rewrites /api/*, /healthz, /docs"]
  V -->|"HTTPS · API_ORIGIN"| FU["Lambda Function URL"]
  FU --> L["Lambda container<br/>FastAPI :8080 via Web Adapter"]
  L --> TVM[TVmaze]
  L --> S[("/tmp SQLite cache")]
  E["ECR (image)"] -.-> L
```

The API is a container image on AWS Lambda reached through a public Function URL; Vercel proxies the unchanged `/api/v1/*` contract to it. Chosen over ECS Fargate behind an ALB because it has no fixed monthly cost (no load balancer or idle task) and scales to zero, which suits a portfolio workload; the same image design (`Dockerfile`, port 8080) still runs on ECS if sustained traffic or shared state justifies it. State is ephemeral per instance, so durable history needs BigQuery. `scripts/vercel-build.mjs` fails the build on a missing, non-HTTPS or credentialed `API_ORIGIN`, so a bad value cannot replace the live deployment. See `docs/deployment.md` for the runbook.

## Ofcom data pipeline (Amazon S3)

```mermaid
flowchart LR
  s3[("S3 media-streaming-ofcom-data<br/>5 files, bucket root")] -->|HEAD every OFCOM_CHECK_INTERVAL| svc["OfcomService<br/>single flight per dataset"]
  s3 -->|stream 1 MiB buffer / read-only xlsx| pipe["pipeline.ingest<br/>validate, profile, aggregate"]
  svc -->|ETag or size changed| pipe
  pipe --> cache[("AnalyticsCache<br/>memory, /tmp disk, optional S3 prefix")]
  svc --> cache
  cache --> api["FastAPI /api/v1/ofcom/*"]
  api --> ui["React: Ofcom Analytics<br/>Shadcn UI, Tailwind, ReUI"]
```

**Components** (`services/ofcom/`): `s3.py` (Boto3 client, error codes, streaming adapter), `datasets.py` (registry and expected schemas),
`readers.py` (CSV stream, Excel), `schema.py` (header validation, column profile), `processors.py` (one per dataset), `pipeline.py`
(`ingest`), `cache.py`, `service.py` (read-through, freshness), `analytics.py` (pure filters), `api.py`, `cli.py`.

**Barb from S3.** `barb_s3.py` wraps the existing importer: `inspect` (units/universe/definitions proven against the file's own numbers) → period start from an
operator or sidecar (never inferred) → ledger check (SHA-256 + ETag) → `import_summary` into SQLite → durable copy in `barb/processed/periods/*.json`; a cold
instance restores those files before serving audience reads. Changes use `change.comparability` (same type, length, basis, universe).

*Serving path on Vercel.* `vercel.json` rewrites `/api/audience`, `/api/audience/history` and `/api/viewing-hours` (plus the Ofcom and S3-status routes) to the Lambda
Function URL. Only the Lambda holds an IAM role for the bucket and a durable store, so the Vercel function (ephemeral `/tmp`, no AWS credentials) must not
answer Barb reads itself. `status()` reports `needs_period` straight from the bucket (file present, no sidecar, nothing imported), so a fresh instance
explains the empty dashboard without relying on an in-memory last run. The admin CSV upload `POST /api/audience/import` is not proxied.

**Decisions**

| Decision | Reason |
| --- | --- |
| Stream the 73 MB CSV and keep only aggregates | 308k rows are reduced to ≈ 1.5 MB of JSON; memory stays flat (≈ 100 MB process peak measured), so a 512 MB Lambda is enough |
| Cache keyed by S3 ETag + size, verified by one HEAD per interval | Large files are not downloaded per request; a replaced file is picked up within the interval without a deploy |
| Failed S3 checks never overwrite good data; invalid files produce an `invalid` record that is not served as data | A transient outage or a bad upload must not blank the dashboard or publish wrong numbers |
| No estimation: `-` is missing, unavailable datasets are omitted with a warning, KPIs are single published rows | The data is official statistics; inventing or summing across incompatible bases would mislead |
| Inferred units are flagged (`unit_basis: inferred`) | PSB spend and radio revenue carry no unit in the files |
| Identity Center permission sets (read-only; scoped deployer) + a permissions boundary on the Lambda role: no root, no access keys, no privilege escalation path via PassRole/AttachRolePolicy |
| IAM role in production, named profile locally, `OFCOM_AWS_PROFILE` ignored on Lambda | No long-lived key exists anywhere; settings hold no secret field (tested) |
| Barb file with no dates is never imported | A guessed period would make every change calculation wrong; the upload time is not a reporting period |
| Content-hash ledger + explicit `replace` | Re-uploads cannot double-count; a corrected file is a recorded revision, not a silent overwrite |
| Optional shared processed cache (`OFCOM_PROCESSED_PREFIX`) | Lets a cold Lambda instance skip the big download; needs `s3:PutObject` on that prefix only, so it is off by default |

**Failure behaviour.** S3 unreachable with cache → `200` with `freshness.state = stale` and the error code; without cache → `503` + `Retry-After`;
schema failure → `502` naming the failed checks; one PSB file missing → the other file's charts with a warning.

**Security.** Public routes are read-only; `/status` omits bucket, profile and credentials; `POST /ofcom/refresh` requires an operator key and is rate
limited with the other write routes. The Lambda role grants `s3:GetObject`/`s3:ListBucket` on this bucket only (template test asserts no wildcard resources).

**Known limitations.** Units for PSB spend and radio revenue are inferred, not stated by Ofcom. Licence terms are not stated in the files. The
Reporting periods are years as published; the files do not say whether they are
calendar or financial years (only the radio file name says calendar).

## Security architecture

This is a summary; [SECURITY.md](SECURITY.md) has the full policy and threat model.

| Area | Design |
| --- | --- |
| Authentication | Cloud: Google identity tokens checked by Cloud Run IAM. Local: none, so services bind to loopback only. |
| Authorisation | `roles/run.invoker` for one explicit principal; Terraform validation rejects public principals. |
| IAM and least privilege | Two runtime service accounts with resource-scoped roles (see [IAM boundaries](#service-accounts-and-iam-boundaries)). |
| Secret management | No application secrets. ADC for Terraform; OIDC for CI to Google Cloud; `GITHUB_TOKEN` for GHCR. Credentials, state and tfvars are Git-ignored. |
| Network boundaries | Local ports bind to `127.0.0.1`. Cloud Run ingress is `all` but IAM-protected. No VPC Service Controls or private Dataflow workers. |
| Container security | Slim base images, non-root UID 10001, no build secrets, `.dockerignore` for local data and state. |
| Data protection | Synthetic data only. Rejects store reasons, not payloads. Logs record event IDs only. Google-managed encryption at rest; HTTPS on Cloud Run. |
| Dependency security | Version ranges are bounded but not locked. Secret scanning and push protection are enabled; Dependabot and CodeQL are not. |
| Infrastructure security | Public access prevention and uniform bucket-level access on the bucket; deletion protection on the raw table. |

## Reliability and scalability

| Concern | Design | Status |
| --- | --- | --- |
| Horizontal scaling | Stateless API; Cloud Run 0–5 instances | Configured |
| Autoscaling | Cloud Run request-based; Dataflow 1–2 workers with Streaming Engine | Configured |
| Buffering and backpressure | Pub/Sub absorbs bursts and retains messages for 7 days; the API waits for the publish acknowledgement (10-second timeout); the local inbox drains in bounded batches of 1,000 | Configured (cloud); verified (local) |
| Retries | Clients retry with the same `event_id`; Pub/Sub redelivers unacknowledged messages; BigQuery inserts retry transient errors | Configured |
| Failure recovery | `503` on publisher failure; failed local transactions roll back and leave the inbox intact; permanent sink failures go to the rejects topic | Verified locally (tests) |
| Health checks | `/healthz` used by Compose; Streamlit `/_stcore/health` | Verified |
| Availability | Regional managed services; no multi-region deployment | No measured target |
| Disaster recovery | Infrastructure can be recreated from Terraform. Data is not backed up beyond managed-service durability and retention. | Proposed |

Proposed objectives (not measured):

| Objective | Proposed target | Basis |
| --- | --- | --- |
| Recovery time objective (RTO) | 4 hours to recreate infrastructure from Terraform and relaunch Dataflow | Not rehearsed |
| Recovery point objective (RPO) | Up to the 7-day Pub/Sub retention for unprocessed events; BigQuery time travel (7 days by default) for processed rows | Not tested |
| SLI: ingestion availability | Successful valid requests divided by valid requests | Cloud Run request metrics |
| SLO: ingestion availability | 99.9% over 30 days, giving an error budget of about 43 minutes | Proposed |
| SLO: freshness | 99% of events in BigQuery within 5 minutes | Needs arrival-time instrumentation |
| SLO: latency | p95 under 500 ms | Cloud Run latency metric |

## Observability architecture

| Signal | Implementation | Status |
| --- | --- | --- |
| Structured logging | Python `logging` key=value messages (`event_accepted event_id=...`); payloads are never logged. JSON log formatting is not implemented. | Implemented (plain text) |
| Application metrics | Cloud Run request count by response class (dashboard widget) | Configured |
| Infrastructure metrics | Pub/Sub undelivered messages and oldest unacknowledged age | Configured |
| Event processing metrics | Rejected events awaiting review (dashboard); local `processed=`/`rejected=` counts; dashboard pending and rejected counters | Local verified; cloud configured |
| Data freshness | Backlog age as a proxy; dashboard "latest event" time locally | Proxy only |
| Alerting | Alert policy on backlog age above 300 s for 300 s, with notification channels from a variable | Configured |
| Dashboards | `google_monitoring_dashboard.operations` (from `monitoring/dashboard.json`); local Streamlit dashboard | Cloud configured; local verified |
| Incident response | The alert's documentation links to the [backlog runbook](docs/runbooks/backlog.md); [SECURITY.md](SECURITY.md) covers security incidents | Documented |
| Runbooks | [Backlog](docs/runbooks/backlog.md), [teardown](docs/runbooks/teardown.md) | Documented |

Planned: latency and error-rate alerts, SLO burn-rate alerts, a synthetic heartbeat and JSON-structured logs for Cloud Logging.

## Architecture decisions

Recorded decisions: [ADR 0001: prefer managed Google Cloud services](docs/adr/0001-managed-services.md) and [ADR 0002: at-least-once delivery with explicit deduplication](docs/adr/0002-at-least-once.md).

| Trade-off | Choice | Rationale | Cost |
| --- | --- | --- | --- |
| SQLite versus BigQuery | SQLite locally, BigQuery in the cloud | No-cost, instant local loop; BigQuery for scale and SQL analytics | Local results do not prove cloud behaviour; SQL dialects differ |
| Cloud Run versus Kubernetes | Cloud Run | Scale to zero, no cluster to operate, built-in IAM | Less control over networking and sidecars |
| Pub/Sub versus Kafka | Pub/Sub | Fully managed, IAM-integrated, pay per use | No log compaction or long-term replay; Google Cloud lock-in |
| Managed versus self-managed | Managed services throughout | One maintainer; operational effort goes to the platform rather than servers | Provider coupling and per-service IAM complexity |
| Local versus cloud first | Local first, cloud optional | Reviewers can run everything without billing | The cloud path is less exercised |
| Synchronous versus asynchronous | Synchronous validation and publish; asynchronous processing | The client learns immediately whether the event was accepted; processing scales separately | API latency includes the publish round trip |
| Cost versus operational complexity | Bounded Dataflow, views instead of tables, local state | Keeps a portfolio budget predictable | Dataflow is still a continuous cost while running; views recompute on every query |

## Known limitations

- **Deployment blocker:** billing is not enabled on `media-streaming-data-platform`, so no cloud resource, Dataflow job or dbt build has run.
- **Unverified in the cloud:** Cloud Run, Pub/Sub, Dataflow, BigQuery, dbt, the monitoring alert and dashboard, IAM bindings and the OIDC workflow.
- **Delivery:** at least once only; raw BigQuery may hold duplicates; conflicting payloads for one ID resolve differently locally and in the cloud.
- **Security:** no rate limiting, request size limit or per-client authorisation; no VPC Service Controls; Cloud Run ingress is open to the internet behind IAM.
- **Data:** independent synthetic events, not sessions; no arrival timestamp, so freshness cannot be measured.
- **Operations:** local Terraform state; one environment; no multi-region DR; SLOs are proposed, not measured; one alert only.
- **Supply chain:** no dependency lock files, Dependabot, CodeQL, image scanning, SBOM or signing; GitHub Actions are pinned by tag, not commit SHA.
- **Runtime versions:** the API image uses Python 3.11 and the dashboard image 3.12; CI tests on 3.11.
- **Process:** `master` has no branch protection; formatting with `ruff format` is not enforced.


## Audience data layer (Barb, ONS, YouTube)

```
Barb weekly summary CSV --(admin import, validated)--> barb_weekly table --> services/tv/barb_weekly.py --+
ONS Beta API --(lazy/scheduled refresh)--> population table -----------------------------------------------+--> services/tv/audience_api.py (/api/*)
YouTube Data API v3 --(server polling, quota guard, retry/backoff)--> youtube_* tables --> youtube_live.py -+        |
                                                                                                                      v
                                        FastAPI on AWS Lambda / ECS behind the Vercel proxy  -->  React dashboard (Audience, Population, YouTube Live)
```

- `change.py` holds the pure maths (percentage change, comparability, minutes-to-hours); it has no I/O and is unit-tested.
- Barb, ONS and YouTube remain separate datasets with their own classification. They are never summed or silently compared.
- `/api/sources/status` and `/api/v1/providers` expose per-source state, last success and age for monitoring; `/healthz` is the liveness probe.
- YouTube failures are retried with exponential backoff (2 retries, max 8 s); quota use is persisted and polling pauses at 90 % of the daily allowance.
- Known limit: SQLite on Lambda is ephemeral, so Barb imports need a durable backend. ONS data is only as new as the newest all-nations edition in the ONS Beta API.
