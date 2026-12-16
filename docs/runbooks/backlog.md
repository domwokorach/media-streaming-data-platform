# Runbook: Pub/Sub backlog age

Trigger: oldest unacknowledged event > 300 seconds for 300 seconds.

1. Confirm subscription, project and time window in Cloud Monitoring. Check whether a Dataflow job is running (the infrastructure deployment does not start one).
2. Inspect Dataflow worker status, logs, throughput, errors and BigQuery quota/schema issues. Check recent deployment and IAM changes.
3. If worker capacity is the bottleneck, increase max workers only after assessing cost. If the sink fails, correct the sink or roll back the deployment. Avoid deleting the subscription or acknowledging unprocessed messages.
4. Verify backlog returns to baseline, query recent BigQuery rows, and run dbt tests. Inspect rejected event count; sanitized records cannot be replayed directly.
5. Document impact, timestamps, mitigation and follow-up actions. Data older than the subscription retention period may be lost.
