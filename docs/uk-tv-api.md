# UK TV and streaming API

Interactive documentation: `/docs` (Swagger UI), `/redoc`, schema at `/openapi.json`.
Base path: `/api/v1`. All times are returned as UTC (`broadcast_utc`, `ingested_at`) **and** as
Europe/London (`broadcast_date`, `broadcast_time`, `broadcast_timezone`).

Every response carries TVmaze attribution (`source`). Missing upstream values are returned as `null`; the
platform never invents data.

## Upstream (TVmaze) endpoints used

| TVmaze endpoint | Used for |
|---|---|
| `/schedule?country=GB` | UK television schedule |
| `/schedule/web?country=GB` | UK streaming schedule |
| `/schedule/web?country=` | Global streaming schedule |
| `/search/shows?q=` | Programme search |
| `/shows/{id}`, `/episodes`, `/cast`, `/images` | Programme detail |
| `/updates/shows?since=day` | Incremental refresh of changed programmes |

## Internal endpoints

| Method | Path | Access | Purpose |
|---|---|---|---|
| GET | `/api/v1/tv/schedule` | public | UK TV schedule. Filters: `channel`, `date_from`, `date_to`, `genre`, `q`, `limit` (1-200), `offset` |
| GET | `/api/v1/tv/streaming` | public | Streaming schedule + platform list. Filter `platform` instead of `channel` |
| GET | `/api/v1/tv/programmes` | public | Catalogue. Filters: `q`, `genre`, `network`, `status`, `sort` (`name`/`rating`/`updated`) |
| GET | `/api/v1/tv/programmes/{id}` | public | Detail incl. episodes, cast, images (live, cached, falls back to stored data) |
| GET | `/api/v1/tv/search?q=` | public | Live search; falls back to stored programmes if TVmaze is down |
| GET | `/api/v1/tv/networks` | public | Networks and streaming platforms with counts |
| GET | `/api/v1/tv/genres` | public | Genre distribution |
| GET | `/api/v1/analytics/summary` | public | Dashboard metrics calculated from stored data |
| GET | `/api/v1/analytics/audience-sources` | public | Audience datasets with source, measurement type, refresh frequency, classification |
| GET | `/api/v1/analytics/quality` | public | Field completeness and integrity checks |
| GET | `/api/v1/ingestion/runs` | public | Recent ingestion runs |
| GET | `/api/v1/health` / `/ready` / `/status` | public | Liveness / readiness / upstream, ingestion and cache status |
| POST | `/api/v1/ingestion/refresh?mode=incremental\|full` | **operator, admin** | Trigger an ingestion run |
| GET | `/api/v1/ingestion/cron` | **operator, admin, cron secret** | Vercel Cron variant (GET) |
| GET | `/api/v1/admin/logs` | **admin** | Recent structured logs |
| GET | `/api/v1/providers` | public | Status of TVmaze, ONS, YouTube, BARB and Netflix: one of 11 states, a plain-language message, last success, refresh frequency, source, licence |
| GET | `/api/v1/analytics/youtube/live` | public | Concurrent livestream viewers for BBC News, ITV News, Channel 4 News, 5 News and Sky News (platform-reported; not UK TV audience), quota use, per-stream detail |
| GET | `/api/v1/analytics/youtube/history` | public | Stored daily roll-ups aggregated to `granularity` = day, week, month, quarter or year (`start_date`, `end_date`, `channel`); empty periods stay empty |
| POST | `/api/v1/ingestion/youtube/poll` | **operator, admin** | Poll YouTube now (ignores the local quota pause) |
| GET | `/api/v1/news` | public | RSS headlines (BBC, Sky, Channel 4). Filters: `publisher`, `category`, `limit`, `offset`. 404 when `NEWS_ENABLED=false` |
| GET | `/api/v1/tv/brands` | public | Channel to broadcaster-logo mapping (empty unless `BRANDFETCH_ENABLED`) |
| GET | `/api/v1/analytics/broadcasters` | public | BBC / ITV / Channel 4 / Channel 5 / Sky cards: channels, programmes, broadcasts, N/A audience |
| GET | `/api/v1/platform/info` · `/platform/catalogue` | public | Runtime info; counts per stored dataset |
| GET | `/api/v1/platform/deployments` | **operator, admin** | Deployment history from GitHub (`GITHUB_REPOSITORY`) |
| GET | `/api/v1/platform/infrastructure` | **admin** | Configuration presence (booleans only, never secret values) |

Set `DASHBOARD_PUBLIC=false` to require an API key for every endpoint above except health/readiness.

## Examples

```bash
curl 'http://localhost:8000/api/v1/tv/schedule?channel=BBC%20One&date_from=2026-12-17&limit=5'
curl 'http://localhost:8000/api/v1/tv/programmes?genre=Drama&sort=rating&limit=12'
curl 'http://localhost:8000/api/v1/tv/search?q=eastenders'
curl 'http://localhost:8000/api/v1/analytics/summary'
curl -X POST -H "X-API-Key: $OPERATOR_API_KEY" 'http://localhost:8000/api/v1/ingestion/refresh?mode=full'
```

Schedule item (abridged):

```json
{
  "programme_id": 793, "programme_name": "EastEnders", "episode_id": 3833128,
  "episode_title": "17/12/2026", "network": null, "streaming_platform": "BBC iPlayer",
  "country": "GB", "genres": ["Drama"], "language": "English",
  "broadcast_date": "2026-12-17", "broadcast_time": "06:00", "broadcast_timezone": "Europe/London",
  "broadcast_utc": "2026-12-17T06:00:00Z", "runtime": 29, "programme_rating": 6.8,
  "programme_status": "Running", "description": "...", "image": "https://static.tvmaze.com/...",
  "source_url": "https://www.tvmaze.com/episodes/3833128/...",
  "ingested_at": "2026-12-17T12:18:50Z", "last_updated": "2026-12-13T00:48:28Z"
}
```

## Errors and limits

| Status | Meaning |
|---|---|
| 401 | Missing/invalid API key (also returned when no keys are configured: fail closed) |
| 403 | Valid key, insufficient role (e.g. operator calling an admin endpoint) |
| 404 | Unknown programme |
| 422 | Invalid query parameter (bad date, `limit` out of range, ...) |
| 429 | Rate limit exceeded; honour `Retry-After`. Default 120 requests/min per client; 10/min for writes; 10 failed auth attempts/min |

## Authentication and roles

Send the key as `X-API-Key: <key>` or `Authorization: Bearer <key>`.

| Role | Granted by | Can |
|---|---|---|
| public | no key | read-only endpoints |
| operator | `OPERATOR_API_KEY` or `CRON_SECRET` | + trigger ingestion |
| admin | `ADMIN_API_KEY` | + read logs |

## Audience data and ratings

`programme_rating` is a TVmaze community score (0-10). **It is not an audience viewing figure.** TVmaze
provides no viewing counts. BARB (public and licensed), YouTube and Netflix Top 10 providers are declared in
`services/tv/audience.py` but disabled and unimplemented; enabling the `*_ENABLED` flags only changes their
reported status to `enabled_not_implemented`. No estimated or simulated viewing data is produced.


## Analytics endpoints

All accept: `preset` (`today|yesterday|this_week|last_week|this_month|last_month|last_30_days|last_90_days|this_year|last_year|custom`),
`start_date`/`end_date` (YYYY-MM-DD, Europe/London calendar dates, together), `granularity` (`day|week|month|quarter|year`),
`channel_id`, `region` (`england|scotland|wales|northern-ireland`), `age_group` (`4-15|16-24|25-34|35-44|45-54|55-64|65+`),
`platform`, `metric`, `limit` (1-500), `offset`, `compare` (default true) and `demo` (only when `DEMO_MODE_ENABLED=true`).
Responses use one envelope: `range`, `previous_range`, `granularity`, `timezone`, `demo`, `notice`, `data`, `provenance[]`
(source, measurement type, refresh frequency, classification, updated_at, available).

| Path | Returns |
|---|---|
| `/analytics/overview` | 12 KPI cards: value, previous, `change_pct`, sparkline, source, classification, `updated_at`, tooltip; unavailable = `display: "N/A"` |
| `/analytics/daily` `weekly` `monthly` `yearly` | series with previous-period alignment; weekly adds Monday-Sunday breakdown, monthly adds calendar heatmap and weekly rollup, yearly adds month table and year-over-year (`?year=`) |
| `/analytics/audience` | audience trend and reach for the exact period; `audience_available=false` unless a real source (or demo) supplied data |
| `/analytics/population` `demographics` `regions` | ONS population by nation and BARB-compatible age band; audience splits only if supplied |
| `/analytics/channels`, `/analytics/channels/{id}` | channels discovered from the schedule with search, sort, paging, ranking and per-channel detail |
| `/analytics/streaming` | platform schedule stats plus Netflix UK Top 10 and YouTube statistics (rankings, not viewer counts) |
| `/analytics/market-share` | audience share (if measured) and, separately, schedule share |
| `/analytics/trends` | one metric (`metric=`) with direction |
| `/analytics/range` | resolves a preset to concrete dates |
| `/analytics/export?dataset=channels\|schedule\|trends&format=csv\|json` | download with provenance; CSV cells are neutralised against formula injection |

Protected ingestion endpoints: `POST /ingestion/population/refresh`, `/rankings/refresh`, `/youtube/refresh`, `/backfill` (operator);
`POST /ingestion/audience/import` (admin; CSV body; `source`, `classification` in {Official audience measurement, Historical viewing data},
`measurement_type`).
