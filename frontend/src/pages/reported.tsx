import { useEffect, useState } from "react"
import { BarTrend, DonutChart, TrendChart } from "@/components/charts"
import { Load } from "@/components/load"
import { Note, PageHead } from "@/components/states"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { get, useApi } from "@/lib/api"
import type { ReportedAudience } from "@/lib/types"

export default function Reported() {
  const [year, setYear] = useState(2025)
  const res = useApi<ReportedAudience>(`/audience/reported?year=${year}`)
  const [all, setAll] = useState<ReportedAudience[]>([])
  const years = res.data?.available_years ?? [2022, 2023, 2024, 2025]
  useEffect(() => {
    if (!res.data) return
    const ctl = new AbortController()
    Promise.all(res.data.available_years.map((y) => get<ReportedAudience>(`/audience/reported?year=${y}`, { signal: ctl.signal }))).then(setAll, () => undefined)
    return () => ctl.abort()
  }, [res.data?.available_years.join(",")])   // eslint-disable-line react-hooks/exhaustive-deps
  const names = res.data?.broadcasters.map((b) => b.name) ?? []
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-5">
      <PageHead title="Reported UK Viewing" description="Official published statistics: Barb as-viewed, published by Ofcom (Media Nations). Annual averages from a report, not live and not concurrent viewers."
        actions={<Select value={String(year)} onValueChange={(v) => v && setYear(Number(v))}><SelectTrigger size="sm" className="w-28" aria-label="Report year"><SelectValue>{year}</SelectValue></SelectTrigger><SelectContent>{years.map((y) => <SelectItem key={y} value={String(y)}>{y}</SelectItem>)}</SelectContent></Select>} />
      <Load state={res} rows={2}>{(r) => {
        const src = `${r.source.measurement_provider} / ${r.source.publisher}, ${r.source.report}`
        return (
          <>
            <Note>Unit: {r.unit}. Linear viewing and broadcaster video-on-demand (BVoD) are different services; they are stacked here and never summed with YouTube, Netflix or schedule figures.</Note>
            <div className="grid gap-3 lg:grid-cols-2">
              <BarTrend title={`Linear vs on-demand viewing, ${r.period.year}`} stacked unit=" min/day" period={`Year ${r.period.year}`} data={r.broadcasters.map((b) => ({ name: b.name, linear: b.linear_minutes, bvod: b.bvod_minutes }))} xKey="name" series={[{ key: "linear", label: "Linear (live + recorded)" }, { key: "bvod", label: "BVoD (on-demand)" }]} source={src} />
              {r.categories ? <DonutChart title="Viewing by service type" unit=" min/day" period={`Year ${r.period.year}`} data={r.categories.map((c) => ({ name: c.name, value: c.minutes }))} source={src} /> : <Note>The service-type breakdown is published for 2025 only.</Note>}
            </div>
            <TrendChart title="Linear viewing trend by broadcaster" unit=" min/day" period={`${years[0]} to ${years[years.length - 1]}`} empty="Loading history…"
              data={all.map((a) => ({ year: String(a.period.year), ...Object.fromEntries(a.broadcasters.map((b) => [b.name.replace(/\W/g, ""), b.linear_minutes])) }))} xKey="year" series={names.map((n) => ({ key: n.replace(/\W/g, ""), label: n }))} source={src} />
            <p className="text-sm"><a className="text-primary underline" href={r.source.url} target="_blank" rel="noopener noreferrer">Ofcom Media Nations report</a></p>
          </>
        )
      }}</Load>
    </div>
  )
}
