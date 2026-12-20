# Security Policy

The Media Streaming Data Platform is an independent portfolio project. It serves public, read-only analytics, ingests **synthetic** viewing events and uses no personal data. This policy describes what is implemented, what is only configured and what is not done. It does not claim any compliance certification, and the project has not had an independent security review.

## Contents

- [Supported versions](#supported-versions)
- [Reporting a vulnerability](#reporting-a-vulnerability)
- [Responsible disclosure](#responsible-disclosure)
- [API key and secret management](#api-key-and-secret-management)
- [Environment variable security](#environment-variable-security)
- [Application security controls](#application-security-controls)
- [AWS IAM and network security](#aws-iam-and-network-security)
- [Google Cloud and self-service platform](#google-cloud-and-self-service-platform)
- [Dependency scanning and supply chain](#dependency-scanning-and-supply-chain)
- [Data protection](#data-protection)
- [Incident response](#incident-response)
- [Known limitations](#known-limitations)

## Supported versions

| Version | Supported |
| --- | --- |
| `master` (current, `pyproject.toml` version 0.3.0) | Yes. Fixes land here first |
| Tag `v0.1.0` | Best effort. Fixes are made on `master` |
| Anything older | No |

There is no stable 1.0 release. The live deployment at <https://media-streaming-data-platform.vercel.app/> always runs `master`. Published container images are supported only at their latest `sha-<commit>` tag from `master`.

## Reporting a vulnerability

**Do not report vulnerabilities in public issues, pull requests or discussions.**

1. GitHub private vulnerability reporting (Security tab, **Report a vulnerability**) is the preferred channel. **It is not enabled on this repository today**, so it may be unavailable. Enabling it is a recommended maintainer action.
2. If it is unavailable, open a public issue titled "Security contact request" containing **no** vulnerability details. The maintainer ([@domwokorach](https://github.com/domwokorach)) will arrange a private channel.

Please include the affected component, version or commit, reproduction steps and the potential impact. Do not include real credentials or personal data in a report.

This is a personal project with no service-level commitment. The maintainer will acknowledge reports and agree a disclosure timeline with the reporter on a best-effort basis.

## Responsible disclosure

- Test only against your own local or self-hosted copy. Do not run load tests, denial-of-service, brute-force or automated scanning against the live deployment, and do not attempt to access the maintainer's cloud accounts, storage or data.
- Do not access, modify or exfiltrate data that is not yours, and stop and report if you reach credentials or non-public data.
- Allow reasonable time for a fix before public disclosure. Reporters acting in good faith under these rules will not be pursued.
- The maintainer will credit reporters on request once a fix is released.

## API key and secret management

**Never commit** API keys, cloud credentials or tokens, service-account JSON keys, `.env` files, Terraform state (`*.tfstate*`), plan files (`*.tfplan`) or `*.tfvars` (except `terraform.tfvars.example`).

- **Where secrets live:** server-side environment variables on the host (Vercel project settings, AWS Lambda configuration) or a secret manager. `.env.example` contains only empty placeholders and `.env` is git-ignored.
- **Application keys:** `ADMIN_API_KEY`, `OPERATOR_API_KEY` and `CRON_SECRET` protect write and operator routes. They are compared in constant time, and protected routes **fail closed**: with no key configured they return `401`. Roles are `public < operator < admin`; the cron secret grants refresh-only access. Generate keys with `python -c "import secrets; print(secrets.token_urlsafe(32))"`.
- **Third-party keys:** `YOUTUBE_API_KEY` is read only on the server, sent only to Google, excluded from `repr`, logs and responses (a test searches public responses, log output and front-end source for it). Restrict it in Google Cloud to the YouTube Data API v3. The Brandfetch client ID is public by design; a Brandfetch API key must never be used in this app.
- **Browser:** an operator or admin key entered in the dashboard is held in `sessionStorage` for the tab only and sent as `X-API-Key`. Use it only on devices you trust.
- **Detection:** GitHub secret scanning and push protection are enabled; gitleaks scans the full history in CI; a test (`test_no_credentials_committed`) scans the tree.
- **If a secret is exposed:** treat it as compromised. Revoke and rotate it immediately; removing it from Git history does not make it safe again.

## Environment variable security

- Secrets are **never** baked into container images, build arguments, the React bundle or `vercel.json`; the frontend reads no build-time environment variables, so nothing secret can be compiled into it.
- Boolean safety switches fail safe: `ADMIN_AUTH_REQUIRED=false` is ignored in production (`VERCEL_ENV=production`, AWS Lambda, Cloud Run); `DEMO_MODE_ENABLED` defaults to `false` and synthetic data is gated behind both the flag and a request parameter.
- `BIGQUERY_CREDENTIALS_JSON` (only for hosts without Application Default Credentials) is excluded from `repr`, never logged, and a malformed value raises a generic error that does not echo key material. Prefer workload identity or ADC.
- AWS credentials are never environment variables in this project: Lambda uses its execution role and local development uses a named AWS CLI profile with temporary credentials.
- On AWS Lambda the application keys are passed as `NoEcho` CloudFormation parameters into function environment variables (encrypted at rest). Moving them to SSM Parameter Store or Secrets Manager is recommended before treating the deployment as production.
- The `/api/v1/platform/infrastructure` admin route reports configuration as booleans only, never values.

## Application security controls

| Control | Implementation |
| --- | --- |
| Authorisation | Public read routes; operator and admin routes enforced server-side (the UI only hides links) |
| Input validation | Typed, bounded query parameters (`422` on bad input); parameterised SQL with escaped `LIKE`; Pydantic validation of upstream and uploaded data; strict event contract rejecting unknown fields |
| Rate limiting | Per-client sliding window (default 120/min), stricter limits on writes and failed authentication. State is per instance on serverless |
| Output safety | The UI renders text, not HTML; the React app and the original SPA are covered by tests against `innerHTML` injection; upstream summaries are stored as plain text; image and link URLs must be `https` |
| Headers | Content Security Policy (`script-src 'self'`), `X-Content-Type-Options`, `X-Frame-Options: DENY`, HSTS, `Referrer-Policy: strict-origin-when-cross-origin` |
| CORS | Same-origin by default; explicit allow-list through `CORS_ORIGINS` |
| Logging | Structured JSON with secret-looking values redacted; logs readable only by an admin |
| Upstream calls | HTTPS only, size-capped bodies, timeouts, bounded retries; TVmaze access is an allow-listed adapter, not a proxy; RSS feeds are parsed with DTD and entity rejection |
| Exports | CSV cells starting with `=`, `+`, `-` or `@` are neutralised against spreadsheet formula injection |
| Barb and Ofcom files | Dataset ids never build file paths or S3 keys; workbooks limited to 25 MB and CSV imports to 2 MB; Barb import is idempotent (content hash and ETag); reporting dates are never inferred; the Barb audience read routes are proxied to the Lambda backend so Vercel never needs AWS credentials; the sidecar period file is written only by a person (the function cannot write under `barb/raw/`) |

## AWS IAM and network security

Defined in [infrastructure/aws/identities.yml](infrastructure/aws/identities.yml) and [infrastructure/aws/lambda-api.yml](infrastructure/aws/lambda-api.yml).

- **No root, no long-lived keys.** The AWS root user bootstrapped the identities once and is not used for development or deployment. People sign in with IAM Identity Center and receive temporary credentials from two permission sets: a read-only S3 profile for local development (8-hour sessions) and a deployer profile (4-hour sessions). Delete any permanent access key you no longer need.
- **The deployer cannot escalate.** It can manage only the application CloudFormation stack, its ECR repository, function, log group and execution role in `eu-west-2`. Roles may only be created with the project's permissions boundary, only `AWSLambdaBasicExecutionRole` may be attached, `iam:PassRole` is limited to Lambda, and removing the boundary is denied. Template tests assert each rule.
- **Lambda execution role.** CloudWatch Logs, read on the data bucket, and write only on the processed-cache prefixes and the schedule-archive prefix (`tv/schedule/`). Raw source files cannot be overwritten by the function. No access key exists in the template, image or environment.
- **Bucket privacy.** All four S3 Block Public Access settings are on, there is no bucket policy and default encryption (AES-256) is enabled (checked 20 December 2026). Status endpoints never return the bucket name, profile or credentials, and S3 errors are reduced to short codes.
- **Network exposure.** The Lambda Function URL uses `AuthType NONE` because the read API is public by design; operator, admin and cron routes are authenticated inside FastAPI and fail closed. Transport is HTTPS. The function runs without a VPC, and there is no load balancer or NAT gateway.
- **Cost and abuse.** Per-instance rate limits do not bound total invocations. Use the optional `ReservedConcurrency` cap (it needs a raised account quota), 14-day log retention and an AWS Budget alert.
- **Image.** `python:*-slim` base, ECR scan on push, last three images retained. The Lambda image does not declare a non-root user (the Lambda runtime sandboxes the function); the main API and dashboard images run as UID 10001.

## Google Cloud and self-service platform

The Google Cloud resources (Cloud Run, Pub/Sub, Dataflow, BigQuery, Cloud Storage, IAM) are defined in Terraform and are **configured but not deployed**. Controls in code: IAM-authenticated Cloud Run invocation only (Terraform rejects `allUsers`), separate least-privilege service accounts for ingestion and Dataflow, a private staging bucket with enforced public access prevention, and BigQuery deletion protection.

The self-service platform (Streamlit UI and `platform` CLI) can request infrastructure, so it has its own controls, implemented in `catalog/provisioning.py` and not only in the browser: roles from `catalogue/policy.yaml`, approvers cannot approve their own request, two distinct approvers for production, typed confirmation for decommissioning, an append-only audit log, sanitised logs, safe YAML loading with a size limit, and no Terraform or shell execution from the browser. The provisioning workflow authenticates with Workload Identity Federation and applies only a saved plan from a protected environment; it is configured but has not been run. Details: [docs/architecture.md](docs/architecture.md).

## Dependency scanning and supply chain

| Control | Status |
| --- | --- |
| Dependency vulnerability scanning | `pip-audit` runs in [ci.yml](.github/workflows/ci.yml) and [security.yml](.github/workflows/security.yml) |
| Static analysis | Bandit and CodeQL (Python and JavaScript) in [security.yml](.github/workflows/security.yml) |
| Secret scanning | GitHub secret scanning and push protection are enabled; gitleaks history scan in CI |
| Container scanning | Trivy scans both images and fails on fixable critical vulnerabilities; ECR scan on push for the Lambda image |
| Dependabot version updates | Configured weekly for pip, GitHub Actions, Terraform and Docker. **npm (`frontend/`) is not covered** |
| Dependabot security updates | **Disabled** on the repository (a recommended maintainer action) |
| Workflow permissions | Workflows default to `contents: read`; `packages: write` and `id-token: write` only on the jobs that need them |
| Image versions | Images are tagged `sha-<commit>`; `latest` is mutable and should not be used for deployment |
| Not implemented | SBOM, build provenance, image signing, GitHub Actions pinned by commit SHA (they use major-version tags), Python lock files (versions are bounded, not locked; the frontend has `pnpm-lock.yaml`) |

Known transitive advisories that have no fixed release (for example `orjson` via Apache Beam) are explicitly ignored in CI with a note to remove the ignores when a patched release exists.

## Data protection

- **No personal data.** Ingested events are synthetic (`synthetic-7`, `show-3`). Do not send real viewer data to this platform: the contract does not detect or anonymise personal information in free-text fields.
- **Minimisation.** Unknown event fields are rejected, rejected records keep a reason and not the payload, and logs record event IDs only.
- **Third-party data.** Barb figures are licensed measurement data: only an authorised person should import them, and Barb's terms should be reviewed before redistributing figures publicly. Ofcom, ONS and TVmaze data are attributed under their licences. Scheduled broadcasts are never presented as measured audience, and unavailable audience measurements are shown as N/A rather than estimated.
- **In transit.** All hosted endpoints use HTTPS; local development uses plain HTTP on loopback.
- **At rest.** S3 default encryption (AES-256); Lambda environment variables encrypted at rest; Google-managed encryption on the cloud path. Local SQLite files are not encrypted.
- **Retention and deletion.** Raw livestream samples are kept for 35 days by default (`HISTORY_RETENTION_DAYS`, with daily roll-ups); cloud retention limits are in Terraform. Delete local data by removing `var/`; see [docs/runbooks/teardown.md](docs/runbooks/teardown.md) for the cloud.
- **Compliance.** No GDPR, ISO 27001, SOC 2 or similar certification is claimed.

## Incident response

1. **Detect:** secret scanning alerts, CI failures, monitoring and billing alerts, or an external report.
2. **Contain:** disable public access or the affected route, scale or delete the affected service, or disable the workflow.
3. **Revoke and rotate:** revoke exposed keys and tokens, rotate `ADMIN_API_KEY`, `OPERATOR_API_KEY`, `CRON_SECRET`, `YOUTUBE_API_KEY` or cloud credentials, and review IAM bindings and audit logs.
4. **Fix and recover:** remediate through a reviewed change, rebuild and redeploy a known-good image, verify health and data.
5. **Review:** record the impact and cause, then update this policy, the runbooks and the tests.

## Known limitations

- No independent security review or penetration test.
- Private vulnerability reporting and Dependabot security updates are not enabled on the repository.
- Rate limits and caches are per instance; the Function URL is public and read-only by design, so total invocations are not bounded without a concurrency cap and a budget alert.
- The shared API keys are bearer secrets with no per-user identity or audit trail.
- The self-service demo mode has **no authentication**: anyone who can reach it can act as any policy identity. Keep it on loopback or use production mode with OIDC sign-in (untested).
- The provisioning store (`var/platform.db`) is a local SQLite file; audit triggers guard against accidental, not malicious, local changes.
- Google Cloud controls and the provisioning workflow have not been verified in a live deployment.
- No branch protection or required reviews are enforced on `master`, and no SBOM, signing, provenance or SHA-pinned actions.
- Secrets on AWS Lambda are environment variables, not Secrets Manager.
