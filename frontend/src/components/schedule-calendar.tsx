import { useEffect, useMemo, useState } from "react"
import { EventCalendar } from "@/components/reui/event-calendar/event-calendar"
import { EventCalendarContent } from "@/components/reui/event-calendar/event-calendar-content"
import { EventCalendarNav, EventCalendarToolbar } from "@/components/reui/event-calendar/event-calendar-nav"
import type { CalendarEvent, EventCalendarRangeInfo } from "@/components/reui/event-calendar/event-calendar-types"
import { ChannelMark, useBrands } from "@/components/brand"
import { ErrorBlock, Note } from "@/components/states"
import { Card } from "@/components/ui/card"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { get, qs, useApi } from "@/lib/api"
import { londonYmd, TZ } from "@/lib/format"
import { useMediaQuery } from "@/components/split-view"
import type { Page, ScheduleItem } from "@/lib/types"

const MAX_PAGES = 5          // 5 x 200 entries per kind per visible range; the calendar says when it is showing a subset
const COLORS: Record<string, string> = { bbc: "var(--c1)", itv: "var(--c2)", channel4: "var(--c3)", channel5: "var(--c4)", sky: "var(--c5)" }

async function loadRange(from: string, to: string, kind: "tv" | "streaming", signal: AbortSignal, genre: string) {
  const items: ScheduleItem[] = []
  let total = 0
  for (let i = 0; i < MAX_PAGES; i++) {
    const path = `${kind === "tv" ? "/tv/schedule" : "/tv/streaming"}${qs({ date_from: from, date_to: to, genre, limit: 200, offset: i * 200 })}`
    const page = await get<Page<ScheduleItem>>(path, { signal })
    items.push(...page.items)
    total = page.total
    if ((i + 1) * 200 >= page.total) break
  }
  return { items, total }
}

/** TV schedule calendar (ReUI c-event-calendar-1) fed by /tv/schedule and /tv/streaming. Read-only; month, week, day and agenda views;
 *  all dates are rendered in Europe/London. The visible range drives the requests. */
export function ScheduleCalendar({ onSelectProgramme, genres }: { onSelectProgramme: (id: number, episodeId: number) => void; genres: string[] }) {
  const { data: brands } = useBrands()
  const roomy = useMediaQuery("(min-width: 768px)")          // phones start in the agenda list: month-grid chips are too small to tap
  const [range, setRange] = useState<{ from: string; to: string } | null>(null)
  const [genre, setGenre] = useState("")
  const [kind, setKind] = useState<"all" | "tv" | "streaming">("all")
  const [items, setItems] = useState<ScheduleItem[]>([])
  const [truncated, setTruncated] = useState(0)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<Error | null>(null)
  const [tick, setTick] = useState(0)
  const cov = useApi<{ data: { state: string; days: number; kinds: { tv: { complete_days: number } } } }>(range ? `/tvmaze/schedule/coverage?start=${range.from}&end=${range.to}` : null)

  useEffect(() => {
    if (!range) return
    const ctl = new AbortController()
    setLoading(true)
    const kinds = kind === "all" ? (["tv", "streaming"] as const) : ([kind] as const)
    Promise.all(kinds.map((k) => loadRange(range.from, range.to, k, ctl.signal, genre))).then((parts) => {
      const seen = new Set<number>()
      const all = parts.flatMap((p) => p.items).filter((e) => (seen.has(e.episode_id) ? false : (seen.add(e.episode_id), true)))
      setItems(all)
      setTruncated(parts.reduce((n, p) => n + Math.max(0, p.total - p.items.length), 0))
      setError(null)
      setLoading(false)
    }, (e: Error) => { if (e.name !== "AbortError") { setError(e); setLoading(false) } })
    return () => ctl.abort()
  }, [range, genre, kind, tick])

  const events = useMemo<CalendarEvent<ScheduleItem>[]>(() => items.filter((e) => e.broadcast_utc).map((e) => {
    const start = new Date(e.broadcast_utc as string)
    return { id: String(e.episode_id), title: e.programme_name ?? "Untitled", start, end: new Date(start.getTime() + (e.runtime && e.runtime > 0 ? e.runtime : 30) * 60_000),
      color: COLORS[e.broadcaster_id ?? ""] ?? (e.schedule_kind === "streaming" ? "var(--c6)" : "var(--c1)"), readOnly: true, data: e }
  }), [items])

  const onRange = (info: EventCalendarRangeInfo) => {
    const from = londonYmd(info.range.start), to = londonYmd(new Date(info.range.end.getTime() - 1))
    setRange((r) => (r && r.from === from && r.to === to ? r : { from, to }))
  }
  if (error) return <ErrorBlock error={error} retry={() => setTick((t) => t + 1)} />
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-3">
      <div className="flex flex-wrap items-center gap-2">
        <Select value={kind} onValueChange={(v) => v && setKind(v as typeof kind)}>
          <SelectTrigger size="sm" className="w-44" aria-label="Schedule type"><SelectValue>{{ all: "TV and streaming", tv: "Linear TV only", streaming: "Streaming only" }[kind]}</SelectValue></SelectTrigger>
          <SelectContent><SelectItem value="all">TV and streaming</SelectItem><SelectItem value="tv">Linear TV only</SelectItem><SelectItem value="streaming">Streaming only</SelectItem></SelectContent>
        </Select>
        <Select value={genre || "__all"} onValueChange={(v) => setGenre(v === "__all" || v == null ? "" : String(v))}>
          <SelectTrigger size="sm" className="w-40" aria-label="Genre"><SelectValue>{genre || "All genres"}</SelectValue></SelectTrigger>
          <SelectContent><SelectItem value="__all">All genres</SelectItem>{genres.map((g) => <SelectItem key={g} value={g}>{g}</SelectItem>)}</SelectContent>
        </Select>
        <span className="text-muted-foreground text-xs" role="status">{loading ? "Loading schedule…" : `${events.length} broadcasts in view · times in ${TZ}`}</span>
      </div>
      {cov.data && cov.data.data.state !== "complete" && (
        <Note tone="warn">Schedule ingested for {cov.data.data.kinds.tv.complete_days} of {cov.data.data.days} days in this view. Days without data are empty because they have not been fetched yet, not because nothing was broadcast.</Note>
      )}
      {truncated > 0 && <Note tone="warn">Showing the first {events.length} of {events.length + truncated} broadcasts in this range. Switch to week or day view, or filter by genre, to see the rest.</Note>}
      {!loading && !events.length && <Note>No broadcasts are stored for this range. The schedule for these dates may not be ingested yet: this is not a confirmed absence of programmes.</Note>}
      <Card className="w-full overflow-hidden py-0">
        <EventCalendar defaultView={roomy ? "month" : "agenda"} timeZone={TZ} weekStartsOn={1} events={events} loading={loading} onRangeChange={onRange}
          interactions={{ drag: false, resize: false, selectSlot: false }} eventTooltip
          onEventClick={(occ) => { const d = occ.event.data as ScheduleItem | undefined; if (d) onSelectProgramme(d.programme_id, d.episode_id) }}
          renderEvent={({ occurrence }) => {
            const d = occurrence.event.data as ScheduleItem
            return <><ChannelMark name={d.channel ?? ""} brands={brands} size={14} /><span className="truncate font-medium">{d.programme_name}</span></>
          }}
          renderEventTooltip={({ occurrence }) => {
            const d = occurrence.event.data as ScheduleItem
            return <div className="grid gap-0.5 text-xs"><b>{d.programme_name}</b><span>{d.channel ?? "Channel not listed"} · {d.broadcast_time ?? ""}</span><span>{d.genres.join(", ") || "Genre not listed"}</span>{d.episode_title && <span>{d.episode_title}</span>}</div>
          }}
          className="h-[640px] w-full">
          <div className="flex flex-wrap items-center gap-2 p-2"><EventCalendarNav className="min-w-0 flex-1" /><EventCalendarToolbar /></div>
          <EventCalendarContent />
        </EventCalendar>
      </Card>
    </div>
  )
}
