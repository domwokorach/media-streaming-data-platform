import { useMemo } from "react"
import { Badge } from "@/components/reui/badge"
import { col, localPage } from "@/components/columns"
import { Load } from "@/components/load"
import { Note, PageHead } from "@/components/states"
import { Card } from "@/components/ui/card"
import { ServerGrid } from "@/components/server-grid"
import { useApi } from "@/lib/api"
import { fmt, londonDateTime } from "@/lib/format"

interface Dataset { id: string; name: string; source: string; classification: string; measurement_type: string; refresh_frequency: string; rows: number; latest: string | null; warehouse_table: string; status: string }
interface Cat { datasets: Dataset[]; ingestion: { runs: number; succeeded: number; success_rate: number | null }; pipelines: { id: string; name: string; schedule: string; trigger: string; endpoint: string }[] }

export default function DataCatalogue() {
  const res = useApi<Cat>("/platform/catalogue")
  const cols = useMemo(() => [
    col<Dataset>("name", "Dataset", (r) => <span className="font-medium">{r.name}</span>, { size: 240 }), col<Dataset>("source", "Source", undefined, { size: 160 }),
    col<Dataset>("classification", "Classification", undefined, { size: 200 }), col<Dataset>("refresh_frequency", "Refresh", undefined, { size: 120 }),
    col<Dataset>("rows", "Rows", (r) => fmt(r.rows), { size: 100, right: true }), col<Dataset>("latest", "Latest data", (r) => londonDateTime(r.latest), { size: 170 }),
    col<Dataset>("status", "Status", (r) => <Badge variant={r.status === "populated" ? "success-light" : "warning-light"}>{r.status.replaceAll("_", " ")}</Badge>, { size: 130 }), col<Dataset>("warehouse_table", "Warehouse table", undefined, { size: 170, hide: true })], [])
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-5">
      <PageHead title="Data Catalogue" description="Every dataset the platform holds, where it comes from, how it is classified and how fresh it is." />
      <Load state={res} rows={2}>{(c) => (
        <>
          <ServerGrid<Dataset> id="datasets" columns={cols} getRowId={(r) => r.id} exportName="datasets" selectable={false} searchLabel="Search datasets"
            fetchPage={async (g) => localPage(c.datasets, g, ["name", "source"], { name: (r) => r.name.toLowerCase(), source: (r) => r.source, rows: (r) => r.rows, latest: (r) => r.latest, status: (r) => r.status })} />
          <h3 className="text-lg font-semibold">Pipelines</h3>
          <div className="grid grid-cols-[repeat(auto-fill,minmax(min(100%,280px),1fr))] gap-3">{c.pipelines.map((p) => (
            <Card key={p.id} className="min-w-0 gap-1 p-4 text-sm"><h4 className="font-semibold">{p.name}</h4><p className="text-muted-foreground">{p.schedule} · {p.trigger}</p><code className="text-xs break-all">{p.endpoint}</code></Card>))}</div>
          <Note>Ingestion: {c.ingestion.succeeded} of {c.ingestion.runs} recent runs succeeded{c.ingestion.success_rate != null ? ` (${c.ingestion.success_rate}%)` : ""}.</Note>
        </>
      )}</Load>
    </div>
  )
}
