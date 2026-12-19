import { EyeIcon, RadioIcon, TimerIcon, ZapIcon } from "lucide-react"
import { BarTrend, TrendChart } from "@/components/charts"
import { Load } from "@/components/load"
import { MetricTile } from "@/components/metric-tile"
import { Note, PageHead } from "@/components/states"
import { Badge } from "@/components/reui/badge"
import { Card } from "@/components/ui/card"
import { Progress } from "@/components/ui/progress"
import { useApi } from "@/lib/api"
import { compact, fmt, londonDateTime } from "@/lib/format"
import type { YouTubeHistory } from "@/lib/types"

interface Live {
  provider: { state: string; state_label?: string; message: string }; polled_at: string | null; not_audience_note: string; attribution: string
  channels: { key: string; name: string; state: string; message?: string; total_viewers: number | null; stream_count: number; url?: string }[]
  quota: { used: number; limit: number; guard_at: number; resets_at: string; unit: string }
}

export default function YouTube() {
  const live = useApi<Live>("/analytics/youtube/live")
  const hist = useApi<YouTubeHistory>("/analytics/youtube/history")
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-5">
      <PageHead title="YouTube Live" description="Concurrent viewers of official UK news livestreams. Platform-reported by YouTube; these are never UK television audience figures." />
      <Load state={live} rows={2}>{(l) => {
        const on = l.provider.state === "connected"
        const streams = l.channels.reduce((n, c) => n + c.stream_count, 0)
        const viewers = on ? l.channels.reduce((n, c) => n + (c.total_viewers ?? 0), 0) : null
        return (
          <>
            {!on && <Note tone="warn">{l.provider.message} Stored viewer counts are not shown as current figures while the provider is not connected.</Note>}
            <section className="grid grid-cols-[repeat(auto-fill,minmax(min(100%,220px),1fr))] gap-3">
              <MetricTile icon={RadioIcon} label="Active livestreams" value={fmt(streams)} unavailable={!on} tone="destructive" sub="Streams currently live on the five channels" />
              <MetricTile icon={EyeIcon} label="Concurrent viewers" value={compact(viewers)} unavailable={!on} tone="info" sub="Platform-reported; not UK TV audience" />
              <MetricTile icon={TimerIcon} label="Last successful refresh" value={l.polled_at ? londonDateTime(l.polled_at) : "never"} unavailable={!l.polled_at} sub="Europe/London" />
              <MetricTile icon={ZapIcon} label="API quota used" value={`${fmt(l.quota.used)} / ${fmt(l.quota.limit)}`} tone="warning" sub={l.quota.unit} badge={<Badge variant={l.quota.used >= l.quota.guard_at ? "warning-light" : "success-light"}>{Math.round((100 * l.quota.used) / l.quota.limit)}%</Badge>} />
            </section>
            <Progress value={(100 * l.quota.used) / l.quota.limit} aria-label="YouTube API quota used" className="max-w-md" />
            <div className="grid gap-3 lg:grid-cols-2">
              <BarTrend title="Viewing breakdown by broadcaster" description="Concurrent viewers right now" unit=" viewers" layout="horizontal" height={260} data={on ? l.channels.map((c) => ({ name: c.name, viewers: c.total_viewers })) : []} xKey="name"
                series={[{ key: "viewers", label: "Concurrent viewers" }]} empty="Provider not connected: no current viewer figures" source={`${l.attribution} · platform-reported`} />
              <Card className="min-w-0 p-4"><h3 className="mb-2 text-sm font-medium">Channels</h3>
                <ul className="grid gap-2 text-sm">{l.channels.map((c) => (
                  <li key={c.key} className="flex flex-wrap items-center justify-between gap-2"><span>{c.name}</span>
                    <span className="flex items-center gap-2"><Badge variant={on && c.stream_count ? "success-light" : "outline"}>{on ? (c.stream_count ? `${c.stream_count} live` : "Not live") : "Unavailable"}</Badge><span className="w-16 text-right tabular-nums">{on ? compact(c.total_viewers) : "N/A"}</span></span></li>))}</ul>
              </Card>
            </div>
            <Note>{l.not_audience_note}</Note>
          </>
        )
      }}</Load>
      <Load state={hist} rows={1} height={260}>{(h) => (
        <TrendChart title="Livestream viewing trend" description="Daily peak concurrent viewers per channel" unit=" viewers" period={h.coverage.first_day ? `${h.coverage.first_day} to ${h.coverage.last_day} (${h.coverage.days_with_data} days with data)` : undefined}
          data={h.labels.map((l, i) => Object.fromEntries([["day", l], ...h.series.map((s) => [s.channel, s.peak[i] ?? null])]))} xKey="day" series={h.series.map((s) => ({ key: s.channel, label: s.name }))} empty="No livestream samples stored yet" source="YouTube Data API v3 · platform-reported" />
      )}</Load>
    </div>
  )
}
