# Onboarding

Welcome. This page gets you from a fresh checkout to a working platform in about ten minutes, with no cloud account.

## 1. Set up (all roles)

```bash
git clone https://github.com/domwokorach/media-streaming-data-platform.git
cd media-streaming-data-platform
python3.12 -m venv .venv && source .venv/bin/activate   # Python 3.11-3.13
make install          # platform, dashboard and development dependencies
make test             # optional: about 200 tests, no network or cloud needed
```

In Google Cloud Shell the same commands work. Use `--server.address 0.0.0.0` and Web Preview on port 8501 to open the dashboard.

## 2. Put some data in the local platform

```bash
make run              # terminal 1: ingestion API on :8000
make generate         # terminal 2: 100 synthetic events
make process          # terminal 2: process them into var/events.db
make dashboard        # terminal 3: http://127.0.0.1:8501
```

With Docker instead: `make dashboard-docker`, then `make generate` and `make process-docker`.

## 3. Find your way around

| I am a… | Start with | Then |
| --- | --- | --- |
| Data engineer | **Self-Service**: create a product, read the validation, download the scaffolding | [self-service.md](self-service.md), `platform --help` |
| Data scientist or analyst | **Data Products** to discover datasets, then **Analytics** | Product details: owner, classification, access, configuration |
| Platform engineer | **Overview**, **Observability**, **Deployments**, **Security** | [architecture.md](architecture.md), `catalogue/policy.yaml` |
| UI contributor | **Component Gallery** | [ui-components.md](ui-components.md), [design-system.md](design-system.md) |

Every page has a badge saying where its data comes from (local data, repository, integration). Anything not measured says **Not available**, with the reason.

## 4. Try the request workflow

1. In the sidebar, set **Acting as** to `alex.engineer` (a member of `data-engineering`).
2. **Self-Service › Create**: name `playback-quality`, owner `data-engineering`. Then **Submit provisioning request** and confirm.
3. Switch to `casey.platform` (an approver). The **Notifications** button in the sidebar shows the request. Open **Requests**, **Approve**, then **Dry run deployment**.
4. Open **Deployments** to see the sanitised dry-run log, and the **Audit log** tab for the history.

Identities in demo mode are not authenticated. That is by design for local use; see [self-service.md#authentication](self-service.md#authentication) for production mode.

## 5. Where things live

| Path | What |
| --- | --- |
| `catalogue/products/` | Data product manifests (source of truth, changed by pull request) |
| `catalogue/policy.yaml` | Teams, approvers, approved projects, regions, principals and retention |
| `catalog/` | Shared service layer: schema, policy, validation, provisioning, Terraform rendering, CLI |
| `dashboard/` | Streamlit app: pages, components, adapters, theme |
| `infrastructure/modules/data-product/` | Terraform module that each product uses |
| `templates/data-product/` | Templates for generated Terraform roots and product docs |
| `docs/runbooks/` | Operational runbooks (backlog, teardown) |

## Getting help

Read [CONTRIBUTING.md](../CONTRIBUTING.md) before opening a pull request, and [SECURITY.md](../SECURITY.md) to report a vulnerability.
