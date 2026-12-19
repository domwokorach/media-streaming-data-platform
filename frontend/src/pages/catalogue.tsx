import { useMemo, useState } from "react"
import { Badge } from "@/components/reui/badge"
import { col } from "@/components/columns"
import { ProgrammeDetail } from "@/components/programme-detail"
import { PageHead, Note } from "@/components/states"
import { ServerGrid, type GridQuery } from "@/components/server-grid"
import { SplitView } from "@/components/split-view"
import { get, qs, useApi } from "@/lib/api"
import type { Page, Programme } from "@/lib/types"

const SORT: Record<string, string> = { programme_name: "name", programme_rating: "rating", last_updated: "updated" }

export default function Catalogue() {
  const [sel, setSel] = useState<number | null>(null)
  const genres = useApi<{ items: { genre: string }[] }>("/tv/genres")
  const nets = useApi<{ items: { name: string }[] }>("/tv/networks")
  const columns = useMemo(() => [
    col<Programme>("programme_name", "Programme", (r) => <span className="font-medium">{r.programme_name}</span>, { size: 220 }),
    col<Programme>("network", "Network / platform", (r) => r.network ?? r.streaming_platform ?? "N/A", { size: 150, sortable: false }),
    col<Programme>("country", "Country", undefined, { size: 80, sortable: false }),
    col<Programme>("genres", "Genres", (r) => <span className="flex flex-wrap gap-1">{r.genres.slice(0, 2).map((g) => <Badge key={g} variant="outline">{g}</Badge>)}</span>, { size: 170, sortable: false }),
    col<Programme>("programme_status", "Status", undefined, { size: 110, sortable: false }),
    col<Programme>("programme_rating", "Community rating", (r) => (r.programme_rating == null ? "N/A" : r.programme_rating), { size: 120, right: true }),
    col<Programme>("premiered", "Premiered", undefined, { size: 110, sortable: false }),
    col<Programme>("last_updated", "Updated", (r) => r.last_updated?.slice(0, 10) ?? "N/A", { size: 110, hide: true }),
  ], [])
  const fetchPage = async (q: GridQuery, signal: AbortSignal) => {
    const sort = q.sort ? SORT[q.sort] : "name"
    const p = await get<Page<Programme>>(`/tv/programmes${qs({ q: q.search, genre: q.filters.genre, network: q.filters.network, status: q.filters.status, sort, limit: q.limit, offset: q.offset })}`, { signal })
    const rows = q.sort === "programme_name" && q.desc ? [...p.items].reverse() : p.items    // server sorts ascending; a descending name sort reverses the page
    return { rows, total: p.total }
  }
  return (
    <div>
      <PageHead title="Programme Catalogue" description="Search, filter and sort every stored programme. Select a row to open its details beside the table; drag the divider to resize." />
      <SplitView id="catalogue" primary={
        <ServerGrid<Programme> id="catalogue" columns={columns} fetchPage={fetchPage} getRowId={(r) => String(r.programme_id)} exportName="programmes" searchLabel="Search programmes" pageSize={10}
          filters={[{ key: "genre", label: "Genre", options: genres.data?.items.map((g) => g.genre) ?? [] }, { key: "network", label: "Network", options: nets.data?.items.map((n) => n.name) ?? [] }, { key: "status", label: "Status", options: ["Running", "Ended", "To Be Determined", "In Development"] }]}
          exportAllHref={(f) => `/api/v1/tvmaze/export?dataset=programmes&format=${f}`} onRowClick={(r) => setSel(r.programme_id)} defaultSort={{ id: "programme_name", desc: false }} />
      } secondaryTitle="Programme details" open={sel != null} onClose={() => setSel(null)}
        secondary={sel != null ? <ProgrammeDetail id={sel} /> : <Note>Select a programme to see its details here.</Note>} />
      <p className="text-muted-foreground mt-2 text-xs">The catalogue is not date-filtered. Ratings are TVmaze community scores, not audience measurements. Source: TVmaze (CC BY-SA 4.0).</p>
    </div>
  )
}
