# ADR 0002 — At-least-once delivery and explicit deduplication

Status: accepted.

Decision: use immutable event IDs, durable publish acknowledgement, local unique constraints and a BigQuery deduplication view. Route invalid cloud records and permanent BigQuery insert failures to a sanitized rejection topic.

Trade-off: raw BigQuery may contain duplicates; deduplication costs query compute. Sanitized rejects prevent payload leakage but cannot independently replay an invalid event. Add secure quarantine and replay only with a documented retention/access policy. Do not claim exactly-once processing.
