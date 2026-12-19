import { useState } from "react"
import { BroadcasterCard } from "@/components/broadcaster-card"
import { BarTrend } from "@/components/charts"
import { Load } from "@/components/load"
import { StandalonePeriod } from "@/components/standalone-period"
import { Note, PageHead } from "@/components/states"
import { useApi } from "@/lib/api"
import { periodQuery, useFilters } from "@/lib/filters"
import type { Broadcaster, Envelope } from "@/lib/types"

export default function Broadcasters() {
  const [f] = useFilters()
  const [sel, setSel] = useState("")
  const bc = useApi<Envelope<{ items: Broadcaster[]; note: string }>>(`/analytics/broadcasters${periodQuery(f)}`)
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-4">
      <PageHead title="Broadcasters" description="BBC, ITV, Channel 4, Channel 5 and Sky grouped from the channels found in the schedule (verified TVmaze network ids first, then names including regional and HD variants)."
        actions={<StandalonePeriod />} />
      <Load state={bc} rows={1} height={240}>{(b) => {
        const cur = b.data.items.find((x) => x.id === sel)
        const first = b.data.items[0]
        return (
          <>
            {first && <Note tone={first.data_state === "complete" ? "info" : "warn"}>{first.coverage_note}{first.coverage.tv_pct != null ? ` Linear schedule ingested for ${first.coverage.tv_days_ingested} of ${first.coverage.days} days (${first.coverage.tv_pct}%).` : ""}</Note>}
            <div className="grid auto-rows-fr grid-cols-[repeat(auto-fill,minmax(min(100%,260px),1fr))] gap-3">
              {b.data.items.map((x) => <BroadcasterCard key={x.id} b={x} selected={sel === x.id} onSelect={() => setSel(sel === x.id ? "" : x.id)} />)}
            </div>
            {cur && (
              <div className="grid gap-3 lg:grid-cols-2">
                <BarTrend title={`${cur.name}: programmes by genre`} unit=" programmes" layout="horizontal" height={260} period={`${b.range.start_date} to ${b.range.end_date}`} data={cur.genres.map((g) => ({ genre: g.genre, programmes: g.programmes }))} xKey="genre" series={[{ key: "programmes", label: "Programmes" }]} empty="No genre data for this period" source="TVmaze schedule" />
                <div className="rounded-xl border p-4 text-sm"><h3 className="mb-2 font-semibold">Channels and services</h3>
                  <p className="text-muted-foreground mb-1">Linear channels</p><p className="mb-3 break-words">{cur.channels.join(", ") || "None in this period"}</p>
                  <p className="text-muted-foreground mb-1">UK streaming services</p><p className="mb-3 break-words">{cur.streaming_services.join(", ") || "None found"}</p>
                  <p className="text-muted-foreground">{cur.upcoming_programmes} upcoming programmes · {cur.upcoming_broadcasts} upcoming broadcasts</p></div>
              </div>
            )}
            <Note>{b.data.note} Official audience viewers and share come only from audience-measurement sources, never from TVmaze.</Note>
          </>
        )
      }}</Load>
    </div>
  )
}
