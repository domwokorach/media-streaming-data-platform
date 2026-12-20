import { GlobeIcon, PercentIcon, UsersIcon } from "lucide-react"
import { BarTrend, DonutChart } from "@/components/charts"
import { Load } from "@/components/load"
import { MetricTile } from "@/components/metric-tile"
import { Note, PageHead } from "@/components/states"
import { useApi } from "@/lib/api"
import { compact, fmt } from "@/lib/format"
import { periodQuery, useFilters } from "@/lib/filters"
import { Freshness } from "@/components/status"
import type { Envelope, PopulationAudience } from "@/lib/types"

interface Nation { code: string; name: string; year: number; total: number; age_groups: Record<string, number> }
interface Pop {
  available: boolean; united_kingdom: Nation | null; nations: Nation[]; age_bands: string[]
  reference: { year: number; dataset: string; note: string }; estimated_reach: { available: boolean; note: string }
}
const order = (a: string, b: string) => parseInt(a, 10) - parseInt(b, 10)

export default function Population() {
  const [f] = useFilters()
  const res = useApi<Envelope<Pop>>(`/analytics/population${periodQuery(f)}`)
  const pa = useApi<PopulationAudience>("/api/population")
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-5">
      <PageHead title="Population and Audience" description="Official ONS population by UK nation and age band. Audience reach needs a measured audience source for the same nation and age band, so it stays N/A until one exists." />
      <Load state={pa} rows={1}>{(x) => {
        const pop = x.population, aud = x.measured_audience
        return (
          <section aria-label="Population and measured audience" className="grid gap-3">
            <div className="grid grid-cols-[repeat(auto-fill,minmax(min(100%,220px),1fr))] gap-3">
              <MetricTile icon={GlobeIcon} label="UK population (ONS)" value={compact(pop.total)} unavailable={!pop.available} sub={pop.available ? `${fmt(pop.total)} · estimate date ${pop.reference_date}` : pop.reason} />
              <MetricTile icon={UsersIcon} label="Measured TV audience (Barb)" value={aud?.reach_thousands != null ? compact(aud.reach_thousands * 1000) : "N/A"} unavailable={aud?.reach_thousands == null} tone="info"
                sub={aud ? `Reporting period ${aud.period.start} to ${aud.period.end}` : "No Barb weekly summary imported yet"} />
              <MetricTile icon={PercentIcon} label="TV audience reach %" value={aud?.reach_pct != null ? `${fmt(aud.reach_pct, 1)}%` : "N/A"} unavailable={aud?.reach_pct == null} tone="success"
                sub={x.audience_universe?.size ? `of Barb's universe: ${x.audience_universe.label} (${fmt(x.audience_universe.size)})` : "Needs Barb's universe size"} />
            </div>
            <Note>{x.comparison.note}</Note>
            <p className="flex flex-wrap gap-x-4 gap-y-1"><Freshness at={x.last_updated.population} label="Population fetched" /><Freshness at={x.last_updated.audience} label="Audience imported" /></p>
          </section>
        )
      }}</Load>
      <Load state={res} rows={3}>{(r) => {
        const d = r.data, uk = d.united_kingdom
        if (!d.available || !uk) return <Note tone="warn">ONS population has not been loaded yet. Nothing is estimated in the meantime.</Note>
        const ref = `ONS mid-${d.reference.year} estimate`
        return (
          <>
            <section className="grid grid-cols-[repeat(auto-fill,minmax(min(100%,220px),1fr))] gap-3">
              <MetricTile icon={GlobeIcon} label="United Kingdom population" value={compact(uk.total)} sub={`${fmt(uk.total)} people · ${ref}`} />
              <MetricTile icon={UsersIcon} label="Audience population reach" value="N/A" unavailable tone="success" sub={d.estimated_reach.note} />
            </section>
            <div className="grid gap-3 lg:grid-cols-2">
              <BarTrend title="Population by nation" unit=" people" layout="horizontal" height={260} period={ref} data={d.nations.map((n) => ({ nation: n.name, people: n.total }))} xKey="nation" series={[{ key: "people", label: "Population" }]} source="Office for National Statistics (OGL v3.0)" valueFormat={(v) => compact(v)} />
              <DonutChart title="United Kingdom by age band" unit=" people" period={ref} data={Object.entries(uk.age_groups).sort((a, b) => order(a[0], b[0])).map(([name, value]) => ({ name, value }))} source="Office for National Statistics (OGL v3.0)" />
            </div>
            <Note>{d.reference.note}</Note>
          </>
        )
      }}</Load>
    </div>
  )
}
