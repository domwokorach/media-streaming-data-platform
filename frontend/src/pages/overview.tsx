import { ActivityIcon, CalendarClockIcon, CircleCheckIcon, ClockIcon, DatabaseIcon, EyeIcon, GaugeIcon, LayersIcon, MonitorPlayIcon, PlugZapIcon, RadioIcon, RadioTowerIcon, ShieldAlertIcon, TimerIcon, TrendingUpIcon, TvIcon, UsersIcon, VideoIcon } from "lucide-react"
import type { ReactNode } from "react"
import { BroadcasterCard } from "@/components/broadcaster-card"
import { BarTrend, RadialScores } from "@/components/charts"
import { Load } from "@/components/load"
import { MetricTile } from "@/components/metric-tile"
import { Note, PageHead, Source } from "@/components/states"
import { StandalonePeriod } from "@/components/standalone-period"
import { useApi } from "@/lib/api"
import { ago, compact, fmt, londonDateTime } from "@/lib/format"
import { periodQuery, useFilters } from "@/lib/filters"
import type { Broadcaster, Envelope, MetricCard, Monitoring, OverviewData, Page, Programme, Providers, ReportedAudience, StreamingData } from "@/lib/types"

const card = (cards: MetricCard[], id: string) => cards.find((c) => c.id === id)
const short = (reason: string | null | undefined) => (reason ? reason.split(/(?<=\.)\s/)[0] : "Unavailable")
const Section = ({ id, title, desc, children }: { id: string; title: string; desc: string; children: ReactNode }) => (
  <section aria-labelledby={id} className="grid grid-cols-[minmax(0,1fr)] gap-3">
    <div><h3 id={id} className="text-base font-semibold">{title}</h3><p className="text-muted-foreground text-sm">{desc}</p></div>{children}
  </section>
)
const grid = "grid grid-cols-[repeat(auto-fill,minmax(min(100%,210px),1fr))] gap-3"

interface Live { provider: { state: string; message: string }; polled_at: string | null; channels: { key: string; name: string; total_viewers: number | null; stream_count: number }[] }

export default function Overview() {
  const [f] = useFilters()
  const q = periodQuery(f)
  const ov = useApi<Envelope<OverviewData>>(`/analytics/overview${q}`)
  const bc = useApi<Envelope<{ items: Broadcaster[] }>>(`/analytics/broadcasters${q}`)
  const st = useApi<Envelope<StreamingData>>(`/analytics/streaming${q}`)
  const rep = useApi<ReportedAudience>("/audience/reported?year=2025")
  const yl = useApi<Live>("/analytics/youtube/live")
  const mon = useApi<Monitoring>("/tvmaze/monitoring")
  const prov = useApi<Providers & { providers: { state: string }[] }>("/providers")
  const cat = useApi<Page<Programme>>("/tv/programmes?limit=1")
  const cards = ov.data?.data.cards ?? []
  const top = st.data?.data.rankings.items.find((r) => r.rank === 1 && r.category.toLowerCase().includes("tv")) ?? st.data?.data.rankings.items.find((r) => r.rank === 1)
  const ytOn = yl.data?.provider.state === "connected"
  const connected = prov.data?.providers.filter((p) => p.state === "connected").length
  const aud = (id: string, label: string, icon: typeof UsersIcon, unit = "") => {
    const c = card(cards, id)
    return <MetricTile key={id} icon={icon} label={label} value={c?.display ?? `${fmt(c?.value)}${unit}`} unavailable={!c?.available} tone="success" sub={c?.available ? `${c.source} · ${c.classification}` : short(c?.reason)} title={c?.reason ?? undefined} />
  }
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-8">
      <PageHead title="UK television and streaming overview" description="Real data from official and public sources. A measurement that no source has supplied shows N/A with the reason; nothing is estimated." actions={<StandalonePeriod />} />

      <Section id="s-aud" title="UK Television Audience" desc="Official audience measurement (for example Barb). TVmaze metadata, Netflix rankings and YouTube viewers are never counted here.">
        <Load state={ov} rows={1}>{(o) => (
          <>
            {o.notice && <Note tone="bad">{o.notice}</Note>}
            <div className={grid}>
              {aud("total_viewers", "Total measured audience reach", UsersIcon)}
              {aud("avg_daily_viewers", "Average daily audience", EyeIcon)}
              {aud("peak_viewers", "Peak audience", TrendingUpIcon)}
              <MetricTile icon={UsersIcon} label="United Kingdom population" value={compact(card(cards, "uk_population")?.value)} unavailable={!card(cards, "uk_population")?.available} sub="Office for National Statistics" />
              {aud("viewing_hours", "Viewing hours", ClockIcon)}
              {aud("population_reach", "Population reach", GaugeIcon, "%")}
            </div>
          </>
        )}</Load>
        <Load state={rep} rows={1} height={220}>{(r) => (
          <BarTrend title={`Published UK viewing, ${r.period.year}`} description="Barb as-viewed, published by Ofcom. A report snapshot, not live" unit=" min/day" stacked period={`Year ${r.period.year}`} height={220}
            data={r.broadcasters.map((b) => ({ name: b.name, linear: b.linear_minutes, bvod: b.bvod_minutes }))} xKey="name" series={[{ key: "linear", label: "Linear" }, { key: "bvod", label: "BVoD (on-demand)" }]} source={`${r.source.measurement_provider} / ${r.source.publisher}, ${r.source.report}`} />
        )}</Load>
      </Section>

      <Section id="s-tv" title="Television and Streaming" desc={ov.data ? `Schedule metadata from TVmaze, ${ov.data.range.start_date} to ${ov.data.range.end_date}.` : "Schedule metadata from TVmaze."}>
        {ov.data && !ov.data.data.comparison?.available && ov.data.data.comparison?.reason && <Note tone="warn">{ov.data.data.comparison.reason}</Note>}
        {ov.data && ov.data.data.schedule_coverage && !ov.data.data.schedule_coverage.complete && ov.data.data.schedule_coverage.missing_days > 0 && (
          <Note tone="warn">{ov.data.data.schedule_coverage.missing_days} day{ov.data.data.schedule_coverage.missing_days === 1 ? "" : "s"} in this period have no schedule loaded yet. Totals cover the loaded days only; the rest fill in automatically.</Note>)}
        <div className={grid}>
          <MetricTile icon={TvIcon} label="Total channels" value={fmt(card(cards, "tv_channels")?.value)} unavailable={!card(cards, "tv_channels")?.available} sub="Discovered in the schedule" />
          <MetricTile icon={MonitorPlayIcon} label="Streaming platforms" value={fmt(card(cards, "platforms")?.value)} unavailable={!card(cards, "platforms")?.available} tone="info" />
          <MetricTile icon={VideoIcon} label="Programme catalogue" value={fmt(cat.data?.total)} unavailable={cat.data == null} sub="Programmes stored" />
          <MetricTile icon={CalendarClockIcon} label="Scheduled broadcasts" value={fmt(card(cards, "broadcasts")?.value)} unavailable={!card(cards, "broadcasts")?.available} sub={`${fmt(ov.data?.data.scheduled_hours, 1)} scheduled hours (airtime, not viewing)`} />
          <MetricTile icon={RadioTowerIcon} label="Netflix UK Top 10: #1" value={top ? top.title : "N/A"} unavailable={!top} tone="warning" sub={top ? `Week of ${top.week}. A popularity ranking, not viewers.` : "Rankings not loaded yet"} />
          <MetricTile icon={LayersIcon} label="Broadcaster groups" value={fmt(bc.data?.data.items.length)} unavailable={!bc.data} tone="info" sub="BBC, ITV, Channel 4, Channel 5, Sky" />
        </div>
        <Load state={bc} rows={1} height={240}>{(b) => (
          <>
            <div className="grid auto-rows-fr grid-cols-[repeat(auto-fill,minmax(min(100%,270px),1fr))] gap-3">{b.data.items.map((x) => <BroadcasterCard key={x.id} b={x} updatedAt={b.provenance[0]?.updated_at ?? null} />)}</div>
            <div className="grid gap-3 lg:grid-cols-2">
              <BarTrend title="Scheduled airtime by broadcaster" description="Airtime, not viewing" unit=" h" period={`${b.range.start_date} to ${b.range.end_date}`} data={b.data.items.filter((x) => x.scheduled_hours != null).map((x) => ({ name: x.name, hours: x.scheduled_hours, previous: x.previous_scheduled_hours }))} xKey="name"
                series={b.data.items.some((x) => x.previous_scheduled_hours != null) ? [{ key: "hours", label: "This period" }, { key: "previous", label: "Previous period" }] : [{ key: "hours", label: "Scheduled hours" }]} empty="No schedule ingested for this period" source={`TVmaze · ${b.data.items[0]?.coverage_note ?? ""}`} />
              <Load state={ov} rows={1} height={240}>{(o) => <BarTrend title="Programme distribution by genre" unit=" broadcasts" layout="horizontal" height={260} period={`${o.range.start_date} to ${o.range.end_date}`} data={o.data.genres.slice(0, 8).map((g) => ({ genre: g.genre, broadcasts: g.broadcasts }))} xKey="genre" series={[{ key: "broadcasts", label: "Broadcasts" }]} source="TVmaze schedule" />}</Load>
            </div>
          </>
        )}</Load>
      </Section>

      <Section id="s-yt" title="YouTube Live" desc="Platform-reported concurrent viewers of UK news livestreams. Not television audience.">
        <Load state={yl} rows={1}>{(l) => (
          <>
            {!ytOn && <Note tone="warn">{l.provider.message} Stored counts are not shown as current figures.</Note>}
            <div className={grid}>
              <MetricTile icon={RadioIcon} label="Active livestreams" value={fmt(l.channels.reduce((n, c) => n + c.stream_count, 0))} unavailable={!ytOn} tone="destructive" />
              <MetricTile icon={EyeIcon} label="Concurrent viewers" value={compact(l.channels.reduce((n, c) => n + (c.total_viewers ?? 0), 0))} unavailable={!ytOn} tone="info" sub="Platform-reported" />
              <MetricTile icon={TimerIcon} label="Last successful refresh" value={l.polled_at ? londonDateTime(l.polled_at) : "never"} unavailable={!l.polled_at} sub="Europe/London" />
            </div>
            <BarTrend title="Viewing breakdown by broadcaster" unit=" viewers" layout="horizontal" height={220} data={ytOn ? l.channels.map((c) => ({ name: c.name, viewers: c.total_viewers })) : []} xKey="name" series={[{ key: "viewers", label: "Concurrent viewers" }]} empty="Provider not connected" source="YouTube Data API v3 · platform-reported" />
          </>
        )}</Load>
      </Section>

      <Section id="s-health" title="Platform Health" desc="Upstream connectivity is reported separately from whether data was actually ingested.">
        <Load state={mon} rows={1}>{(m) => (
          <>
            <div className={grid}>
              <MetricTile icon={ActivityIcon} label="API availability" value={m.upstream.availability_pct == null ? "N/A" : `${m.upstream.availability_pct}%`} unavailable={m.upstream.availability_pct == null} tone="success" sub={`${fmt(m.upstream.requests)} requests sampled`} />
              <MetricTile icon={CircleCheckIcon} label="Ingestion success rate" value={`${card(cards, "ingestion_success")?.value ?? "N/A"}%`} unavailable={!card(cards, "ingestion_success")?.available} tone="success" />
              <MetricTile icon={GaugeIcon} label="API latency" value={`${fmt(m.upstream.avg_latency_ms)} ms`} unavailable={m.upstream.avg_latency_ms == null} tone="info" sub={`P95 ${fmt(m.upstream.p95_latency_ms)} ms`} />
              <MetricTile icon={DatabaseIcon} label="Data freshness" value={ago(card(cards, "freshness")?.value)} unavailable={!card(cards, "freshness")?.available} tone="info" sub="Since the last successful sync" />
              <MetricTile icon={PlugZapIcon} label="Connected providers" value={prov.data ? `${connected} of ${prov.data.providers.length}` : "N/A"} unavailable={!prov.data} sub={prov.data?.overall.state_label} />
              <MetricTile icon={ShieldAlertIcon} label="Failed requests" value={fmt(m.upstream.failed)} tone={m.upstream.failed ? "warning" : "success"} sub={`${fmt(m.upstream.rate_limited)} rate-limit responses`} />
            </div>
            <div className="grid gap-3 lg:grid-cols-3">
              <RadialScores title="Reliability" description="Percentages from live platform measurements" data={[{ key: "api", label: "API availability", value: m.upstream.availability_pct }, { key: "ingest", label: "Ingestion success", value: card(cards, "ingestion_success")?.value ?? null }, { key: "cache", label: "Cache hit rate", value: m.cache.hit_rate_pct }]} footer={<Source>TVmaze upstream monitoring · this server instance</Source>} />
              <div className="min-w-0 lg:col-span-2"><BarTrend title="Response time per endpoint" unit=" ms" layout="horizontal" height={280} data={m.endpoints.slice(0, 8).map((e) => ({ endpoint: e.endpoint, avg: e.avg_latency_ms, p95: e.p95_latency_ms }))} xKey="endpoint" series={[{ key: "avg", label: "Average" }, { key: "p95", label: "P95" }]} empty="No upstream requests yet" source="TVmaze upstream request log" /></div>
            </div>
          </>
        )}</Load>
      </Section>
    </div>
  )
}
