/** Response contracts of the existing FastAPI endpoints used by the React views (kept in step with services/tv/*). */
export interface Range { start_date: string; end_date: string; days: number }
export interface Provenance { id: string; source: string; measurement_type: string; refresh_frequency: string; classification: string; updated_at: string | null; available: boolean; note: string | null }
export interface Envelope<T> { range: Range; previous_range: Range | null; granularity: string; timezone: string; demo: boolean; generated_at: string; data: T; provenance: Provenance[]; notice: string | null }

export interface MetricCard {
  id: string; label: string; icon: string; available: boolean; value: number | null; previous: number | null; change_pct: number | null
  unit: string | null; sparkline: number[]; source: string; classification: string; updated_at: string | null; tooltip: string | null; display: string | null; reason: string | null
}
export interface OverviewData {
  cards: MetricCard[]; scheduled_hours: number; previous_scheduled_hours: number | null
  coverage: { first: string | null; last: string | null; days: number }
  genres: { genre: string; broadcasts: number }[]; hour_profile: { hour: number; broadcasts: number }[]
}

export interface Synced { last_successful_sync: string | null; age_seconds: number | null; refresh_interval_seconds: number; stale: boolean }
export interface Source { provider: string; url: string; licence: string; notice: string }
export interface ScheduleItem {
  programme_id: number; programme_name: string | null; episode_id: number; episode_title: string | null; season: number | null; number: number | null
  network: string | null; streaming_platform: string | null; channel: string | null; country: string | null; genres: string[]; language: string | null
  broadcast_date: string | null; broadcast_time: string | null; broadcast_timezone: string; broadcast_utc: string | null; runtime: number | null
  programme_rating: number | null; schedule_kind: "tv" | "streaming"; availability_scope?: string | null; broadcaster_id?: string | null; image: string | null; description: string | null
}
export interface Page<T> { items: T[]; total: number; limit: number; offset: number; source: Source; synced: Synced; timezone?: string }
export interface Programme {
  programme_id: number; programme_name: string; network: string | null; streaming_platform: string | null; country: string | null; genres: string[]
  language: string | null; runtime: number | null; programme_rating: number | null; programme_status: string | null; description: string | null
  image: string | null; source_url: string | null; premiered: string | null; last_updated: string | null
}
export interface Channel {
  channel_id: string; name: string; kind: "tv" | "streaming"; country: string | null; logo: unknown; programmes: number; broadcasts: number
  previous_broadcasts: number | null; scheduled_hours: number; avg_runtime_minutes: number | null; audience_viewers: number | null
  audience_share_pct: number | null; viewing_hours: number | null; peak_hours: number[]; rank: number
}
export interface ChannelsData { items: Channel[]; total: number; limit: number; offset: number; audience_available: boolean }
export interface RankingRow { week: string; country: string; category: string; rank: number; title: string; season_title: string | null; weeks_in_top10: number | null }
export interface StreamingData {
  platforms: Channel[]; total: number
  rankings: { source: string; available: boolean; classification: string; items: RankingRow[]; notice: string; refresh_frequency: string }
}

export interface Broadcaster {
  id: string; name: string; domain: string; logo: { url: string } | null; channels: string[]; channel_count: number | null; programmes: number | null
  broadcasts: number | null; scheduled_hours: number | null; previous_broadcasts: number | null; previous_scheduled_hours: number | null
  change_pct: number | null; upcoming_programmes: number; upcoming_broadcasts: number; genres: { genre: string; programmes: number }[]
  streaming_services: string[]; data_state: "complete" | "partial" | "not_ingested"; coverage_note: string
  coverage: { state: string; tv_pct: number | null; streaming_pct: number | null; days: number; tv_days_ingested: number }
}

export interface ReportedAudience {
  source: { measurement_provider: string; publisher: string; report: string; url: string }; period: { year: number }; available_years: number[]
  unit: string; broadcasters: { name: string; linear_minutes: number; bvod_minutes: number }[]; categories?: { name: string; minutes: number }[]
}
export interface YouTubeLive {
  provider: { state: string; state_label?: string; message: string }; polled_at: string | null; not_audience_note: string
  channels: { key: string; name: string; state: string; total_viewers: number | null; stream_count: number }[]
}
export interface YouTubeHistory {
  granularity: string; labels: string[]; series: { channel: string; name: string; peak: number[]; average: number[]; samples: number[] }[]
  coverage: { first_day: string | null; last_day: string | null; days_with_data: number }; not_audience_note: string
}

export interface IngestionRun {
  run_id: number; started_at: string; finished_at: string | null; trigger: string; status: string; mode: string; programmes: number; episodes: number
  rejected: number; duplicates: number; error: string | null; served_from_cache: number
}
export interface Runs { items: IngestionRun[]; runs: number; succeeded: number; success_rate: number | null }
export interface Quality {
  programmes: number; episodes: number; fields: { field: string; present: number; missing: number; completeness: number | null }[]
  episodes_missing_airstamp: number; orphan_episodes: number; possible_duplicate_names: number
}
export interface Provider { id: string; name: string; source: string; state: string; state_label: string; severity: string; message: string; classification: string; last_success_at: string | null; refresh_frequency: string }
export interface Providers { providers: Provider[]; overall: { state: string; state_label: string; severity: string; message: string } }
export interface Status {
  status: string; upstream: { state: string; requests: number; failed: number; availability: number | null; avg_latency_ms: number | null; p95_latency_ms: number | null }
  sync: Synced; ingestion: { runs: number; succeeded: number; success_rate: number | null }
  recent_requests: { ts: string; endpoint: string; status: number | null; latency_ms: number; ok: number; error: string | null }[]
  cache: { hits: number; misses: number; ttl_seconds: number }
}
export interface Monitoring {
  upstream: { state: string; availability_pct: number | null; avg_latency_ms: number | null; p95_latency_ms: number | null; requests: number; failed: number; rate_limited: number; budget_per_10s: number }
  ingestion: { last_run_status: string | null; last_successful_sync: string | null; records_ingested: { programmes: number; episodes: number }; duplicates_prevented: number; rejected: number }
  cache: { hits: number; misses: number; hit_rate_pct: number | null; stale_served: number }
  endpoints: { endpoint: string; requests: number; failed: number; rate_limited: number; avg_latency_ms: number | null; p95_latency_ms: number | null }[]
  status_codes: Record<string, number>; coverage: { first: string | null; last: string | null; complete: number; failed: number }
}
export interface Range1 { range: Range; timezone: string }
