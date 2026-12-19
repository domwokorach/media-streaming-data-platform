# Reported UK viewing (Barb / Ofcom)

The dashboard's **Reported UK Viewing** page is a separate read-only view of historical,
published statistics from Ofcom's *Media Nations 2026: UK report* (published 29 July 2026),
which credits Barb as the measurement source.

## Start locally

From the repository root, with Python 3.11–3.13 and dependencies installed:

```bash
python -m pip install -e .
python -m uvicorn services.ingestion.main:app --host 127.0.0.1 --port 8051
```

- Dashboard: http://127.0.0.1:8051/#/reported-audience
- Swagger API: http://127.0.0.1:8051/docs
- Endpoint: http://127.0.0.1:8051/api/v1/audience/reported?year=2025

```bash
curl "http://127.0.0.1:8051/api/v1/audience/reported?year=2025"
```

Select 2022–2025. The API returns 422 for an unsupported year. It returns the date range,
UK geography, age 4+ scope, unit, provenance, and flags distinguishing published data from
live or synthetic data. Six broadcaster groups are available annually; the service-type
breakdown is supplied for 2025 only.

## Data source and access

- [Ofcom Media Nations 2026](https://www.ofcom.org.uk/media-use-and-attitudes/media-habits-adults/media-nations-2026)
- Figure 21 (printed page 26): average daily minutes of linear and broadcaster on-demand
  viewing per person for UK in-home viewing, by broadcaster and year.
- Figure 11 (printed page 19): average daily in-home video-viewing minutes by category in 2025.
- [Barb public data](https://www.barb.co.uk/viewing-data/)

The values are a small, manually verified extract of published rounded figures, not an
automatic feed. Update the snapshot and tests when a new annual report is published, and
review attribution and reuse permissions before expanding publication. No credentials,
scraping, database or API quota are required. The existing DASHBOARD_PUBLIC access policy
still applies. BARB_ENABLED remains separate and does not enable a licensed API.

Do not combine these average minutes per person with programme audience counts, total
viewing hours, YouTube live viewers or synthetic events. Sky on-demand includes NOW in
the original methodology. Rounded broadcaster values must not be summed to claim an
official national total.

## Vercel

After reviewing and applying the patch, commit the changes and redeploy the existing Vercel project. The same endpoint
and dashboard path will be available at your deployed hostname; no new credentials or
environment variables are necessary. This feature does not make any initialisation requests
to Ofcom or Barb.
