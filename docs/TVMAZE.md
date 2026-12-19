# TVmaze integration

The platform uses the public [TVmaze REST API](https://www.tvmaze.com/api) for programme, episode, season, people, credit, artwork and schedule metadata. TVmaze provides **no audience figures**; its ratings are community scores. Official viewers and share must come from an audience-measurement source (for example Barb).

Per-endpoint status: [TVMAZE_COVERAGE.md](TVMAZE_COVERAGE.md). Interactive reference: `/docs` (Swagger) and the **API Explorer** page.

## Licensing and attribution

* **Data**: TVmaze data is licensed [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). Attribution to [tvmaze.com](https://www.tvmaze.com/) is shown in the dashboard footer, on every catalogue page, in API responses (`source`) and at the end of CSV exports. ShareAlike applies to the TVmaze-derived data (exports, stored tables) you redistribute.
* **Software**: the platform code is MIT ([LICENSE.md](../LICENSE.md)). The two licences are separate.
* **Enterprise API**: optional, commercial, not enabled. No enterprise credentials exist or are invented; the public API needs no key.

## Architecture

```
browser ──> /api/v1/tvmaze/*  (allow-listed, validated routes)
              │
         Catalogue ── TTL cache (API_CACHE_TTL; 24 h for /schedule/full and index pages; stale copy on upstream failure)
              │
         TVmazeClient ── HTTPS only, same-host redirects only, timeout, bounded retries, exponential backoff,
              │           Retry-After on 429, shared throttle (TVMAZE_RATE_LIMIT_PER_10S), request log
              ▼
         api.tvmaze.com
   Catalogue ──persist──> SQLite (tv_* tables)     Syncer ── /updates, indexes, schedule coverage ──> same tables
```

* Every endpoint is a row in `services/tv/catalogue.py::SPECS`. Nothing outside that table can be requested (no generic proxy). Ids are bounded integers, dates real calendar dates, free text length-limited, `embed` values come from a fixed vocabulary.
* Embedding uses `embed[]=a&embed[]=b`; embedded lists above 600 items are truncated and flagged (`_embedded_truncated`). The programme page uses **one** embedded request (episodes, seasons, cast, crew, akas, images).
* Related links are followed only if they are `https://api.tvmaze.com/{shows|episodes|people|seasons}/{id}`.
* Responses are sanitised: summaries become plain text; artwork URLs not on a TVmaze host are dropped.
* Errors: 422 invalid parameter, 404 no such record, 429 upstream rate limit (`Retry-After`), 502 upstream failure, 503 integration disabled. Stale cached data is returned with `meta.state = "stale"` and a `Warning` header.
* CORS is closed unless `CORS_ORIGINS` lists origins; only GET and POST are allowed. Sync endpoints need an operator key.

## API (all under `/api/v1/tvmaze`)

| Area | Routes |
|---|---|
| Search | `GET /search?q&type=all\|shows\|people`, `GET /search/resolve?q`, `GET /lookup?imdb\|thetvdb\|tvrage` |
| Schedule | `GET /schedule/tv?date`, `GET /schedule/streaming?date&scope=uk\|global\|all\|country`, `GET /schedule/full`, `GET /schedule/coverage?start&end` |
| Shows | `GET /shows?page`, `/shows/{id}?embed=`, `/shows/{id}/page`, `/episodes`, `/episodebynumber`, `/episodesbydate`, `/alternatelists`, `/seasons`, `/cast`, `/crew`, `/akas`, `/images`; `/alternatelists/{id}[/alternateepisodes]`, `/seasons/{id}/episodes` |
| Episodes | `GET /episodes/{id}?embed=show,guestcast,guestcrew`, `/guestcast`, `/guestcrew` |
| People | `GET /people?page`, `/people/directory`, `/people/{id}?embed=`, `/castcredits`, `/crewcredits`, `/guestcastcredits` |
| Updates | `GET /updates/shows\|people?since=day\|week\|month` |
| Sync (operator) | `POST /sync/updates`, `/sync/index`, `/sync/full-schedule`, `/sync/schedule-range`; `GET /sync/status` |
| Observability | `GET /monitoring`, `GET /endpoints`, `GET /export?dataset=&format=csv\|json` |

`/api/v1/tv/streaming?scope=uk|global|other_local` filters the stored streaming schedule by availability.

### Ambiguous names

`/search/resolve` returns `state=resolved` only when exactly one show has that normalised title. Otherwise `ambiguous` with candidates (id, year, channel); nothing is auto-selected. TVmaze's own best guess is included flagged `verified: false`.

## Schedules: linear, local and global

`tv_episodes.availability_scope`: `uk` (channel country GB), `other_local`, `global` (a streaming service with no country), `unknown`. A global service listed in the UK schedule is **not** treated as confirmed UK availability. Overlapping episode records are deduplicated by TVmaze episode id.

### Coverage

`tv_schedule_coverage` records every (kind, country, date) slice fetched. Reporting never turns "not fetched" into zero: broadcaster cards expose `data_state` = `complete | partial | not_ingested` and null figures when nothing was ingested. When `TV_LAZY_REFRESH=true`, viewing a period backfills up to 5 missing dates per request (oldest first), so repeated views converge; `POST /sync/schedule-range` does the same on demand.

## Incremental synchronisation

* `/updates/*`: compare TVmaze's `updated` epoch with `source_updated`; refresh only held, changed entities (at most `TVMAZE_UPDATES_MAX_REFRESH` per run). Unknown ids are skipped, never bulk-downloaded. Remaining work is checkpointed in `tv_sync_state` and resumed; a 429 stops the run; each id gives up after 5 failed attempts. Changes go to `tv_change_log`; every run to `tv_sync_log`.
* Indexes: `TVMAZE_INDEX_PAGES_PER_RUN` pages per run with a page cursor; 404 past the end resets it. Duplicates are prevented by primary-key upserts and counted.
* The existing daily cron (`/api/v1/ingestion/cron`) continues to refresh the schedule.

## Data dictionary (SQLite)

| Table | Key | Purpose |
|---|---|---|
| `tv_programmes` | programme_id | Shows; plus `source_updated`, `imdb_id`, `thetvdb_id`, `tvrage_id`, `official_site`, `channel_id/kind`, `detail_fetched_at` |
| `tv_episodes` | episode_id | Schedule entries (a broadcast in a window): `schedule_kind`, `channel_id/kind`, `availability_scope`, `broadcaster_id` |
| `tv_show_episodes` | episode_id | Catalogue episodes (whole-show lists, incl. specials) |
| `tv_seasons` | season_id | Seasons |
| `tv_people` | person_id | People, with `source_updated` |
| `tv_credits` | credit_key | cast / crew / guestcast / guestcrew credits (person, programme, episode, character, role, voice, self) |
| `tv_akas` | programme_id, name, country | Alternative titles |
| `tv_images` | owner_type, owner_id, image_id | Show artwork (poster, banner, background, ...) |
| `tv_schedule_coverage` | kind, country, date | Which schedule slices were fetched, and their outcome |
| `tv_sync_state` / `tv_sync_log` / `tv_change_log` | | Checkpoints, run history, change tracking |
| `tv_ingestion_runs` / `tv_api_requests` | | Schedule runs; upstream request log (endpoint template, status, latency) |
| `tv_schema_migrations` | version | Applied migrations (additive only; existing rows preserved) |

Every catalogue row carries `source` (`TVmaze`) and `fetched_at`; ids are TVmaze's. `tv_channels` is created for channel provenance but is not yet populated (channel ids live on programmes and schedule entries). Alternate lists are served on demand and not persisted. BigQuery receives the existing schedule facts/dimensions only; catalogue tables are SQLite-only (see coverage report).

## Images and branding

Artwork comes from `static.tvmaze.com` only (posters, banners, backgrounds, episode stills, people photos), lazily loaded in fixed aspect-ratio boxes with an icon placeholder on missing or failed images. Broadcaster logos remain Brandfetch, broadcaster-level, and are never used as programme art.

## Broadcaster matching

BBC, ITV, Channel 4, Channel 5 and Sky are matched first by verified TVmaze ids (network and web-channel id spaces are separate; ids checked against live schedules), then by alias/rule (regional, HD and `+1` variants). Unknown names get no group. See `services/tv/brands.py`.

## Deployment notes

* **Local**: `python -m uvicorn services.ingestion.main:app --env-file .env --host 127.0.0.1 --port 8051 --reload`.
* **Docker / Cloud Run**: unchanged image; set the variables from `.env.example`. SQLite is per instance; set `BIGQUERY_TV_DATASET` to share the schedule facts.
* **Vercel**: filesystem is ephemeral (`/tmp`), so catalogue tables rebuild on demand per instance. Run `POST /sync/*` from a scheduled job with the cron secret if you want warm data; request counters and caches are per instance.
