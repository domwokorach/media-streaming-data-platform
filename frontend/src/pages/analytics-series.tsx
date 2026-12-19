import { useMemo } from "react"
import { CalendarClockIcon, ClockIcon, TrendingUpIcon, UsersIcon } from "lucide-react"
import { BarTrend, DonutChart, TrendChart } from "@/components/charts"
import { col, localPage } from "@/components/columns"
import { Load } from "@/components/load"
import { MetricTile } from "@/components/metric-tile"
import { StandalonePeriod } from "@/components/standalone-period"
import { Note, PageHead } from "@/components/states"
import { ServerGrid } from "@/components/server-grid"
import { useApi } from "@/lib/api"
import { periodQuery, useFilters } from "@/lib/filters"
import { fmt, pct } from "@/lib/format"
import type { Envelope } from "@/lib/types"

interface Point { bucket: string; broadcasts: number; scheduled_hours: number; previous_broadcasts: number | null; average_audience: number | null }
interface Rank { channel: string; kind: string; broadcasts: number; programmes: number; minutes: number; country: string | null }
interface Series {
  points: Point[]; stacked_channels: { channel: string; values: number[] }[]; bucket_keys: string[]
  totals: { broadcasts: number; previous_broadcasts: number | null; change_pct: number | null; scheduled_hours: number; viewing_hours: number | null }
  peak_schedule_bucket: string | null; audience_available: boolean; channel_ranking: Rank[]
  weekdays?: { name: string; broadcasts: number }[]; months?: { name: string; broadcasts: number }[]
}
const TITLES = { weekly: ["Weekly Analytics", "Monday to Sunday schedule activity with week-over-week comparison."], monthly: ["Monthly Analytics", "Daily schedule activity across the month with month-over-month comparison."], yearly: ["Yearly Analytics", "Monthly schedule activity across the year with year-over-year comparison."] } as const

function PeriodAnalytics({ kind }: { kind: keyof typeof TITLES }) {
  const [f] = useFilters()
  const res = useApi<Envelope<Series>>(`/analytics/${kind}${periodQuery(f)}`)
  const cols = useMemo(() => [
    col<Rank>("channel", "Channel", (r) => <span className="font-medium">{r.channel}</span>, { size: 220 }), col<Rank>("kind", "Type", (r) => (r.kind === "tv" ? "TV" : "Streaming"), { size: 100, sortable: false }),
    col<Rank>("broadcasts", "Scheduled broadcasts", undefined, { size: 160, right: true }), col<Rank>("programmes", "Programmes", undefined, { size: 120, right: true }),
    col<Rank>("minutes", "Scheduled hours", (r) => fmt(r.minutes / 60, 1), { size: 140, right: true }), col<Rank>("country", "Country", undefined, { size: 90, sortable: false })], [])
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-5">
      <PageHead title={TITLES[kind][0]} description={TITLES[kind][1]} actions={<StandalonePeriod />} />
      <Load state={res} rows={3}>{(r) => {
        const d = r.data, period = `${r.range.start_date} to ${r.range.end_date}`
        const rows = d.points.map((p) => ({ bucket: p.bucket, broadcasts: p.broadcasts, previous: p.previous_broadcasts, hours: p.scheduled_hours }))
        const top = [...d.stacked_channels].sort((a, b) => b.values.reduce((x, y) => x + y, 0) - a.values.reduce((x, y) => x + y, 0)).slice(0, 6)
        const stacked = d.bucket_keys.map((k, i) => ({ bucket: k, ...Object.fromEntries(top.map((c, j) => [`c${j}`, c.values[i] ?? 0])) }))
        const cmp = r.previous_range != null
        return (
          <>
            {r.notice && <Note tone="bad">{r.notice}</Note>}
            <section className="grid grid-cols-[repeat(auto-fill,minmax(min(100%,220px),1fr))] gap-3" aria-label="Summary">
              <MetricTile icon={CalendarClockIcon} label="Scheduled broadcasts" value={fmt(d.totals.broadcasts)} sub={period} />
              <MetricTile icon={TrendingUpIcon} label="Change vs previous period" value={pct(d.totals.change_pct)} unavailable={d.totals.change_pct == null} tone={(d.totals.change_pct ?? 0) >= 0 ? "success" : "warning"} sub={d.totals.previous_broadcasts != null ? `${fmt(d.totals.previous_broadcasts)} broadcasts in ${r.previous_range?.start_date} to ${r.previous_range?.end_date}` : "No comparison period selected or ingested"} />
              <MetricTile icon={ClockIcon} label="Scheduled hours" value={fmt(d.totals.scheduled_hours, 1)} tone="info" sub="Airtime, not viewing" />
              <MetricTile icon={UsersIcon} label="Viewing hours" value={fmt(d.totals.viewing_hours, 1)} unavailable={d.totals.viewing_hours == null} tone="success" sub={d.audience_available ? "From an audience source" : "No audience measurement source connected"} />
            </section>
            <TrendChart title="Scheduled broadcasts" unit=" broadcasts" period={period} data={rows} xKey="bucket" source="TVmaze schedule" empty="No schedule ingested for this period"
              series={cmp ? [{ key: "broadcasts", label: "This period" }, { key: "previous", label: "Previous period" }] : [{ key: "broadcasts", label: "Broadcasts" }]} />
            <div className="grid gap-3 lg:grid-cols-2">
              <TrendChart title="Scheduled broadcasts by channel" description="Top six channels, stacked" kind="area" unit=" broadcasts" period={period} data={stacked} xKey="bucket" series={top.map((c, j) => ({ key: `c${j}`, label: c.channel }))} source="TVmaze schedule" empty="No channel data for this period" />
              {d.weekdays ? <BarTrend title="Busiest weekdays" unit=" broadcasts" period={period} data={d.weekdays.map((w) => ({ day: w.name.slice(0, 3), broadcasts: w.broadcasts }))} xKey="day" series={[{ key: "broadcasts", label: "Broadcasts" }]} source="TVmaze schedule" />
                : d.months ? <BarTrend title="Broadcasts by month" unit=" broadcasts" period={period} data={d.months.map((m) => ({ month: m.name, broadcasts: m.broadcasts }))} xKey="month" series={[{ key: "broadcasts", label: "Broadcasts" }]} source="TVmaze schedule" />
                : <DonutChart title="Share of broadcasts by channel" unit=" broadcasts" period={period} data={d.channel_ranking.slice(0, 6).map((c) => ({ name: c.channel, value: c.broadcasts }))} source="TVmaze schedule" />}
            </div>
            <ServerGrid<Rank> id={`rank-${kind}`} columns={cols} getRowId={(x) => x.channel} exportName={`${kind}-channels`} selectable={false} searchLabel="Search channels"
              fetchPage={async (g) => localPage(d.channel_ranking, g, ["channel"], { channel: (x) => x.channel.toLowerCase(), broadcasts: (x) => x.broadcasts, programmes: (x) => x.programmes, minutes: (x) => x.minutes })} defaultSort={{ id: "broadcasts", desc: true }} />
            <Note>Audience figures are N/A unless a measurement source supplied them. Schedule counts are TVmaze metadata, not audience counts.</Note>
          </>
        )
      }}</Load>
    </div>
  )
}
export const Weekly = () => <PeriodAnalytics kind="weekly" />
export const Monthly = () => <PeriodAnalytics kind="monthly" />
export const Yearly = () => <PeriodAnalytics kind="yearly" />
