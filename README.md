# Media Streaming Data Platform

An independent platform-engineering portfolio project for synthetic digital-media viewing events. Demonstrates software engineering, data products, infrastructure as code, automation, security and operational ownership. Inspired by the challenges of streaming analytics; not affiliated with and not a description of its internal systems.

## Quick start — no cloud account required

Requires Python 3.11–3.13, Bash, curl and (optionally) Make. On macOS/Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
make test
make demo
```

The demo starts a loopback FastAPI server on port 8765, generates 100 synthetic events, processes them into SQLite, prints an analytical report and removes its temporary database. Override `DEMO_PORT` if necessary. The interactive API documentation is at `/docs` while the server is running.

For persistent local development, run `make run` in one terminal, then `make generate`, `make process`, and `make analytics` in another. The database is `var/events.db` (ignored by Git). `make process` drains up to 1,000 events per invocation. If the API runs in Docker (`make docker-up`), use `make process-docker` instead, because the containers keep their database in a Docker volume rather than `var/events.db`. Local SQL is a lightweight demo; the cloud data product is dbt and BigQuery.

### Docker alternative

```bash
docker compose up --build -d --wait
python3 event-generator/generate.py --count 100
docker compose exec api python -m pipelines.local_worker
docker compose exec api python -c 'import sqlite3; print(sqlite3.connect("/app/var/events.db").execute("select programme_id,count(*) from viewing_events group by programme_id").fetchall())'
docker compose down
```

Use `docker compose down -v` only if you intend to delete the local database.

## Architecture

```mermaid
flowchart LR
  G[Python event generator] --> A[FastAPI / Cloud Run]
  A --> P[Pub/Sub]
  P --> D[Apache Beam / Dataflow]
  D --> B[BigQuery]
  D --> R[Rejected-event topic]
  B --> T[dbt data products]
  D -. staging .-> S[Cloud Storage]
  A -. metrics .-> M[Cloud Monitoring]
  P -. metrics .-> M
```

Local execution uses a durable SQLite inbox and batch worker. The cloud deployment is optional and has a separate Beam runner. See [architecture](docs/architecture.md), [ADRs](docs/adr/) and [security](security/README.md).

## Repository map

| Path | Responsibility |
| --- | --- |
| `.github/workflows/` | CI and opt-in OIDC image publishing |
| `infrastructure/` | Terraform GCP resources, IAM, monitoring |
| `services/ingestion/` | Python API, event contract and publisher adapters |
| `event-generator/` | Synthetic HTTP event client |
| `pipelines/` | Local processor and optional Beam/Dataflow job |
| `data-products/` | dbt BigQuery views and data tests |
| `monitoring/` | Dashboard and proposed SLOs |
| `security/` | Security controls and threat model |
| `tests/` | Automated API, validation, failure and replay tests |
| `scripts/` | Local demo, reporting and Dataflow launch |
| `docs/` | Architecture, decisions and operational runbooks |

## Cloud deployment (optional, billable)

Use a dedicated sandbox project with billing, Docker, Terraform >=1.6, Google Cloud CLI and sufficient deployment IAM permissions. Set a budget alert (it is not a hard spending cap). Cloud infrastructure, Beam, dbt and Docker have not been executed in the repository-generation environment; verify before relying on them.

### 1. Provision foundation and build the image

```bash
export GCP_PROJECT=your-sandbox-project
export GCP_REGION=europe-west2
gcloud auth login
gcloud auth application-default login
gcloud auth application-default set-quota-project "$GCP_PROJECT"
gcloud config set project "$GCP_PROJECT"
cp infrastructure/terraform.tfvars.example infrastructure/terraform.tfvars
# Edit project_id in terraform.tfvars to match GCP_PROJECT.
terraform -chdir=infrastructure init
terraform -chdir=infrastructure plan
terraform -chdir=infrastructure apply
REGISTRY=$(terraform -chdir=infrastructure output -raw registry)
gcloud auth configure-docker "${REGISTRY%%/*}"
IMAGE="$REGISTRY/ingestion:demo"
docker build --platform linux/amd64 -t "$IMAGE" .
docker push "$IMAGE"
# Prefer replacing the mutable tag with its registry digest.
terraform -chdir=infrastructure apply -var="container_image=$IMAGE" \
  -var="invoker_member=user:$(gcloud config get-value account)"
```

Keep the image and invoker variables in the ignored tfvars file for later plans (otherwise Terraform proposes removing Cloud Run). The first apply intentionally does not create Cloud Run until an image exists. Use a protected remote state backend for collaborative environments; this sandbox defaults to local state.

### 2. Launch the streaming worker

Use a separate Python 3.11 virtual environment. The submitting identity needs Dataflow job creation permissions, staging bucket access, and `iam.serviceAccounts.actAs` on the worker account. The worker assumes a usable default VPC in this sandbox (custom/private network configuration is out of scope).

```bash
python3.11 -m venv .venv-beam
source .venv-beam/bin/activate
pip install -e . -r pipelines/requirements.txt
bash scripts/deploy-dataflow.sh
```

The script submits a continuously running job. Do not launch duplicate consumers on the same subscription. Monitor the Dataflow console and confirm it is running before sending traffic.

### 3. Generate cloud events and query the data product

```bash
API_URL=$(terraform -chdir=infrastructure output -raw api_url)
ID_TOKEN=$(gcloud auth print-identity-token) python event-generator/generate.py --url "$API_URL" --count 100
bq --location="$GCP_REGION" query --use_legacy_sql=false \
  "SELECT COUNT(*) FROM \`$GCP_PROJECT.media_raw.viewing_events\`"
```

Use a separate virtual environment for dbt. The executing identity needs BigQuery job creation, read access to raw data and write access to the analytics dataset.

```bash
python3 -m venv .venv-dbt
source .venv-dbt/bin/activate
pip install -r data-products/requirements.txt
mkdir -p ~/.dbt
# Copy to ~/.dbt/profiles.yml only if it does not already exist; otherwise merge the profile.
cp data-products/profiles.yml.example ~/.dbt/profiles.yml
cd data-products
dbt build
cd ..
```

Inspect `media_analytics.daily_viewership` in BigQuery. Configure notification channels using `notification_channels` in Terraform and review the Cloud Monitoring dashboard. See [teardown](docs/runbooks/teardown.md) to stop charges.

## CI/CD and governance

CI runs Python lint, tests, local demo, Docker build and Terraform formatting/validation on pushes and pull requests. The manual image-publish workflow requires a preconfigured Workload Identity Federation provider restricted to the intended repository/ref and a dedicated publisher service account with Artifact Registry writer access scoped to the repository. Set repository/environment variables `GCP_REGISTRY`, `GCP_WORKLOAD_IDENTITY_PROVIDER`, and `GCP_DEPLOY_SERVICE_ACCOUNT`. Protect the `sandbox` environment with reviewers. The workflow publishes only; Terraform deployment is deliberately manual and reviewable.

## Verification and known limitations

- Local tests and the 100-event demo were executed successfully during generation. See [verification record](docs/verification.md).
- Cloud deployment, Docker build, Beam runner, dbt build, Terraform provider validation and GitHub Actions have not yet been executed. No performance or availability claims are made.
- The local store is not a production architecture or GCP emulator. Dataflow and BigQuery may incur charges. Cloud rejection topic stores sanitized reasons, not raw payloads; Cloud Storage is for job staging, not a raw event archive.
- SLOs are proposed, not measured. No end-to-end load test, real viewer sessions, self-service provisioning CLI, multi-region failover, or full production security review yet.
- Dependency ranges are bounded but not locked. Generate and review lockfiles before production use. Commit Terraform's provider lockfile after initialization.

## License

MIT. Independent educational project; no broadcaster data or branding is included.
# Media-Streaming-Data-Platform
