# Observability

Terraform provisions a Cloud Monitoring dashboard and a backlog-age alert (older than five minutes for five minutes). Configure notification channels explicitly. Dashboard metrics are only populated after deploying and sending events.

| Proposed SLI | Initial SLO (not measured) | Measurement |
| --- | --- | --- |
| Ingestion availability | 99.9% | successful valid HTTP requests / valid requests, rolling 30 days |
| Event freshness | 99% within 5 min | warehouse arrival time minus event timestamp; requires arrival timestamp instrumentation |
| API latency | p95 under 500 ms | Cloud Run request latency |

Only the backlog alert is implemented. Backlog age is a proxy, not an end-to-end data freshness measurement. Missing traffic is not evidence of availability. Add latency and error-rate policies, SLO burn-rate alerts and a synthetic heartbeat before production use.
