import { useEffect } from "react"
import { EyeIcon, ExternalLinkIcon, RadioIcon, TimerIcon, ZapIcon } from "lucide-react"
import { BarTrend, TrendChart } from "@/components/charts"
import { BrandMark } from "@/components/brand"
import { Load } from "@/components/load"
import { MetricTile } from "@/components/metric-tile"
import { Freshness, YtStatusBadge } from "@/components/status"
import { Note, PageHead } from "@/components/states"
import { Badge } from "@/components/reui/badge"
import { Card } from "@/components/ui/card"
import { Progress } from "@/components/ui/progress"
import { useApi } from "@/lib/api"
import { compact, fmt, londonDateTime } from "@/lib/format"
import type { YouTubeHistory, YtLive, YtLiveChannel } from "@/lib/types"

const FAILED = new Set(["quota_exceeded", "connection_error", "api_key_rejected", "api_access_restricted", "api_key_missing", "disabled", "pending", "synchronising", "unverified"])

function ChannelCard({ c }: { c: YtLiveChannel }) {
  const s = c.streams[0], next = c.scheduled[0]
  return (
    <Card className="min-w-0 gap-3 p-4" aria-label={`${c.name} on YouTube`}>
      <div className="flex min-w-0 items-center gap-3">
        <BrandMark name={c.name} logo={c.logo} size={28} />
        <h3 className="min-w-0 flex-1 text-base leading-tight font-semibold break-words">{c.name}</h3>
        <YtStatusBadge status={c.status} />
      </div>
      {s?.thumbnail_url && (
        <a href={s.url} target="_blank" rel="noreferrer noopener" className="block overflow-hidden rounded-md">
          <img src={s.thumbnail_url} alt={`Thumbnail of live stream: ${s.title}`} loading="lazy" referrerPolicy="no-referrer" className="aspect-video w-full object-cover" />
        </a>
      )}
      {c.streams.map((st) => (
        <div key={st.video_id} className="grid gap-1 text-sm">
          <a className="font-medium break-words underline-offset-2 hover:underline" href={st.url} target="_blank" rel="noreferrer noopener">{st.title}<ExternalLinkIcon className="ml-1 inline size-3" aria-label="opens YouTube" /></a>
          <p className="text-muted-foreground text-xs">
            {!st.viewers_available ? "Viewer count not public for this stream"
              : st.is_current ? <><span className="text-foreground font-semibold tabular-nums">{fmt(st.viewers)}</span> watching now</>
              : <><span className="text-foreground font-semibold tabular-nums">{fmt(st.viewers)}</span> last known{st.observed_at ? `, observed ${londonDateTime(st.observed_at)}` : ""} (not current)</>}
            {st.started_at ? ` · started ${londonDateTime(st.started_at)}` : ""}
          </p>
        </div>
      ))}
      {!s && next && <p className="text-sm">Next: <a className="underline-offset-2 hover:underline" href={next.url} target="_blank" rel="noreferrer noopener">{next.title}</a>{next.scheduled_at ? <span className="text-muted-foreground"> · {londonDateTime(next.scheduled_at)}</span> : null}</p>}
      {!s && !next && <p className="text-muted-foreground text-sm">{c.message}</p>}
      {c.stale && c.status !== "stale" && <Note tone="warn">The latest check failed, so this is the last known state and may be out of date.</Note>}
      <div className="mt-auto flex flex-wrap items-center justify-between gap-2">
        <div className="grid gap-0.5">
          <Freshness at={c.last_checked} label="Last checked" />
          <Freshness at={c.last_successful_check} label="Last successful update" />
        </div>
        {c.url && <a className="text-muted-foreground text-xs underline-offset-2 hover:underline" href={c.url} target="_blank" rel="noreferrer noopener">Official channel</a>}
      </div>
    </Card>
  )
}

export default function YouTube() {
  const live = useApi<YtLive>("/api/youtube/live")
  const hist = useApi<YouTubeHistory>("/analytics/youtube/history")
  // A cold serverless instance may still be on its first poll: re-check every 4 s until every channel has a definite status.
  const checking = live.data?.channels.some((c) => c.status === "pending" || c.status === "synchronising") ?? false
  const { reload } = live
  useEffect(() => {
    if (!checking) return
    const t = window.setTimeout(reload, 4000)
    return () => window.clearTimeout(t)
  }, [checking, live.data, reload])
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-5">
      <PageHead title="YouTube Live" description="Live status and concurrent viewers of official UK news channels on YouTube. Platform-reported, global viewers of individual streams: never UK television audience." />
      <Load state={live} rows={2}>{(l) => {
        const failed = l.channels.some((c) => FAILED.has(c.status))
        const known = l.channels.filter((c) => !FAILED.has(c.status) && c.status !== "stale")
        const streams = known.reduce((n, c) => n + c.stream_count, 0)
        const viewers = known.length && known.some((c) => c.total_viewers != null) ? known.reduce((n, c) => n + (c.total_viewers ?? 0), 0) : null
        const worst = l.channels.find((c) => FAILED.has(c.status))
        return (
          <>
            {failed && worst && <Note tone="warn">{l.diagnostic?.message ?? worst.message}{l.diagnostic?.upstream_status ? ` (YouTube responded ${l.diagnostic.upstream_status}${l.diagnostic.upstream_reason ? `, ${l.diagnostic.upstream_reason}` : ""})` : ""} Channels whose status could not be checked are not shown as "Not live".</Note>}
            <section className="grid grid-cols-[repeat(auto-fill,minmax(min(100%,220px),1fr))] gap-3">
              <MetricTile icon={RadioIcon} label="Active livestreams" value={fmt(streams)} unavailable={!known.length} tone="destructive" sub="Streams live on channels that were checked successfully" />
              <MetricTile icon={EyeIcon} label="Concurrent viewers" value={compact(viewers)} unavailable={viewers == null} tone="info" sub="Platform-reported; not UK TV audience" />
              <MetricTile icon={TimerIcon} label="Last successful check" value={l.last_successful_poll ? londonDateTime(l.last_successful_poll) : "never"} unavailable={!l.last_successful_poll} sub="Europe/London" />
              <MetricTile icon={ZapIcon} label="API quota used" value={`${fmt(l.quota.used)} / ${fmt(l.quota.limit)}`} tone="warning" sub={l.quota.unit} badge={<Badge variant={l.quota.used >= l.quota.guard_at ? "warning-light" : "success-light"}>{Math.round((100 * l.quota.used) / l.quota.limit)}%</Badge>} />
            </section>
            <Progress value={(100 * l.quota.used) / l.quota.limit} aria-label="YouTube API quota used" className="max-w-md" />
            <section className="grid grid-cols-[repeat(auto-fill,minmax(min(100%,300px),1fr))] gap-3">{l.channels.map((c) => <ChannelCard key={c.key} c={c} />)}</section>
            <BarTrend title="Concurrent viewers by channel" description="Right now, channels checked successfully" unit=" viewers" layout="horizontal" height={240}
              data={known.filter((c) => c.total_viewers != null).map((c) => ({ name: c.name, viewers: c.total_viewers }))} xKey="name" series={[{ key: "viewers", label: "Concurrent viewers" }]}
              empty="No channel is live with a public viewer count" source={`${l.attribution} · platform-reported`} />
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
