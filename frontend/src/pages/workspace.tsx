import { BarTrend } from "@/components/charts"
import { Load } from "@/components/load"
import { StandalonePeriod } from "@/components/standalone-period"
import { PageHead } from "@/components/states"
import { SplitView } from "@/components/split-view"
import { useApi } from "@/lib/api"
import { periodQuery, useFilters } from "@/lib/filters"
import type { ChannelsData, Envelope, OverviewData } from "@/lib/types"
import { ChannelsGrid } from "./channels"

/** Analytical workspace: charts above, data table below, divider draggable (layout saved locally; stacked on small screens). */
export default function Workspace() {
  const [f] = useFilters()
  const q = periodQuery(f)
  const ov = useApi<Envelope<OverviewData>>(`/analytics/overview${q}`)
  const ch = useApi<Envelope<ChannelsData>>(`/analytics/channels${periodQuery(f, { limit: 12 })}`)
  return (
    <div>
      <PageHead title="Analytics Workspace" description="Charts and the underlying table side by side. Drag the divider to give either more room." actions={<StandalonePeriod />} />
      <SplitView id="workspace" orientation="vertical" minHeight={900} open={false} onClose={() => undefined} secondaryTitle="Channel table"
        primary={
          <div className="grid gap-3 lg:grid-cols-2">
            <Load state={ch} rows={1} height={280}>{(c) => <BarTrend title="Broadcasts per channel" unit=" broadcasts" layout="horizontal" height={300} period={`${c.range.start_date} to ${c.range.end_date}`} data={c.data.items.map((x) => ({ name: x.name, broadcasts: x.broadcasts }))} xKey="name" series={[{ key: "broadcasts", label: "Broadcasts" }]} source="TVmaze schedule" />}</Load>
            <Load state={ov} rows={1} height={280}>{(o) => <BarTrend title="Broadcasts by hour of day" unit=" broadcasts" height={300} period={`${o.range.start_date} to ${o.range.end_date} (London time)`} data={o.data.hour_profile.map((h) => ({ hour: String(h.hour).padStart(2, "0"), broadcasts: h.broadcasts }))} xKey="hour" series={[{ key: "broadcasts", label: "Broadcasts" }]} source="TVmaze schedule" />}</Load>
          </div>}
        secondary={<ChannelsGrid f={f} />} />
    </div>
  )
}
