# Security and governance

## Implemented controls

- Cloud Run requires IAM invocation by default (no allUsers grant). Local HTTP binds to loopback and has no authentication; do not expose it publicly.
- Separate ingestion and Dataflow service accounts. Topic/subscription-scoped permissions; BigQuery editor scoped to raw dataset; bucket-level staging permissions. Dataflow worker role is project-scoped as required.
- No long-lived service account keys in code; optional GitHub OIDC image publishing.
- Non-root container user, schema validation, no raw event logging, bounded string fields, rejected messages contain only a reason.
- BigQuery raw partition expiry of 30 days; staging object lifecycle 14 days; Pub/Sub retention seven days.
- Explicit BigQuery deletion protection and public-access prevention for staging bucket.

## Threat model / remaining work

| Threat | Control / gap |
| --- | --- |
| Unauthorised ingestion | IAM identity tokens in cloud; add quotas, rate limits and client-specific authorisation |
| Malicious or huge payload | Typed schema; add request size limits at edge |
| Replay / duplicate | Application event ID, local unique key, cloud dbt deduplication; conflicting IDs need explicit quarantine policy |
| Supply chain | CI lint/test/build; add lockfiles, image scanning, SBOM, signed releases and pin actions by commit SHA |
| Sensitive data | Synthetic-only contract by policy; arbitrary string values are not automatically anonymised; add DLP, classification and access review |
| Data exfiltration | Scoped IAM; VPC Service Controls and private workers are not implemented |

Do not commit ADC files, identity tokens, terraform state or real viewer data. Rotate any accidentally committed credential immediately. This is a portfolio sandbox, not an audited or production-approved platform.
