# Self-service data products

This guide is for engineers who want a data product: a BigQuery dataset, a Pub/Sub topic with a subscription, or both, with access control and monitoring set up the platform way. You describe the product in a YAML manifest. The platform validates it, reviews it and provisions it through version control and CI. Nobody runs Terraform by hand, and the browser never runs it at all.

## The workflow

```text
Engineer ──► Self-Service UI or `platform` CLI
               │  schema + policy + duplicate checks (same code in both)
               ▼
           Provisioning request (validated) ──► submitted ──► approved
               │                                   ▲            │
               │  scaffolding: manifest,           │ approvers  │ dry run (plan preview,
               │  Terraform root, product docs     │            │ changes nothing)
               ▼                                   │            ▼
           Pull request ──► CI: validate, render, terraform validate
               │
               ▼ merge to master
           provision-data-product workflow (manual): terraform plan
               │
               ▼ required reviewers on the GitHub Environment
           terraform apply (saved plan only) ──► Google Cloud
               │
               ▼ platform admin records the run (`platform record-deployment`)
           Catalogue status: Active ──► monitoring and on-call by the owning team
```

Local demonstration mode, the default, covers everything above the pull request. A request can be created, reviewed, approved and dry-run on a laptop with no cloud account. The cloud steps need configuration that the repository does not include (see [Enabling cloud provisioning](#enabling-cloud-provisioning)).

## Writing a manifest

The smallest manifest is the **compact form**:

```yaml
apiVersion: platform/v1
kind: DataProduct

metadata:
  name: audience-analytics
  owner: data-engineering

spec:
  environment: dev
  region: europe-west2

  infrastructure:
    bigquery: true
    pubsub: true
    monitoring: true
    iam: true
```

Generate it with `platform init` (or `python -m catalog init`). Each capability set to `true` gets a resource named after the product: dataset `audience_analytics` with 90-day table expiry, and topic `audience-analytics-events` with subscription `audience-analytics-events-sub`. Fields you leave out take platform defaults.

The **detailed form** spells everything out. It is what the UI generates and what [`catalogue/products/audience-analytics.yaml`](../catalogue/products/audience-analytics.yaml) uses. The two forms validate to the same model.

### Schema reference (`platform/v1`)

| Field | Required | Rules |
| --- | --- | --- |
| `apiVersion`, `kind` | Yes | `platform/v1`, `DataProduct` |
| `metadata.name` | Yes | Lowercase slug (`^[a-z][a-z0-9-]{0,61}[a-z0-9]$`). Unique per environment. |
| `metadata.owner` | Yes | A team listed in `catalogue/policy.yaml` |
| `metadata.domain` | Production | Lowercase slug. A warning elsewhere. |
| `metadata.description` | Production | Up to 500 characters. A warning elsewhere. |
| `spec.environment` | Yes | `dev`, `staging` or `prod` |
| `spec.region` | Yes | An approved region (policy) |
| `spec.project` | No | An approved project for the environment. Defaults to the environment's first project. |
| `spec.infrastructure.bigquery` | One of `bigquery` or `pubsub` | `true`, `false`, or `{dataset, retention_days}` |
| `spec.infrastructure.pubsub` | | `true`, `false`, or `{topic, subscription}` (IDs may not start with `goog`) |
| `spec.infrastructure.monitoring`, `.iam` | No | Must be `true` if present. These are required controls and cannot be disabled. |
| `spec.infrastructure.storage`, `.dataflow` | No | Must be `false`. They are not supported yet, so requesting them is an error rather than being silently ignored. |
| `spec.governance.classification` | No (default `internal`) | `public`, `internal`, `confidential` or `restricted`. Production cannot be `public`. |
| `spec.governance.contains_personal_data` | No (default `false`) | If `true`, the classification must be `confidential` or `restricted` |
| `spec.monitoring.enabled` | No | Must be `true` |
| `spec.monitoring.freshness_target_minutes` | No (default 60) | 1-10080. Drives the backlog-age alert. |
| `spec.monitoring.availability_target` | No (default 99.0) | Above 0 and below 100. A proposed target. |
| `spec.access.readers`, `.writers` | No | Approved principals from the policy. No repeats. `allUsers` and `allAuthenticatedUsers` are always rejected. |

Unknown fields are rejected, booleans must be real booleans (not `"yes"`), and YAML is parsed with the safe loader under a 64 KiB size limit. The detailed fields (`domain`, `description`, `project`, `governance`, `monitoring`, `access`, `subscription`) are documented extensions to the compact form.

### Policy (`catalogue/policy.yaml`)

The policy holds the rules that belong to an organisation rather than to the schema:

| Section | Meaning |
| --- | --- |
| `environments` | Approved GCP projects per environment and the number of approvals required (production: 2) |
| `regions` | Approved regions |
| `retention` | Minimum and maximum BigQuery retention per classification (restricted: 7-400 days) |
| `teams` | Owning teams and their members. Only members (or platform admins) may request for a team. |
| `principals` | Approved access principals and the IAM members they map to |
| `approvers`, `platform_admins` | Who may approve, and who may record deployment evidence |

The identities and `@example.com` groups in the file are placeholders for the demonstration.

Every problem comes with a location and a fix, for example:

```text
invalid: bad.yaml
  spec.region: region 'us-east1' is not approved
    fix: Use one of: europe-west2, europe-west1.
```

## Using the dashboard

Start it with `make dashboard` and open **Self-Service**.

1. In local demonstration mode, choose who you are acting as in the sidebar (for example `alex.engineer`). These identities are not authenticated; see [Authentication](#authentication).
2. **Create** tab: fill in the form. Validation runs on every change, and the YAML preview, copy and download update with it. Cloud Storage and Dataflow appear as unsupported, and Monitoring and IAM as always on.
3. When the configuration is valid, review the **Terraform plan preview**. It lists the module resources the manifest would create; it is not the output of `terraform plan`. Download the **scaffolding** zip for your pull request.
4. **Submit provisioning request** opens a confirmation dialog showing the environment, the resources, the impact and the approvals needed.
5. Approvers (for example `casey.platform`) see a notification. On the **Requests** tab they can **Approve** or **Request changes**. A requester can never approve their own request, and production needs two different approvers.
6. Once approved, **Dry run deployment** records a plan preview in the deployment history. It changes nothing.
7. **Decommission** asks for a reason and for the product name to be typed. After approval the catalogue entry is archived. Data is kept, because datasets are deletion protected.

To change an existing product, choose **Change a registered product**. The form is pre-filled, and the name and environment are locked.

## Using the CLI

The CLI calls the same service layer as the dashboard. Install with `make install`, then use `platform` or `python -m catalog`:

```bash
platform init                                   # print the compact example
platform init --name ad-revenue --no-pubsub --expand
platform validate                               # all of catalogue/products (default)
platform validate my-product.yaml               # one file; exit code 1 if invalid
platform list --environment dev --json
platform plan catalogue/products/audience-analytics.yaml
platform scaffold my-product.yaml --out .       # manifest, Terraform root and docs

export PLATFORM_USER=alex.engineer              # local identity (not authentication)
platform request create my-product.yaml
platform request submit <request-id>
platform --as casey.platform request approve <request-id>
platform request dry-run <request-id>
platform request list
platform --as morgan.platform record-deployment <request-id> --outcome succeeded \
  --commit <40-character SHA> --run-url https://github.com/<owner>/<repo>/actions/runs/<id>
```

`python -m catalog.validate FILE ...` and `make validate-products` work as before.

## Status model

| Status | Meaning |
| --- | --- |
| Draft | Changes were requested. Revise and resubmit. |
| Validated | Passes schema and policy checks. Catalogue manifests with no request stay here. |
| Pending approval | Submitted and waiting for approvers |
| Approved | Approved. Dry runs are allowed. Not deployed. |
| Provisioning | A recorded workflow run is in progress |
| Active | **Only** after a platform admin records a successful workflow run (run URL and commit SHA) |
| Degraded | Deployed, but a platform admin reported a problem |
| Failed | The last recorded deployment failed. It can be retried. |
| Decommissioning | Waiting for decommissioning approval |
| Archived | Withdrawn or decommissioned. Data is retained. |
| Unknown | The manifest is invalid or no reliable status exists |

Only one open request is allowed per product and environment, and writes are serialised, so two people cannot race to change the same product. Every action is written to an append-only audit log; the database rejects updates and deletes to it.

## What gets created

[`infrastructure/modules/data-product`](../infrastructure/modules/data-product) creates:

- a BigQuery dataset with table expiry from `retention_days`, `prevent_destroy` and `delete_contents_on_destroy = false`, plus `dataViewer` and `dataEditor` bindings for readers and writers;
- a Pub/Sub topic and pull subscription with 7-day retention, plus `publisher` bindings for writers and `subscriber` bindings for readers;
- a Cloud Monitoring alert on the subscription's oldest unacknowledged message age;
- labels on every resource: `data-product`, `environment`, `owner`, `domain`, `classification`, `personal-data`, `managed-by`.

Each product gets its own Terraform root, `infrastructure/products/<env>/<name>/`, and its own state prefix, `data-products/<env>/<name>`. The root's `main.tf` and `variables.tf` are fixed templates, and values come from `terraform.tfvars.json`, so manifest text is never interpolated into HCL.

## Enabling cloud provisioning

None of the following is configured in this repository, so none of it has been run.

1. Create a protected GCS bucket for Terraform state, with versioning and uniform bucket-level access.
2. Create two service accounts: a **plan** account (viewer roles, plus state bucket read and lock) and an **apply** account (BigQuery admin, Pub/Sub admin and Monitoring alert-policy editor on the approved projects, plus state bucket read and write).
3. Configure Workload Identity Federation for this repository and set the repository variables `GCP_WORKLOAD_IDENTITY_PROVIDER`, `GCP_PLAN_SERVICE_ACCOUNT`, `GCP_APPLY_SERVICE_ACCOUNT` and `TF_STATE_BUCKET`.
4. Create the GitHub Environments `dev`, `staging` and `prod` with required reviewers (two for `prod`), restricted to the `master` branch.
5. Run **Provision data product** from the Actions tab with the product, the environment and `apply: true`.
6. Record the run with `platform record-deployment`, as shown in the run summary.

## Authentication

In **demo** mode (`PLATFORM_MODE=demo`, the default) the sidebar lets anyone act as any policy identity. This is for local demonstration only.

In **production** mode (`PLATFORM_MODE=production`) the demo identities and the component gallery are turned off, and changes need a signed-in user. Configure Streamlit's OIDC sign-in in `.streamlit/secrets.toml` (never commit it):

```toml
[auth]
redirect_uri = "https://<dashboard-host>/oauth2callback"
cookie_secret = "<random secret>"
client_id = "<client id>"
client_secret = "<client secret>"
server_metadata_url = "https://accounts.google.com/.well-known/openid-configuration"
```

The signed-in user's email is the identity, so list emails (not demo names) in `teams`, `approvers` and `platform_admins`. Production mode with OIDC has not been tested in this repository.

## Configuration

| Variable | Default | Purpose |
| --- | --- | --- |
| `PLATFORM_MODE` | `demo` | `demo` or `production` |
| `PLATFORM_DB` | `var/platform.db` | Provisioning requests, deployments and audit log |
| `PLATFORM_POLICY` | `catalogue/policy.yaml` | Policy file |
| `PLATFORM_CATALOGUE` | `catalogue/products` | Catalogue directory |
| `PLATFORM_USER` | (none) | CLI identity |
| `PLATFORM_DEV_TOOLS` | (none) | `true` shows the component gallery in production mode |
| `GCP_PROJECT_ID`, `PUBSUB_SUBSCRIPTION_ID` | (none) | Cloud Monitoring adapter (also needs `google-cloud-monitoring`) |
| `PLATFORM_GITHUB_REPOSITORY`, `GITHUB_TOKEN` | (none) | GitHub Actions adapter (read-only) |
| `PLATFORM_ICON_FONTS` | (none) | `google` loads the Outlined and Sharp icon fonts |
