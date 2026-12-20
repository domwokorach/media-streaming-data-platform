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

## UK TV API and dashboard security

| Control | Implementation | Verified by |
| --- | --- | --- |
| Authentication | API key (`X-API-Key` / Bearer), constant-time comparison; keys only from environment / secrets manager | `tests/test_tv_api.py` |
| Authorisation (RBAC) | `public` < `operator` (refresh) < `admin` (logs); cron secret = operator only | roles tests |
| Fail closed | No configured key means 401 for protected routes; `ADMIN_AUTH_REQUIRED=false` is ignored in production (`VERCEL_ENV=production`, Cloud Run) | auth-bypass test |
| Public read-only | Dashboard and read endpoints expose no write path and no secrets; `DASHBOARD_PUBLIC=false` requires a key | tests |
| Rate limiting | Per-client sliding window (120/min), writes 10/min, 10 failed auth/min. Per-instance on serverless; add a shared limiter (e.g. Cloud Armor) for strict guarantees | rate-limit tests |
| Input validation | Typed/bounded query parameters (422 on bad input); parameterised SQL with escaped `LIKE`; Pydantic validation of upstream data | injection/validation tests |
| Output safety | Summaries stored as plain text; SPA never uses `innerHTML`; image/link URLs must be `https` | `test_dashboard_never_injects_raw_html` |
| Headers | CSP, `nosniff`, `X-Frame-Options: DENY`, HSTS, `Referrer-Policy: strict-origin-when-cross-origin` (origin only; needed by the logo CDN, external article links use `rel=noreferrer`), request id | header test |
| CORS | Same-origin by default; explicit allow-list via `CORS_ORIGINS` | CORS test |
| Logging | Structured JSON; secret-looking values redacted; logs readable only by admin | log redaction test |
| Secrets | `.env` ignored; `.env.example` has empty placeholders; Terraform creates secret containers only; pattern scan in tests | `test_no_credentials_committed` |
| Dependencies / SAST | `pip-audit`, `bandit`, CodeQL, Dependabot (`security.yml`, `dependabot.yml`) | CI |
| Least privilege | Job service account limited to the `tv` dataset and BigQuery jobs; scheduler can only run that job; container runs non-root | `infrastructure/tv.tf` |

Residual risks: in-memory rate limits and caches are per instance; the shared API keys are bearer secrets (rotate on exposure; no per-user
identity or audit trail); TVmaze content is third-party and is escaped/validated but not otherwise vetted.



### AWS Lambda deployment

| Control | Implementation | Status |
| --- | --- | --- |
| Authentication | The Function URL is public (`AuthType NONE`) because the read API is public; operator/admin/cron routes are authenticated in FastAPI and fail closed. `AWS_LAMBDA_FUNCTION_NAME` counts as production, so `ADMIN_AUTH_REQUIRED=false` is ignored | Implemented and tested (`tests/test_aws_lambda_backend.py`) |
| Least privilege | The execution role has only `AWSLambdaBasicExecutionRole` (logs); no VPC, no data-store permissions | Configured |
| Secrets | Passed as `NoEcho` stack parameters into Lambda environment variables; never in the frontend or image. Move to SSM/Secrets Manager for production | Partial |
| Image | `python:3.11-slim`, ECR scan on push, last 3 images kept | Configured |
| Abuse and cost | Application rate limits per instance; optional `ReservedConcurrency` cap (needs a raised account quota); 14-day log retention | Partial |
| Transport | HTTPS Function URL; Vercel `API_ORIGIN` must be `https` | Implemented |

Residual risks: anyone can call the Function URL directly (read-only by design); per-instance rate limits do not bound total invocations, so set a concurrency cap and an AWS Budget alert.
### TVmaze catalogue

* Upstream requests are HTTPS only; redirects are followed only to https on the same host; response bodies are size-capped; timeouts, bounded retries with exponential backoff, `Retry-After` on 429 and a shared request budget apply.
* The backend is an allow-listed adapter, not a proxy: every route maps to one fixed upstream endpoint; ids, dates, queries, `since` and `embed` values are validated before any request. Related links are followed only when they are `https://api.tvmaze.com/{shows|episodes|people|seasons}/{id}`.
* Upstream summaries are converted to plain text and artwork URLs outside TVmaze hosts are dropped; the UI renders only DOM text nodes.
* Sync endpoints require an operator key; CORS is closed unless `CORS_ORIGINS` is set (GET and POST only); CSV exports neutralise spreadsheet formulas.
* No TVmaze credentials exist (public API). Enterprise access is not configured.

### Analytics additions

| Control | Implementation |
| --- | --- |
| Data integrity | Audience classification is mandatory on every observation; only "Official audience measurement" / "Historical viewing data" can be imported (admin only); rows are validated one by one; synthetic data exists only behind `DEMO_MODE_ENABLED` and a request flag, is bannered in the UI and never persisted |
| Misleading figures | Unavailable metrics are `N/A`; reach is non-additive; population reach needs matching nation and age band; rankings are never presented as viewers |
| Third-party keys | `YOUTUBE_API_KEY` is read from the environment only, sent to Google, and is redacted from logs and request records (tested) |
| Export | CSV cells starting with `=`, `+`, `-`, `@` are prefixed to prevent spreadsheet formula injection; exports carry provenance |
| Heavy jobs | Source refreshes and backfill are operator-only, bounded (31 days per call, 10 MB CSV) and rate limited |
| Supply chain | ONS boundary file is a pinned static asset with attribution; Netflix/ONS downloads are HTTPS-only |
| Demo gating | `?demo=true` returns 403 unless `DEMO_MODE_ENABLED=true` |

### BigQuery credentials

`BIGQUERY_CREDENTIALS_JSON` (only for hosts without Application Default Credentials) is excluded from `repr`, never logged, and a malformed key raises a
generic error that never echoes key material; the sink then degrades to "no warehouse" rather than crashing. The dataset name is validated against
`project.dataset` before it is placed in SQL, and every value in the ranking query is a bound parameter. Grant the key's service account only BigQuery
Data Editor on the `tv` dataset plus Job User on the project, and rotate it. Prefer workload identity (no stored key) wherever the host supports it.

### Data providers and YouTube

| Control | Implementation |
| --- | --- |
| API key secrecy | `YOUTUBE_API_KEY` is read only from the server environment / Secret Manager (Terraform creates an empty `tv-youtube-api-key` container). It is excluded from `repr`, never logged, never in a response (a test searches every public response, the log output and the front-end source for the key), and error messages are built from the Google error *reason*, never the URL |
| Least privilege | The key only needs the YouTube Data API v3 (read-only, public data). Restrict it to that API in Google Cloud and, where possible, to the server's egress IPs |
| Quota abuse | A local quota guard pauses at 90 % of `YOUTUBE_DAILY_QUOTA`, quota errors are not retried, and `POST /ingestion/youtube/poll` needs an operator key. Public reads never call YouTube more than once per interval |
| Channel identity | A channel is trusted only if its handle resolves to a GB channel (the `@5News` handle is a US local station and is rejected) |
| Data separation | Livestream viewers live in their own tables and endpoints and are never mixed into audience observations, reach or market share |
| Provider messages | States and messages are server-generated text, rendered with `textContent`; no upstream text is interpreted as markup |

### Dashboard UI and news

| Control | Implementation |
| --- | --- |
| No HTML injection | No `innerHTML`/`eval` anywhere in `dashboard/web` (tested); all content set via `textContent`; CSP `script-src 'self'` |
| News feeds | Parsed with DTD/entity rejection and a 2 MB cap, markup stripped, links must be https on the publisher's own host, thumbnails never rendered, `rel="noopener noreferrer"`, cached with stale fallback |
| Logo availability | The logo health card reports per-session load/fallback state only; nothing is fetched server-side, because Brandfetch does not permit programmatic CDN access. |
| Logo CDN | `cdn.brandfetch.io` is in `img-src` only when `BRANDFETCH_ENABLED=true`; Brandfetch needs the request origin, so `Referrer-Policy` is `strict-origin-when-cross-origin` (origin only, never path/query). The client ID is public by design; an API key must never be added |
| Admin data | `/platform/infrastructure` (admin) reports configuration as booleans only; `/platform/deployments` needs operator. The UI hides these links without a key, but the server is the control |
| API key in the browser | Kept in `sessionStorage` for the tab only (cleared on close), sent as `X-API-Key`; use it only on devices you trust |
| Exports | CSV cells starting with `=`, `+`, `-`, `@` are neutralised against spreadsheet formula injection |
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
- No branch protection or required reviews on `master`: required checks are enforced by process (merge only when CI and CodeQL pass), not by GitHub.
- Local services have no authentication and must not be exposed beyond loopback.
- Terraform state is local and unencrypted beyond the file system.
- `.dockerignore` lacks `*.tfplan` and credential-file patterns (defence in depth).
- No independent security review or penetration test has been carried out.


## Audience and YouTube integrations

- `YOUTUBE_API_KEY` is read only on the server, sent only to `googleapis.com`, never logged and never returned (tests assert this). Restrict the key to the YouTube Data API v3 in Google Cloud.
- `POST /api/audience/import` requires the admin role, caps the body at 2 MB, validates every parameter, and uses parameterised SQL only.
- Barb's site is not scraped and no undocumented endpoint is called. Review Barb's terms before redistributing imported figures publicly.
- YouTube thumbnails are accepted only from `i.ytimg.com` and the page CSP allows only that host for them; external links use `rel="noreferrer noopener"`.
- Missing or failed data is reported as such (`null`, `unavailable`, explicit status); no figure is estimated, simulated or defaulted to zero.

## AWS S3, IAM and the Ofcom / Barb pipeline

- **No root, no long-lived keys.** `infrastructure/aws/identities.yml` defines two IAM Identity Center permission sets that issue temporary credentials (`aws sso login`): `MediaPlatformS3ReadOnly` (8 h; `s3:GetObject` and `s3:ListBucket` on the data bucket only) for local development and `MediaPlatformDeployer` (4 h) for deployment. The AWS root login was used once to bootstrap these identities and is not used for development or deployment. Delete any permanent access key you no longer need (for example a `[default]` profile in `~/.aws/credentials`).
- **The deployer cannot escalate.** It manages only the `media-platform-lambda` stack, its ECR repository, function, log group and execution role, in `eu-west-2`. Roles may only be created with the permissions boundary `media-platform-lambda-boundary`; only `AWSLambdaBasicExecutionRole` may be attached; `iam:PassRole` is limited to Lambda; removing the boundary is explicitly denied. Template tests assert each of these.
- **Lambda execution role.** Created by the stack: CloudWatch Logs (basic execution), read on the bucket, and write only on `processed/ofcom/` and `barb/processed/`. The raw files (bucket root, `barb/raw/`) cannot be overwritten by the function. No access key exists in the template, image or function environment; Boto3 uses the role.
- **The bucket stays private.** Verified 20 December 2026: all four Block Public Access settings on, no bucket policy, owner-only ACL, default AES-256 encryption. Nothing in the stack changes it. `GET /api/v1/ingestion/s3/status` and `/api/v1/ofcom/status` never return the bucket name, profile or credentials (tests assert this); S3 errors are reduced to short codes.
- **Untrusted input.** Dataset ids never build a file path or object key (names come from the registry), Excel workbooks are size-limited (25 MB) and read in read-only mode, the Barb CSV is limited to 2 MB and verified before import, and the import is idempotent (content hash + ETag) with explicit `replace` for revisions. CodeQL `py/path-injection` was found and fixed in the cache layer during development.
- **Operator actions.** `POST /api/v1/ofcom/refresh`, `/api/v1/ingestion/s3/barb/import` and `/barb/inspect` require the operator role and are rate limited with the other write routes.
- **Data integrity.** Barb reporting dates are never inferred (the CSV states none); without confirmed dates nothing is imported and the dashboard reports the data as unavailable. Barb data is labelled historical, never real-time.

