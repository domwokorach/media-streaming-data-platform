# Self-service platform architecture

This page covers the internal developer platform added in v0.2.0: the dashboard, the shared service layer and the provisioning workflow. The event platform itself (ingestion, Pub/Sub, Dataflow, BigQuery, dbt, Cloud Run) is described in [ARCHITECTURE.md](../ARCHITECTURE.md).

## System view

```text
                 ┌──────────────────────── Dashboard (Streamlit) ────────────────────────┐
 Engineers ────► │ app.py → navigation.py → views/* (15 pages) → components/* (shared UI)│
                 │                  │ context.py (settings, identity, caches)             │
                 └──────────────────┼────────────────────────────────────────────────────┘
                                    │                         │ adapters/
 Engineers ────► platform CLI ──────┤                         ├─ local.py      SQLite events, API probe
 (catalog/cli.py)                   ▼                         ├─ gcp.py        Cloud Monitoring (optional)
                      catalog/ (service layer)                ├─ github.py     GitHub Actions (optional)
                      ├─ manifest.py     schema                └─ repository.py Terraform and workflow files
                      ├─ policy.py       org rules ◄── catalogue/policy.yaml
                      ├─ validation.py   issues with fixes
                      ├─ registry.py     catalogue ◄── catalogue/products/*.yaml (Git)
                      ├─ provisioning.py requests, approvals, audit ──► var/platform.db
                      ├─ terraform.py    tfvars, scaffolding, plan preview
                      └─ sanitise.py     log redaction
                                    │ scaffolding (pull request)
                                    ▼
 GitHub ── CI (validate, render, terraform validate) ── provision-data-product (plan → env approval → apply)
                                    │ Workload Identity Federation
                                    ▼
                    Google Cloud: BigQuery, Pub/Sub, IAM, Cloud Monitoring
                    (infrastructure/modules/data-product, one state prefix per product)
```

## UI architecture

- **Entry point.** `dashboard/app.py` sets the page configuration, draws the logo and sidebar context (environment, identity, notifications), and runs the page chosen by `st.navigation`.
- **Page registry.** `dashboard/navigation.py` is the single list of pages: title, Material Symbol, section, data-source label, and whether it is development-only. Page modules load lazily, which keeps `views → navigation` imports free of cycles. Pages are addressed by URL path (`/self-service`), so links and the logo's "home" behaviour are predictable.
- **Pages.** Each `dashboard/views/<page>.py` exposes `render()`. Pages contain layout and wording only. Data comes from adapters and the service layer, and presentation comes from components.
- **Components.** `dashboard/components/` holds the reusable UI: icons, status indicators, metric cards, product cards, provisioning form, data tables, validation messages, charts, deployment logs, confirmation dialogs, states (empty, loading, error, not configured), YAML preview, header, sidebar and branding. See [ui-components.md](ui-components.md).
- **Theme.** `dashboard/theme/tokens.py` defines the design tokens, and `.streamlit/config.toml` applies them to Streamlit's light and dark themes. A test keeps the two in step. There is no custom CSS or JavaScript.
- **Honest data.** Every number is a `Measurement` labelled *measured*, *proposed target*, *estimate* or *not available*, with a source and, where relevant, *synthetic data*. Adapters return *not available* instead of guessing.

## Shared service layer

The CLI and the dashboard call the same functions in `catalog/`:

| Concern | Module | Used by |
| --- | --- | --- |
| Schema (`platform/v1`), compact and detailed forms | `manifest.py` | everything |
| Organisational policy | `policy.py` + `catalogue/policy.yaml` | validation, provisioning |
| Issues with location, message and fix | `validation.py` | form, CLI, CI, catalogue |
| Catalogue loading and search | `registry.py` | Data Products page, CLI `list` |
| Requests, approvals, deployments, audit | `provisioning.py` | Self-Service page, CLI `request` |
| Terraform inputs, scaffolding, plan preview | `terraform.py` | form, CLI `plan` and `scaffold`, CI |
| Log redaction | `sanitise.py` | provisioning, log viewer |

The form never trusts its own validation. `ProvisioningService.create`, `submit` and `revise` re-validate the manifest against the current policy and catalogue every time.

## Configuration validation

Validation happens in three stages, all returning `Issue(location, message, remediation, severity)`:

1. **Schema** (Pydantic, `extra="forbid"`, strict booleans and integers): structure, naming conventions, required controls (monitoring and IAM cannot be disabled), unsupported capabilities (Cloud Storage and Dataflow are refused), public principals, and personal data needing a protective classification.
2. **Policy:** owning team, region, project per environment, approved principals, retention range per classification, and production rules (description, domain, not public). Missing description or domain is a warning outside production.
3. **Conflicts:** duplicate product names, and dataset or topic IDs reused within an environment, checked against the catalogue and open requests.

YAML is read with `yaml.safe_load`, capped at 64 KiB, and must be a mapping.

## Provisioning workflow and trust boundaries

| Boundary | What crosses it | Controls |
| --- | --- | --- |
| Browser → dashboard server | Form values, button clicks | Server-side validation and authorisation on every action. Destructive actions need a typed confirmation, which the service checks itself. No shell commands or Terraform run in the dashboard. |
| Dashboard/CLI → `var/platform.db` | Requests, approvals, deployments, audit | Serialised writes (`BEGIN IMMEDIATE`), one open request per product and environment, append-only audit enforced by triggers, sanitised log text |
| Engineer → Git | Manifest, Terraform root, docs (scaffolding) | Pull request review. CI validates schema and policy, renders every root and runs `terraform validate`. |
| GitHub Actions → Google Cloud | `terraform plan` / `apply` | Workload Identity Federation (no keys), separate plan and apply service accounts, a protected GitHub Environment per target environment, `master` only, saved-plan apply, per-product state prefix with locking, workflow concurrency per product and environment |
| Dashboard → Cloud Monitoring / GitHub API | Read-only queries | Application Default Credentials or an optional read-only token from the server environment, never shown. Timeouts. Errors reported without detail. |

**Identity.** In demo mode the sidebar picks an unauthenticated identity from the policy. In production mode the identity is the email from Streamlit's OIDC sign-in, and without sign-in the dashboard is read-only. Roles come from `catalogue/policy.yaml`: team membership (request), approver (approve, not your own request), platform admin (record deployment evidence, report health).

**Evidence.** A product becomes *Active* only when a platform admin records a GitHub Actions run URL and a full commit SHA. A dry run records a plan preview and never changes status beyond *Approved*.

## GCP integration

- **Provisioning:** `infrastructure/modules/data-product` (BigQuery, Pub/Sub, IAM, monitoring alert, labels, deletion protection). Rendered per product into `infrastructure/products/<env>/<name>/` with a partial GCS backend.
- **Observability:** `dashboard/adapters/gcp.py` reads Pub/Sub backlog and oldest unacknowledged age from Cloud Monitoring when `GCP_PROJECT_ID` is set and `google-cloud-monitoring` is installed. Neither has been exercised against a real project.
- **Cost:** shown only from a Cloud Billing export (not implemented). The dashboard does not estimate costs.

## Data product lifecycle

```text
Draft ◄── request changes ── Pending approval ◄── submit ── Validated ◄── create / revise
                                   │ approvals (1, or 2 in prod; distinct, not the requester)
                                   ▼
                               Approved ── dry run (preview only)
                                   │ workflow run recorded by an admin
                                   ▼
                             Provisioning ──► Active ◄──► Degraded
                                   │            │
                                   ▼            ▼ decommission (typed name + reason)
                                 Failed ──► Decommissioning ── approvals ──► Archived (data retained)
```

The transition table is `TRANSITIONS` in `catalog/provisioning.py`, and `tests/test_provisioning.py` covers it.

## Architectural trade-offs

| Decision | Why | Cost |
| --- | --- | --- |
| Streamlit-native components, no custom CSS or JS | Robust across Streamlit upgrades, accessible defaults, built-in themes | Less visual control. Theme choice is in Streamlit's settings menu, not an in-app toggle. |
| SQLite for requests and audit | Zero setup, works offline and in Cloud Shell, transactional | A single writer, local to one dashboard instance. A shared deployment needs a managed database. |
| Git as the catalogue's source of truth | Reviewable, versioned, CI-validated | Registration is complete only when the pull request is merged |
| Plan preview computed in Python | Instant feedback without cloud credentials | Can drift from the module. A test compares the preview with the module's declared resources. |
| Apply only in GitHub Actions | No credentials or Terraform in the browser, with audited, approved runs | Deployment evidence is recorded manually by an admin (no webhook yet) |
| One module for all capabilities | Simple to review, consistent labels and IAM | Less flexible than per-capability modules |
| `prevent_destroy` on datasets | Protects data from accidental destroy | Real deletion needs a reviewed break-glass change |
