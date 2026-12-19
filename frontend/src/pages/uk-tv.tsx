import { useMemo } from "react"
import { Badge } from "@/components/reui/badge"
import { ChannelMark, useBrands } from "@/components/brand"
import { col } from "@/components/columns"
import { Note, PageHead } from "@/components/states"
import { ServerGrid, type GridQuery } from "@/components/server-grid"
import { StandalonePeriod } from "@/components/standalone-period"
import { get, qs, useApi } from "@/lib/api"
import { periodQuery, useFilters } from "@/lib/filters"
import type { Page, Range1, ScheduleItem } from "@/lib/types"

export default function UkTv() {
  const [f] = useFilters()
  const { data: brands } = useBrands()
  const nets = useApi<{ items: { name: string; kind: string }[] }>("/tv/networks")
  const genres = useApi<{ items: { genre: string }[] }>("/tv/genres")
  const columns = useMemo(() => [
    col<ScheduleItem>("broadcast_date", "Date", undefined, { size: 110 }), col<ScheduleItem>("broadcast_time", "Time", undefined, { size: 80 }),
    col<ScheduleItem>("channel", "Channel", (r) => <span className="flex items-center gap-2"><ChannelMark name={r.channel ?? ""} brands={brands ?? null} size={18} />{r.channel ?? "N/A"}</span>, { size: 160, sortable: false }),
    col<ScheduleItem>("programme_name", "Programme", (r) => <a className="font-medium underline-offset-2 hover:underline" href={`#/programme/${r.programme_id}`}>{r.programme_name ?? "N/A"}</a>, { size: 240, sortable: false }),
    col<ScheduleItem>("episode_title", "Episode", (r) => [r.season != null && r.number != null ? `S${r.season}E${r.number}` : "", r.episode_title ?? ""].join(" ").trim() || "N/A", { size: 200, sortable: false }),
    col<ScheduleItem>("runtime", "Runtime", (r) => (r.runtime ? `${r.runtime} min` : "N/A"), { size: 100, right: true, sortable: false }),
    col<ScheduleItem>("genres", "Genres", (r) => <span className="flex flex-wrap gap-1">{r.genres.slice(0, 2).map((g) => <Badge key={g} variant="outline">{g}</Badge>)}</span>, { size: 170, sortable: false })], [brands])
  const fetchPage = async (g: GridQuery, signal: AbortSignal) => {
    const rng = await get<Range1>(`/analytics/range${periodQuery(f)}`, { signal })
    const p = await get<Page<ScheduleItem>>(`/tv/schedule${qs({ channel: g.filters.channel, genre: g.filters.genre, q: g.search, date_from: rng.range.start_date, date_to: rng.range.end_date, limit: g.limit, offset: g.offset })}`, { signal })
    return { rows: p.items, total: p.total }
  }
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-4">
      <PageHead title="UK Television" description="Linear television broadcasts in the selected period, in Europe/London time." actions={<StandalonePeriod />} />
      <ServerGrid<ScheduleItem> id="uktv" columns={columns} fetchPage={fetchPage} getRowId={(r) => String(r.episode_id)} exportName="uk-tv-schedule" searchLabel="Programme or episode" refreshKey={periodQuery(f)}
        filters={[{ key: "channel", label: "Channel", options: nets.data?.items.filter((n) => n.kind === "tv").map((n) => n.name) ?? [] }, { key: "genre", label: "Genre", options: genres.data?.items.map((x) => x.genre) ?? [] }]}
        exportAllHref={(fm) => `/api/v1/analytics/export${periodQuery(f, { dataset: "schedule", format: fm })}`} />
      <Note>An empty page can mean the schedule for these dates has not been ingested yet; that is not a confirmed absence of broadcasts. Source: TVmaze (CC BY-SA 4.0).</Note>
    </div>
  )
}
