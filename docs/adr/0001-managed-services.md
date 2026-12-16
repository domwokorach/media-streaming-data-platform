# ADR 0001 — Prefer managed GCP services

Status: accepted for this portfolio design.

Context: small team wants an event-driven analytical platform without operating clusters.

Decision: Cloud Run, Pub/Sub, Dataflow and BigQuery; Terraform for infrastructure; dbt for analytical views. SQLite offers a no-billing local development path.

Alternatives: GKE/Kafka offer greater control but add operational burden; direct Pub/Sub-to-BigQuery is simpler but lacks custom processing. Dataflow is optional because its ongoing worker costs are significant for a portfolio.

Consequences: managed service dependencies and cloud-specific IAM; local tests do not establish cloud compatibility. Revisit if processing needs can be met by a simpler subscription.
