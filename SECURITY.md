# Security Policy

## Security policy overview

The Media Streaming Data Platform is an independent portfolio project that processes **synthetic** media viewing events. Its security objectives are:

- Keep credentials and secrets out of the repository, its images and its logs.
- Expose no unauthenticated cloud endpoint.
- Grant every workload only the permissions it needs.
- Reject malformed or unexpected data without storing or logging untrusted payloads.
- Be clear about which controls are implemented, which are configured but unverified and which are not yet implemented.

**Scope:** the application code, container images, Terraform configuration and GitHub Actions workflows in this repository, and the images published to `ghcr.io/domwokorach/media-platform` and `ghcr.io/domwokorach/media-platform-dashboard`.

**Maintainer responsibilities:** the maintainer ([@domwokorach](https://github.com/domwokorach)) triages reports, fixes or documents vulnerabilities on a best-effort basis, rotates any exposed credential and keeps this policy accurate. This is not a production service, and no response-time commitment is made.

This project has not been audited and is not production-approved.

## Supported versions

| Version | Type | Supported |
| --- | --- | --- |
| `master` (unreleased changes after v0.1.0) | Development | Yes: fixes land here first |
| v0.1.0 | Pre-release | Best effort: fixes are made on `master` and shipped in the next release |
| Anything older than v0.1.0 | Unreleased development history | No |

There is no stable (1.0) release yet. Published container images are supported only at their latest `sha-<commit>` tag from `master`.

## Reporting a vulnerability

**Do not report security vulnerabilities in public issues, pull requests or discussions.**

1. **Preferred:** use GitHub private vulnerability reporting from the repository's **Security** tab (**Report a vulnerability**), if it is available. *At the time of writing it is not yet enabled; enabling it is a recommended maintainer action.*
2. **If private reporting is unavailable:** open a public issue titled "Security contact request" that contains **no** vulnerability details, and the maintainer will arrange a private channel.

Please include the affected component, version or commit, reproduction steps and the potential impact. Do not access data that is not yours, degrade any service or test against cloud resources you do not own. The maintainer will acknowledge reports and agree a disclosure timeline with you; no fixed timeframe is promised.

## Security architecture

| Control | Implementation | Status |
| --- | --- | --- |
| Authentication | Cloud Run requires a Google identity token; the generator sends `ID_TOKEN` as a bearer token. Local services have **no** authentication and bind to `127.0.0.1`. | Configured (cloud); verified (local binding) |
| Authorisation | `roles/run.invoker` granted to a single principal via `invoker_member`. Terraform validation rejects anything other than `user:`, `group:` or `serviceAccount:` principals, so `allUsers` cannot be configured. | Configured |
| IAM and least privilege | Resource-scoped roles on topics, a subscription, a dataset and a bucket; `roles/dataflow.worker` is the only project-level runtime role. | Configured |
| Service account separation | `media-ingestion` (publish only) and `media-dataflow` (consume, write and stage) are separate accounts. | Configured |
| Workload Identity Federation | `cloud-image.yml` authenticates to Google Cloud with GitHub OIDC; no service account key is stored. The provider and service account are not yet created. | Configured; not set up |
| Application Default Credentials | Terraform and local `gcloud` use ADC (`gcloud auth application-default login`). Cloud Run and Dataflow use their attached service accounts. | Documented |
| Secure cloud deployment | Cloud Run is created only from an explicit image; deployment by digest is recommended; deployment is manual through a reviewed `terraform plan`. | Configured |
| Secret management | The application needs no secrets. CI uses the ephemeral `GITHUB_TOKEN` (GHCR) and OIDC (Google Cloud). Secret Manager is not used because there is nothing to store. | Implemented |
| Dependency management | Version ranges are bounded with upper limits in `pyproject.toml` and the requirements files; no lock files. | Partial |
| Container security | `python:*-slim` base images, non-root user UID 10001, no secrets at build time, `.dockerignore` excludes local data, state and `.env` files. | Implemented and verified (CI builds) |
| Infrastructure security | Uniform bucket-level access and enforced public access prevention on the staging bucket; BigQuery deletion protection; retention limits. | Configured |

## Self-service platform security

The self-service platform (the dashboard and the `platform` CLI) can request cloud infrastructure, so it has its own controls. Details are in [docs/architecture.md](docs/architecture.md#provisioning-workflow-and-trust-boundaries).

| Control | Implementation | Status |
| --- | --- | --- |
| Authentication | Production mode (`PLATFORM_MODE=production`) takes the identity from Streamlit OIDC sign-in and is read-only without it. Demo mode (the default) uses **unauthenticated** identities chosen in the sidebar, and says so on every page. The CLI trusts `--as` or `PLATFORM_USER` on the local machine. | Demo mode implemented and tested; OIDC not tested |
| Authorisation | Roles come from `catalogue/policy.yaml`: team members request; approvers approve but never their own request; production needs two distinct approvers; only platform admins record deployment evidence. Every check runs in `catalog/provisioning.py`, never only in the browser. | Implemented and tested |
| No browser-side execution | The dashboard never runs Terraform, `gcloud` or shell commands, and accepts no commands from users. | Implemented |
| Validation | Strict schema and policy checks (unknown fields, naming, approved projects, regions and principals, retention, public principals blocked, required monitoring and IAM) in the UI, the CLI and CI. YAML is parsed with the safe loader and a size limit. | Implemented and tested |
| Destructive actions | Decommissioning needs the product name typed and a reason, checked by the service; then approval. Datasets use `prevent_destroy`, and data is retained. | Implemented and tested |
| Conflict prevention | One open request per product and environment; serialised writes; per-product Terraform state prefix; workflow concurrency per product and environment. | Implemented (workflow not run) |
| Audit | Append-only audit log: the database rejects updates and deletes. | Implemented and tested |
| Log and secret handling | Logs and audit details are sanitised (tokens, keys, JWTs, URL credentials, secret assignments) before storage and again on display. Settings shows whether secret variables are set, never their values. Terraform state is never read by the dashboard. | Implemented and tested |
| Least-privilege IAM for products | Readers get `dataViewer` and `subscriber`; writers get `dataEditor` and `publisher`; bindings are resource-scoped, and only approved named groups are allowed. | Configured (module validated; not applied) |
| Provisioning credentials | The `provision-data-product` workflow uses Workload Identity Federation with separate plan and apply service accounts, a protected GitHub Environment per target, `master` only, and applies only the saved plan. | Configured; not set up or run |
| Integrations | Cloud Monitoring through Application Default Credentials; GitHub API read-only with an optional server-side token sent only as a header. | Implemented with mocks; not run live |

## Credential management

**Never commit** any of the following:

- Google Cloud credentials, including ADC files (`application_default_credentials.json`) and identity or access tokens
- Service account JSON keys
- GitHub personal access tokens or GHCR tokens
- API keys
- Passwords
- Environment secrets or `.env` files
- Terraform state (`*.tfstate`, `*.tfstate.backup`)
- Terraform plan files (`*.tfplan`), which can contain sensitive values
- Terraform variable files (`*.tfvars`) other than the committed `terraform.tfvars.example`

Current exclusions, reviewed on 16 December 2026:

| Pattern | `.gitignore` | `.dockerignore` |
| --- | --- | --- |
| `.env`, `.env.*` | Yes | Yes (`.env*`) |
| `*.tfstate*` | Yes | Yes |
| `*.tfvars` (except `*.tfvars.example`) | Yes | Yes |
| `*.tfplan` | Yes | **No** (recommended addition) |
| `credentials.json`, `service-account*.json` | Yes | **No** (recommended addition) |
| `.terraform/` | Yes | Yes |
| `var/` (local databases) | Yes | Yes |
| `.git` | n/a | Yes |

Both Dockerfiles copy only named paths, so these gaps do not currently put files into images. The additions are defence in depth.

GitHub secret scanning and push protection are enabled for this repository. If a credential is committed, treat it as compromised: revoke and rotate it immediately (see [Incident response](#incident-response)). Removing it from history does not make it safe again.

## Cloud security

All controls in this section are **configured in Terraform but not deployed**, because billing is not enabled on the project.

| Area | Control |
| --- | --- |
| Cloud Run access | IAM-authenticated invocation only; no `allUsers` or `allAuthenticatedUsers`. Ingress is `INGRESS_TRAFFIC_ALL`, so the URL is reachable but unauthenticated requests are refused. |
| IAM role assignments | See [ARCHITECTURE.md: service accounts and IAM boundaries](ARCHITECTURE.md#service-accounts-and-iam-boundaries). |
| Pub/Sub | `media-ingestion` may publish only to `viewing-events`. `media-dataflow` may consume only `viewing-events-processing` and publish only to `rejected-events`. |
| BigQuery | `media-dataflow` has `dataEditor` on `media_raw` only. Analysts and dbt need separately granted access to `media_analytics`. |
| Artifact Registry | Private repository. The CI publisher should hold `roles/artifactregistry.writer` on that repository only. |
| Cloud Storage | Private staging bucket with uniform bucket-level access, enforced public access prevention and a 14-day object lifecycle. |
| Audit logging | Admin Activity audit logs are on by default. Data Access audit logs are not configured. |
| Security monitoring | Not configured. Security Command Center and log-based security alerts are recommended for anything beyond a sandbox. |

## Software supply chain security

| Control | Status |
| --- | --- |
| Secret scanning and push protection | **Implemented** (GitHub repository setting); a gitleaks history scan is **configured** in `ci.yml` (not yet run on GitHub) |
| GitHub Actions permissions | **Implemented:** workflows declare `contents: read` at the top level; `packages: write` and `id-token: write` are granted only to the jobs that need them; untrusted inputs reach scripts only through `env` (checked by `tests/test_security.py`) |
| Immutable image versions | **Implemented:** every image is tagged `sha-<full commit SHA>`; `latest` is mutable and should not be used for deployment |
| Dependency scanning | **Configured:** `pip-audit` job in `ci.yml` (not yet run on GitHub) |
| Dependabot | **Not implemented:** Dependabot security updates are disabled, and there is no `dependabot.yml` |
| CodeQL | **Not implemented** |
| Container vulnerability scanning | **Configured:** Trivy scans both images in `ci.yml` and fails on fixable critical vulnerabilities (not yet run on GitHub); Artifact Registry scanning is not enabled |
| Software bill of materials (SBOM) | **Not implemented** |
| Artifact provenance | **Not implemented** (for example build provenance attestations) |
| Image signing | **Not implemented** (for example Sigstore cosign) |
| Pinned actions | **Partial:** actions are pinned to major-version tags, not commit SHAs |
| Dependency lock files | **Not implemented:** version ranges are bounded but not locked; the Terraform provider lock file is committed |

## Data security and privacy

- **Synthetic datasets:** the generator produces labels such as `synthetic-7` and `show-3`. Real viewer data must not be sent to this platform. The contract does not detect or anonymise personal information in free-text fields (`viewer_id`, `programme_id`, `region`).
- **Data minimisation:** unknown fields are rejected (`extra="forbid"`), so unexpected attributes such as e-mail addresses are never stored; a test covers this. Rejected records keep a reason, not the payload. Logs record event IDs only.
- **Encryption in transit:** Cloud Run serves HTTPS, and Google Cloud service-to-service traffic is encrypted. Local traffic is plain HTTP on loopback.
- **Encryption at rest:** Google-managed encryption for Pub/Sub, BigQuery and Cloud Storage. Customer-managed keys are not used. Local SQLite files are not encrypted.
- **Data retention:** Pub/Sub 7 days; BigQuery raw partitions 30 days; staging objects 14 days; local SQLite until you delete it.
- **Data deletion:** the [teardown runbook](docs/runbooks/teardown.md) for the cloud; `docker compose down -v` or deleting `var/events.db` locally.
- **Access control:** IAM as described above; the local dashboard opens SQLite read-only.
- **Data governance:** no data classification, DLP scanning or access review process is implemented.

No GDPR, ISO 27001, SOC 2 or other compliance or certification is claimed.

## Threat model

| Threat | Potential impact | Mitigation | Implementation status |
| --- | --- | --- | --- |
| Unauthorised API access | Fake events pollute analytics; cost increase | Cloud Run IAM invoker; no public principal possible; local loopback binding | Configured (cloud); verified (local) |
| Credential exposure | Account or project takeover | No keys used (ADC, OIDC, `GITHUB_TOKEN`); ignore rules; secret scanning and push protection | Implemented |
| Excessive IAM permissions | Wider blast radius if a workload is compromised | Separate service accounts with resource-scoped roles | Configured; not audited |
| Unauthorised provisioning | Unreviewed infrastructure or access grants | Server-side authorisation; separation of duties; two approvers for production; apply only from a protected GitHub Environment | Implemented (local); workflow configured, not run |
| Malicious manifest content | Injection into Terraform or YAML | Strict schema; JSON tfvars and fixed HCL templates; safe YAML loader with a size limit | Implemented and tested |
| Malicious or malformed events | Corrupt data, injection, oversized values | Strict typed contract; bounded string lengths; parameterised SQL; re-validation in consumers | Implemented and tested |
| Denial of service | Unavailability; unexpected cost | Cloud Run maximum of 5 instances; Pub/Sub buffering | Partial: no rate limits, quotas or request size limit |
| Vulnerable dependencies | Remote code execution or data exposure | Bounded version ranges; slim images | Partial: no scanning, Dependabot or lock files |
| Compromised container images | Malicious code deployed | Images built in CI from source; immutable SHA tags; deploy by digest | Partial: no signing, provenance or scanning |
| Infrastructure misconfiguration | Public data or services | Terraform as the single source; `validate` in CI; deletion protection; public access prevention | Partial: no policy-as-code checks (for example tfsec or Checkov) |
| Data leakage | Exposure of payloads or personal data | Synthetic data; payload-free logs and rejects; private bucket | Implemented; no DLP |
| Unexpected cloud expenditure | Financial loss | Bounded Dataflow and Cloud Run scaling; retention limits; teardown runbook; budget alerts (which notify but do **not** stop spending) | Documented; budget not configured in Terraform |

## Incident response

1. **Detection:** GitHub secret scanning alerts, Cloud Monitoring alerts, billing alerts, unexpected CI behaviour or an external report.
2. **Assessment:** confirm the issue, identify the affected components, versions, credentials and data, and record a timeline.
3. **Containment:** remove public access, scale Cloud Run to zero or delete the service, drain or cancel the Dataflow job, or disable the affected workflow.
4. **Credential revocation and rotation:** revoke exposed tokens (`gcloud auth revoke`, GitHub token settings), disable or delete affected service account keys and review IAM bindings and audit logs for misuse.
5. **Remediation:** fix the root cause in code or Terraform through a reviewed change, and rebuild and republish the images.
6. **Recovery:** redeploy from Terraform and a known-good image digest, verify health and data, and resume processing.
7. **Post-incident review:** document impact, causes and follow-up actions, then update this policy, the runbooks and the tests.

## Security limitations

- No cloud control has been verified in a live deployment.
- No rate limiting, request size limit, WAF or per-client authorisation on the API.
- No VPC Service Controls, private Dataflow workers or restricted Cloud Run ingress.
- Dependency, container and secret scanning are configured in CI but have not run on GitHub yet; no code scanning, SBOM, signing or provenance; actions are not pinned by SHA.
- The dashboard's demo mode has **no authentication**: anyone who can reach it can act as any policy identity. Keep it on loopback, or use production mode with OIDC.
- The provisioning store (`var/platform.db`) is a local SQLite file; anyone with file-system access can change it outside the service checks. The audit triggers protect against accidental changes, not a malicious local administrator.
- Deployment evidence is recorded manually by an admin; it is not verified against the GitHub API.
- No branch protection or required reviews on `master`.
- Local services have no authentication and must not be exposed beyond loopback.
- Terraform state is local and unencrypted beyond the file system.
- `.dockerignore` lacks `*.tfplan` and credential-file patterns (defence in depth).
- No independent security review or penetration test has been carried out.
