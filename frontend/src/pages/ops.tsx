import { useMemo, useState } from "react"
import { Badge } from "@/components/reui/badge"
import { BarTrend, RadialScores } from "@/components/charts"
import { col, localPage } from "@/components/columns"
import { Load } from "@/components/load"
import { MetricTile } from "@/components/metric-tile"
import { Note, PageHead } from "@/components/states"
import { ServerGrid } from "@/components/server-grid"
import { SplitView } from "@/components/split-view"
import { useApi } from "@/lib/api"
import { ago, fmt, londonDateTime } from "@/lib/format"
import { ActivityIcon, DatabaseIcon, GaugeIcon, TimerIcon } from "lucide-react"
import type { IngestionRun, Monitoring, Quality, Runs } from "@/lib/types"

type Req = { ts: string; endpoint: string; status: number | null; latency_ms: number; ok: number }
type EpStat = Monitoring["endpoints"][number]
const statusBadge = (s: string) => <Badge variant={s === "success" ? "success-light" : s === "failed" ? "destructive-light" : "warning-light"}>{s}</Badge>

export function ApiMonitoring() {
  const mon = useApi<Monitoring>("/tvmaze/monitoring")
  const reqs = useApi<{ rows: Req[] }>("/tvmaze/export?dataset=requests&format=json&limit=500")
  const [sel, setSel] = useState<Req | null>(null)
  const epCols = useMemo(() => [
    col<EpStat>("endpoint", "Endpoint", (r) => <code className="text-xs break-all">{r.endpoint}</code>, { size: 220 }), col<EpStat>("requests", "Requests", undefined, { size: 100, right: true }),
    col<EpStat>("failed", "Failed", undefined, { size: 90, right: true }), col<EpStat>("rate_limited", "429", undefined, { size: 70, right: true }),
    col<EpStat>("avg_latency_ms", "Avg ms", (r) => fmt(r.avg_latency_ms), { size: 90, right: true }), col<EpStat>("p95_latency_ms", "P95 ms", (r) => fmt(r.p95_latency_ms), { size: 90, right: true })], [])
  const reqCols = useMemo(() => [
    col<Req>("ts", "Time (London)", (r) => londonDateTime(r.ts), { size: 170 }), col<Req>("endpoint", "Endpoint", (r) => <code className="text-xs break-all">{r.endpoint}</code>, { size: 200 }),
    col<Req>("status", "Status", (r) => <Badge variant={r.ok ? "success-light" : "destructive-light"}>{r.status ?? "network error"}</Badge>, { size: 110 }),
    col<Req>("latency_ms", "Latency (ms)", (r) => fmt(r.latency_ms), { size: 120, right: true })], [])
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-5">
      <PageHead title="API Monitoring" description="Upstream connectivity (can TVmaze be reached?) is reported separately from data ingestion (was data actually stored?)." />
      <Load state={mon} rows={2}>{(m) => (
        <>
          <section className="grid grid-cols-[repeat(auto-fill,minmax(min(100%,210px),1fr))] gap-3" aria-label="Upstream connectivity">
            <MetricTile icon={ActivityIcon} label="API availability" value={m.upstream.availability_pct == null ? "N/A" : `${m.upstream.availability_pct}%`} unavailable={m.upstream.availability_pct == null} tone="success" sub={`${fmt(m.upstream.requests)} requests sampled · ${m.upstream.state}`} />
            <MetricTile icon={GaugeIcon} label="Average response" value={`${fmt(m.upstream.avg_latency_ms)} ms`} unavailable={m.upstream.avg_latency_ms == null} tone="info" />
            <MetricTile icon={TimerIcon} label="P95 latency" value={`${fmt(m.upstream.p95_latency_ms)} ms`} unavailable={m.upstream.p95_latency_ms == null} tone="info" />
            <MetricTile icon={DatabaseIcon} label="Last successful sync" value={m.ingestion.last_successful_sync ? londonDateTime(m.ingestion.last_successful_sync) : "never"} sub={`${fmt(m.ingestion.records_ingested.programmes)} programmes, ${fmt(m.ingestion.records_ingested.episodes)} schedule entries ingested · ${fmt(m.ingestion.duplicates_prevented)} duplicates prevented`} />
          </section>
          <div className="grid gap-3 lg:grid-cols-3">
            <RadialScores title="Reliability" description="Percentages from the retained request log" data={[{ key: "availability", label: "Availability", value: m.upstream.availability_pct }, { key: "cache", label: "Cache hit rate", value: m.cache.hit_rate_pct }]} footer={<p className="text-muted-foreground mt-2 text-xs">{fmt(m.upstream.rate_limited)} rate-limit responses · {fmt(m.upstream.failed)} failed requests</p>} />
            <div className="min-w-0 lg:col-span-2">
              <BarTrend title="Response time per endpoint" description="Average and P95 latency" unit=" ms" layout="horizontal" height={280} data={m.endpoints.slice(0, 10).map((e) => ({ endpoint: e.endpoint, avg: e.avg_latency_ms, p95: e.p95_latency_ms }))} xKey="endpoint"
                series={[{ key: "avg", label: "Average" }, { key: "p95", label: "P95" }]} source="TVmaze upstream request log (this server instance)" empty="No upstream requests recorded yet" />
            </div>
          </div>
          <h3 className="text-lg font-semibold">Requests per endpoint</h3>
          <ServerGrid<EpStat> id="endpoints" columns={epCols} getRowId={(r) => r.endpoint} exportName="api-endpoints" selectable={false} searchLabel="Search endpoints"
            fetchPage={async (g) => localPage(m.endpoints, g, ["endpoint"], { endpoint: (r) => r.endpoint, requests: (r) => r.requests, failed: (r) => r.failed, avg_latency_ms: (r) => r.avg_latency_ms, p95_latency_ms: (r) => r.p95_latency_ms })} />
        </>
      )}</Load>
      <h3 className="text-lg font-semibold">Recent requests and response inspection</h3>
      <Load state={reqs} rows={1}>{(r) => (
        <SplitView id="monitoring" secondaryTitle="Request inspection" open={sel != null} onClose={() => setSel(null)} minHeight={460}
          primary={<ServerGrid<Req> id="requests" columns={reqCols} getRowId={(x) => `${x.ts}-${x.endpoint}-${x.latency_ms}`} exportName="api-requests" searchLabel="Search requests" selectable={false} onRowClick={setSel}
            filters={[{ key: "result", label: "Result", options: ["OK", "Failed"] }]}
            fetchPage={async (g) => localPage(r.rows.map((x) => ({ ...x, result: x.ok ? "OK" : "Failed" })), g, ["endpoint"], { ts: (x) => x.ts, endpoint: (x) => x.endpoint, status: (x) => x.status, latency_ms: (x) => x.latency_ms })} defaultSort={{ id: "ts", desc: true }} />}
          secondary={sel ? (
            <div className="grid gap-2 text-sm"><h4 className="font-semibold">{sel.endpoint}</h4>
              <pre className="bg-muted max-h-80 overflow-auto rounded-md p-3 text-xs break-words whitespace-pre-wrap" tabIndex={0} aria-label="Request record">{JSON.stringify(sel, null, 2)}</pre>
              <p className="text-muted-foreground">Request bodies and TVmaze responses are not stored; only status and timing are retained. Try the endpoint live in the API Explorer.</p>
              <a className="text-primary underline" href="#/api-explorer">Open API Explorer</a></div>) : <Note>Select a request to inspect it.</Note>} />
      )}</Load>
    </div>
  )
}

export function Ingestion() {
  const runs = useApi<Runs>("/ingestion/runs?limit=100")
  const cols = useMemo(() => [
    col<IngestionRun>("run_id", "Run", undefined, { size: 70, right: true }), col<IngestionRun>("started_at", "Started (London)", (r) => londonDateTime(r.started_at), { size: 170 }),
    col<IngestionRun>("trigger", "Trigger", undefined, { size: 90 }), col<IngestionRun>("mode", "Mode", undefined, { size: 100 }), col<IngestionRun>("status", "Status", (r) => statusBadge(r.status), { size: 100 }),
    col<IngestionRun>("programmes", "Programmes", undefined, { size: 110, right: true }), col<IngestionRun>("episodes", "Episodes", undefined, { size: 100, right: true }),
    col<IngestionRun>("rejected", "Rejected", undefined, { size: 90, right: true }), col<IngestionRun>("duplicates", "Duplicates skipped", undefined, { size: 140, right: true }),
    col<IngestionRun>("error", "Error", (r) => r.error ?? "N/A", { size: 220, sortable: false })], [])
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-5">
      <PageHead title="Data Ingestion" description="Ingestion runs and their outcomes, from the existing /ingestion/runs endpoint." />
      <Load state={runs} rows={2}>{(r) => {
        const ordered = [...r.items].sort((a, b) => a.started_at.localeCompare(b.started_at))
        const ok = ordered.filter((x) => x.status === "success")
        const gaps = ok.slice(1).map((x, i) => ({ run: `#${x.run_id}`, hours: Math.round(((Date.parse(x.started_at) - Date.parse(ok[i].started_at)) / 3_600_000) * 10) / 10 }))
        return (
          <>
            <div className="grid gap-3 lg:grid-cols-3">
              <RadialScores title="Ingestion success" description={`${r.succeeded} of ${r.runs} recent runs`} data={[{ key: "success", label: "Success rate", value: r.success_rate }]} />
              <div className="min-w-0 lg:col-span-2">
                <BarTrend title="Records per run" unit=" records" height={240} period={`Last ${ordered.length} runs`} data={ordered.slice(-20).map((x) => ({ run: `#${x.run_id}`, episodes: x.episodes, duplicates: x.duplicates }))} xKey="run"
                  series={[{ key: "episodes", label: "Schedule entries" }, { key: "duplicates", label: "Duplicates skipped" }]} source="TVmaze ingestion runs" empty="No runs yet" />
              </div>
            </div>
            <BarTrend title="Data freshness over time" description="Hours between successful syncs (lower is fresher)" unit=" h" height={220} data={gaps.slice(-20)} xKey="run" series={[{ key: "hours", label: "Gap between syncs" }]} source="TVmaze ingestion runs" empty="Needs at least two successful runs" />
            <ServerGrid<IngestionRun> id="runs" columns={cols} getRowId={(x) => String(x.run_id)} exportName="ingestion-runs" searchLabel="Search runs" selectable={false}
              filters={[{ key: "status", label: "Status", options: ["success", "partial", "failed"] }, { key: "mode", label: "Mode", options: [...new Set(r.items.map((x) => x.mode))] }]}
              fetchPage={async (g) => localPage(r.items, g, ["error", "trigger", "mode"], { run_id: (x) => x.run_id, started_at: (x) => x.started_at, trigger: (x) => x.trigger, mode: (x) => x.mode, status: (x) => x.status, programmes: (x) => x.programmes, episodes: (x) => x.episodes, rejected: (x) => x.rejected, duplicates: (x) => x.duplicates })} defaultSort={{ id: "run_id", desc: true }} />
          </>
        )
      }}</Load>
    </div>
  )
}

type Field = Quality["fields"][number]
export function DataQuality() {
  const q = useApi<Quality>("/analytics/quality")
  const cols = useMemo(() => [
    col<Field>("field", "Field", (r) => <span className="font-medium">{r.field}</span>, { size: 200 }), col<Field>("present", "Present", undefined, { size: 100, right: true }),
    col<Field>("missing", "Missing", undefined, { size: 100, right: true }), col<Field>("completeness", "Completeness", (r) => (r.completeness == null ? "N/A" : `${r.completeness}%`), { size: 130, right: true })], [])
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-5">
      <PageHead title="Data Quality" description="Completeness of each stored programme field and integrity checks. Missing values are shown as missing; nothing is fabricated." />
      <Load state={q} rows={2}>{(d) => (
        <>
          <section className="grid grid-cols-[repeat(auto-fill,minmax(min(100%,210px),1fr))] gap-3">
            <MetricTile icon={DatabaseIcon} label="Programmes" value={fmt(d.programmes)} /><MetricTile icon={ActivityIcon} label="Schedule entries" value={fmt(d.episodes)} />
            <MetricTile icon={ActivityIcon} label="Orphan episodes" value={fmt(d.orphan_episodes)} tone={d.orphan_episodes ? "warning" : "success"} sub="Episodes without a programme" />
            <MetricTile icon={TimerIcon} label="Entries without air time" value={fmt(d.episodes_missing_airstamp)} tone={d.episodes_missing_airstamp ? "warning" : "success"} />
            <MetricTile icon={DatabaseIcon} label="Possible duplicate names" value={fmt(d.possible_duplicate_names)} tone={d.possible_duplicate_names ? "warning" : "success"} />
          </section>
          <div className="grid gap-3 lg:grid-cols-3">
            <RadialScores title="Lowest completeness" description="The five least complete programme fields" data={[...d.fields].filter((x) => x.completeness != null).sort((a, b) => (a.completeness ?? 0) - (b.completeness ?? 0)).slice(0, 5).map((x) => ({ key: x.field, label: x.field, value: x.completeness }))} />
            <div className="min-w-0 lg:col-span-2"><BarTrend title="Field completeness" unit="%" layout="horizontal" height={320} data={d.fields.map((x) => ({ field: x.field, completeness: x.completeness }))} xKey="field" series={[{ key: "completeness", label: "Completeness" }]} source="Stored TVmaze programmes" /></div>
          </div>
          <ServerGrid<Field> id="quality" columns={cols} getRowId={(r) => r.field} exportName="data-quality" selectable={false} searchLabel="Search fields"
            fetchPage={async (g) => localPage(d.fields, g, ["field"], { field: (r) => r.field, present: (r) => r.present, missing: (r) => r.missing, completeness: (r) => r.completeness })} defaultSort={{ id: "completeness", desc: false }} />
        </>
      )}</Load>
      <p className="text-muted-foreground text-xs" title={ago(null)}>Source: TVmaze (CC BY-SA 4.0).</p>
    </div>
  )
}
