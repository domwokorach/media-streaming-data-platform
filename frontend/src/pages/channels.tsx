import { useMemo } from "react"
import { BroadcasterCard } from "@/components/broadcaster-card"
import { ChannelMark, useBrands } from "@/components/brand"
import { col, localPage } from "@/components/columns"
import { BarTrend } from "@/components/charts"
import { Load } from "@/components/load"
import { StandalonePeriod } from "@/components/standalone-period"
import { Note, PageHead } from "@/components/states"
import { ServerGrid, type GridQuery } from "@/components/server-grid"
import { get, useApi } from "@/lib/api"
import { periodQuery, useFilters, type Filters } from "@/lib/filters"
import type { Broadcaster, Channel, ChannelsData, Envelope, RankingRow, StreamingData } from "@/lib/types"

const SORT: Record<string, string> = { name: "name", programmes: "programmes", broadcasts: "broadcasts", audience_viewers: "audience" }

function channelColumns(brands: ReturnType<typeof useBrands>["data"], kind: string) {
  return [
    col<Channel>("rank", "#", undefined, { size: 56, sortable: false, right: true }),
    col<Channel>("name", "Name", (r) => <span className="flex items-center gap-2"><ChannelMark name={r.name} brands={brands ?? null} size={20} /><span className="font-medium break-words">{r.name}</span></span>, { size: 220 }),
    col<Channel>("country", "Country", undefined, { size: 80, sortable: false }),
    col<Channel>("programmes", "Programmes", undefined, { size: 110, right: true }),
    col<Channel>("broadcasts", `Scheduled broadcasts`, undefined, { size: 150, right: true }),
    col<Channel>("scheduled_hours", "Scheduled hours", (r) => r.scheduled_hours.toLocaleString("en-GB", { maximumFractionDigits: 1 }), { size: 130, right: true, sortable: false }),
    col<Channel>("audience_viewers", "Audience viewers", (r) => r.audience_viewers ?? "N/A", { size: 130, right: true }),
    col<Channel>("audience_share_pct", "Audience share", (r) => (r.audience_share_pct == null ? "N/A" : `${r.audience_share_pct}%`), { size: 120, right: true, sortable: false, hide: true }),
    col<Channel>("kind", "Type", () => (kind === "tv" ? "TV channel" : "Streaming platform"), { size: 130, sortable: false, hide: true }),
  ]
}

export function ChannelsGrid({ f, kind = "tv" }: { f: Filters; kind?: "tv" | "streaming" }) {
  const { data: brands } = useBrands()
  const columns = useMemo(() => channelColumns(brands, kind), [brands, kind])
  const q = periodQuery(f)
  const fetchPage = async (g: GridQuery, signal: AbortSignal) => {
    if (kind === "tv") {
      const sort = g.sort ? SORT[g.sort] : "broadcasts"
      const r = await get<Envelope<ChannelsData>>(`/analytics/channels${periodQuery(f, { search: g.search, sort, limit: g.limit, offset: g.offset })}`, { signal })
      const rows = g.sort && g.desc && g.sort === "name" ? [...r.data.items].reverse() : r.data.items
      return { rows, total: r.data.total }
    }
    const r = await get<Envelope<StreamingData>>(`/analytics/streaming${q}`, { signal })
    return localPage(r.data.platforms, g, ["name", "country"], { name: (x) => x.name.toLowerCase(), programmes: (x) => x.programmes, broadcasts: (x) => x.broadcasts, audience_viewers: (x) => x.audience_viewers })
  }
  return <ServerGrid<Channel> id={`channels-${kind}`} columns={columns} fetchPage={fetchPage} getRowId={(r) => r.channel_id} exportName={kind === "tv" ? "tv-channels" : "streaming-platforms"} searchLabel={kind === "tv" ? "Search channels" : "Search platforms"}
    exportAllHref={kind === "tv" ? (fm) => `/api/v1/analytics/export${periodQuery(f, { dataset: "channels", format: fm })}` : undefined} refreshKey={q} defaultSort={{ id: "broadcasts", desc: true }} />
}

export function Channels() {
  const [f] = useFilters()
  const bc = useApi<Envelope<{ items: Broadcaster[] }>>(`/analytics/broadcasters${periodQuery(f)}`)
  const ch = useApi<Envelope<ChannelsData>>(`/analytics/channels${periodQuery(f, { limit: 12 })}`)
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-5">
      <PageHead title="Television Channels" description="Channels discovered in the TVmaze schedule, grouped by broadcaster. Channel names are never taken from a fixed list." actions={<StandalonePeriod />} />
      <Load state={bc} rows={1} height={220}>{(b) => (
        <div className="grid auto-rows-fr grid-cols-[repeat(auto-fill,minmax(min(100%,260px),1fr))] gap-3">{b.data.items.map((x) => <BroadcasterCard key={x.id} b={x} />)}</div>
      )}</Load>
      <Load state={ch} rows={1} height={260}>{(c) => (
        <BarTrend title="Scheduled broadcasts per channel" unit=" broadcasts" layout="horizontal" height={320} period={`${c.range.start_date} to ${c.range.end_date}`}
          data={c.data.items.map((x) => ({ name: x.name, broadcasts: x.broadcasts }))} xKey="name" series={[{ key: "broadcasts", label: "Broadcasts" }]} source="TVmaze schedule" />
      )}</Load>
      <ChannelsGrid f={f} />
      <Note>Audience viewers and share are N/A unless a real audience-measurement source has supplied data. Scheduled hours are airtime, not viewing.</Note>
    </div>
  )
}

function rankingColumns() {
  return [
    col<RankingRow>("rank", "Rank", undefined, { size: 70, right: true }),
    col<RankingRow>("title", "Title", (r) => <span className="font-medium break-words">{r.title}</span>, { size: 240 }),
    col<RankingRow>("category", "Category", undefined, { size: 110 }),
    col<RankingRow>("week", "Week", undefined, { size: 110 }),
    col<RankingRow>("season_title", "Season", (r) => r.season_title?.split(": ").slice(1).join(": ") || "N/A", { size: 150, sortable: false }),
    col<RankingRow>("weeks_in_top10", "Weeks in Top 10", (r) => r.weeks_in_top10 ?? "N/A", { size: 130, right: true }),
  ]
}

export function Streaming() {
  const [f] = useFilters()
  const st = useApi<Envelope<StreamingData>>(`/analytics/streaming${periodQuery(f)}`)
  const columns = useMemo(() => rankingColumns(), [])
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-5">
      <PageHead title="Streaming Platforms" description="Streaming services found in the schedule, plus Netflix's published UK Top 10 popularity rankings." actions={<StandalonePeriod />} />
      <h3 className="text-lg font-semibold">Platforms</h3>
      <ChannelsGrid f={f} kind="streaming" />
      <h3 className="text-lg font-semibold">Netflix UK Top 10</h3>
      <Load state={st} rows={1}>{(s) => s.data.rankings.available ? (
        <>
          <Note>{s.data.rankings.notice}</Note>
          <ServerGrid<RankingRow> id="netflix" columns={columns} getRowId={(r) => `${r.week}-${r.category}-${r.rank}`} exportName="netflix-top10" searchLabel="Search titles" selectable={false}
            filters={[{ key: "category", label: "Category", options: [...new Set(s.data.rankings.items.map((r) => r.category))] }, { key: "week", label: "Week", options: [...new Set(s.data.rankings.items.map((r) => r.week))] }]}
            fetchPage={async (g) => localPage(s.data.rankings.items, g, ["title"], { rank: (r) => r.rank, title: (r) => r.title.toLowerCase(), weeks_in_top10: (r) => r.weeks_in_top10, week: (r) => r.week, category: (r) => r.category })} defaultSort={{ id: "rank", desc: false }} />
        </>
      ) : <Note tone="warn">Netflix rankings are not loaded yet (an operator can load them). Nothing is estimated in the meantime.</Note>}</Load>
    </div>
  )
}
