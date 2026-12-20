/** Ofcom Analytics: API types and unit-aware formatting. Values are shown exactly as published, with their unit and year. */
import { compact, fmt } from "./format"

export interface OfcomPeriod { first: number; last: number; granularity: string; basis: string; label: string }
export interface OfcomFreshness {
  state: "current" | "stale" | "unavailable"; ingested_at: string | null; checked_at: string | null; age_seconds: number | null
  checked_age_seconds: number | null; source_last_modified: string | null; source_old?: boolean; latest_year: number | null; error: string | null
}
export interface OfcomAttribution { publisher: string; text: string; licence_note: string; classification: string; is_audience_measurement: boolean; notice: string }
export interface OfcomMeta {
  dataset_id: string; title: string; sector: string; status: string; attribution: OfcomAttribution; reporting_period: OfcomPeriod
  freshness: OfcomFreshness; unit_note: string; notes: string[]; issues: { errors: number; warnings: number }
}
export interface OfcomEnvelope<T> { datasets: OfcomMeta[]; data: T; classification: string; is_audience_measurement: boolean; notice: string; warnings: string[] }
export interface OfcomKpi {
  id: string; label: string; year: number; value: number; previous: number | null; units: string | null; change: number | null; change_pct: number | null
  dataset_id?: string; sector?: string; price_base?: number | null; unit_inferred?: boolean; chart?: string; metric?: string
}
export interface Point { year: number; value: number }
export interface OfcomSummary {
  id: string; key: string; format: string; sector: string; title: string; description: string; status: string; expected_columns: string[]
  reporting_period: OfcomPeriod | null; freshness: OfcomFreshness; rows: number | null; size_bytes: number | null
  attribution: OfcomAttribution | null; issues?: { errors: number; warnings: number }
}
export interface OfcomOverview { kpis: OfcomKpi[]; datasets: OfcomSummary[] }
export interface TvData {
  kpis: OfcomKpi[]; charts: { metric: string; chart: string; units: string; price_base: number | null }[]; selected: { metric: string; chart: string; units: string; price_base: number | null }
  series: { channel_type: string; breakdown: string; points: (Point & { nominal: number | null })[] }[]; latest_year: number; price_note: string; source_notes: string[]
}
export interface RadioData {
  unit: string; unit_basis: string; price_basis: string; segments: string[]; series: { segment: string; points: Point[] }[]
  summary: { segment: string; value: number | null; previous: number | null; change: number | null; change_pct: number | null }[]
  latest_year: number; previous_year: number | null; reconciliation: { years_checked: number; mismatched_years: number[] }
}
export interface PsbData {
  scope: string; time_of_day: string; available: { hours_spend: boolean; spend_by_source: boolean }
  kpis?: OfcomKpi[]; channels?: string[]; genres?: string[]; latest_year?: number
  units?: { hours: string; spend: string; spend_basis: string; price_basis: string }
  hours_by_channel?: { channel: string; points: Point[] }[]; spend_by_channel?: { channel: string; points: Point[] }[]
  hours_by_genre?: { genre: string; points: Point[] }[]; spend_by_genre?: { genre: string; points: Point[] }[]
  top_sub_genres?: { genre: string; sub_genre: string; hours: number }[]
  reconciliation?: { groups_checked: number; mismatch_count: number }
  spend_by_source?: { unit: string; unit_basis: string; price_basis: string; kpis: OfcomKpi[]; series: { chart: string; type: string; points: Point[] }[] }
}
export interface TelecomsSeries { title: string; legend: string; breakdown: string; unit: string | null; sector: string; metric: string; first_year: number | null; last_year: number | null; categories: string[] }
export interface TelecomsData {
  kpis: OfcomKpi[]; sectors: string[]; series: TelecomsSeries[]; latest_year: number
  selected: (TelecomsSeries & { source_note: string | null }) | null; points: Point[]; categories: { category: string; value: number }[]
}
export interface SchemaColumn { name: string; declared: string | null; observed: Record<string, number>; nulls: number; null_pct: number | null; distinct: number | null; distinct_capped: boolean; min: number | null; max: number | null }
export interface SchemaIssue { level: "error" | "warning" | "info"; code: string; message: string; count: number; examples: string[] }
export interface OfcomDataset {
  dataset: OfcomMeta; key: string; format: string; sample: Record<string, string>[]; source: { size_bytes: number; last_modified: string | null }
  schema: { expected: { name: string; kind: string; required: boolean }[]; columns: SchemaColumn[]; rows: number; issues: SchemaIssue[]; sheet?: string | null }
  processing: { seconds: number; rows_read: number } | null
}

/** Money and quantities from their published unit: "£" is whole pounds, "£000" thousands, "£m" millions, "£bn" billions. */
export function formatValue(value: number | null | undefined, units: string | null | undefined): string {
  if (value == null) return "N/A"
  const u = (units ?? "").trim()
  if (u === "£") return `£${compact(value)}`
  if (u === "£000") return `£${compact(value * 1_000)}`
  if (u === "£m") return `£${fmt(value, 0)}m`
  if (u === "£bn") return `£${fmt(value, 1)}bn`
  if (u === "hours") return `${compact(value)} h`
  if (u === "%") return `${fmt(value, 1)}%`
  return u ? `${fmt(value, value % 1 ? 1 : 0)} ${u}` : fmt(value, value % 1 ? 1 : 0)
}

/** Full-precision tooltip/axis value: the chart already prints the unit once, so this is the number only. */
export const plain = (v: number) => v.toLocaleString("en-GB", { maximumFractionDigits: 1 })

/** Wide chart rows: one row per year, one column per series. Gaps stay null; nothing is interpolated. */
export function wide<K extends string>(series: ({ points: Point[] } & Record<K, string>)[], key: K, max = 8): { rows: Record<string, string | number | null>[]; keys: { key: string; label: string }[] } {
  const latest = (s: { points: Point[] }) => s.points.length ? s.points[s.points.length - 1].value : 0
  const chosen = [...series].sort((a, b) => Math.abs(latest(b)) - Math.abs(latest(a))).slice(0, max)
  const keys = chosen.map((s, i) => ({ key: `s${i}`, label: String(s[key]) }))
  const years = [...new Set(chosen.flatMap((s) => s.points.map((p) => p.year)))].sort((a, b) => a - b)
  const rows = years.map((year) => ({ year: String(year), ...Object.fromEntries(chosen.map((s, i) => [`s${i}`, s.points.find((p) => p.year === year)?.value ?? null])) }))
  return { rows, keys }
}

export function freshnessLabel(f: OfcomFreshness): { text: string; tone: "success-light" | "warning-light" | "outline" } {
  if (f.state === "unavailable") return { text: "No data", tone: "outline" }
  if (f.state === "stale") return { text: f.error ? `Stale · source check failed (${f.error})` : "Stale · not re-checked recently", tone: "warning-light" }
  return { text: "Current · verified against source", tone: "success-light" }
}

export interface S3Import { period_type: string; period_start: string; period_end: string; channels: number; imported_at: string; sha256: string; revision: boolean }
export interface S3BarbStatus {
  id: "barb"; title: string; key: string; kind: "audience"; attribution: string; classification: string; persistence: "s3" | "local-disk-only"
  state: string; imports: S3Import[]; error: string | null; awaiting?: string
  object: { size_bytes: number; last_modified: string | null; imported: boolean } | null
  last_run: { status: string; message?: string; at: string } | null
  definitions?: { measurement: string; universe: string; universe_size: number | null; period_type: string; reach: string; share: string; minutes: string; latest_period: { start: string; end: string }; historical: string }
}
export interface S3Status {
  region: string; access: string; private_bucket: boolean; check_interval_seconds: number; notice: string
  sources: (S3BarbStatus | (OfcomSummary & { kind: "industry-statistics" }))[]
}
export const BARB_STATE: Record<string, { label: string; tone: "success-light" | "warning-light" | "destructive-light" | "outline" }> = {
  imported: { label: "Imported", tone: "success-light" }, not_imported: { label: "Not imported", tone: "outline" },
  needs_period: { label: "Needs reporting dates", tone: "warning-light" }, changed_since_import: { label: "Changed since import", tone: "warning-light" },
  rejected: { label: "Rejected (failed verification)", tone: "destructive-light" }, conflict: { label: "Conflicts with an imported period", tone: "warning-light" },
  source_unavailable: { label: "S3 unavailable", tone: "destructive-light" }, imported_source_unavailable: { label: "Imported · S3 unavailable now", tone: "warning-light" },
}
