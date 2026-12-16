# Architecture

```mermaid
flowchart TD
    G[Synthetic generator] --> A[FastAPI ingestion]
    A -->|local| L[(SQLite inbox)]
    L --> W[Local batch worker]
    W --> S[(SQLite analytical table)]
    S --> Q[Local SQL report]
    A -->|cloud| P[Pub/Sub subscription]
    P --> D[Apache Beam / Dataflow]
    D --> B[(BigQuery raw events)]
    D --> R[Rejected event topic]
    B --> M[dbt views and tests]
    D -. staging .-> C[Private Cloud Storage bucket]
    P -. metrics .-> O[Cloud Monitoring]
    A -. metrics .-> O
```

**Contract:** `event_id` is immutable and globally unique; retries should reuse the same ID. Timestamp is UTC; the API responds 202 only after the configured publisher acknowledges. Publication timeout leaves outcome uncertain, so retry with the same ID. HTTP 202 does not promise analytical availability.

**Delivery:** local worker atomically drains the SQLite inbox and deduplicates via primary key. Cloud processing is at-least-once; Dataflow uses event IDs for source deduplication and dbt deduplicates raw rows. No claim of exactly-once end-to-end semantics. Conflicting event payloads for the same ID are invalid by contract; cloud and local resolution can differ.

**Scaling:** Cloud Run scales within 0–5 instances; Dataflow workers bounded at 1–2; Pub/Sub decouples producers from consumers. Regional managed services improve resilience but do not demonstrate a measured availability target. SQLite is a local single-node convenience, not a distributed emulator. No multi-region DR.

**Data products:** daily programme viewership, starts, watch duration, playback errors and ad impressions. Unique viewers means distinct synthetic IDs with a playback start. The generator creates independent events rather than realistic session sequences; retention and concurrent viewing cannot be inferred reliably.
