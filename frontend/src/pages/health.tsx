import { ActivityIcon, DatabaseIcon, HeartPulseIcon, TimerIcon } from "lucide-react"
import { Load } from "@/components/load"
import { MetricTile } from "@/components/metric-tile"
import { Note, PageHead } from "@/components/states"
import { Badge } from "@/components/reui/badge"
import { Card } from "@/components/ui/card"
import { useApi } from "@/lib/api"
import { ago } from "@/lib/format"
import type { Providers, Status } from "@/lib/types"

const sevVariant = (s: string) => (s === "ok" ? "success-light" : s === "bad" ? "destructive-light" : s === "neutral" ? "outline" : "warning-light")
const sevIcon = (s: string) => (s === "ok" ? "check_circle" : s === "bad" ? "error" : s === "neutral" ? "block" : s === "info" ? "info" : "warning")

export default function Health() {
  const live = useApi<{ status: string }>("/health")
  const ready = useApi<{ ready: boolean; database: string; has_data: boolean }>("/ready")
  const st = useApi<Status & { uptime_seconds: number; config: Record<string, unknown>; version: string }>("/status")
  const pv = useApi<Providers & { note: string }>("/providers")
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-5">
      <PageHead title="System Health" description="Liveness, readiness, upstream connectivity and every data provider's connection state." />
      <section className="grid grid-cols-[repeat(auto-fill,minmax(min(100%,220px),1fr))] gap-3">
        <MetricTile icon={HeartPulseIcon} label="Liveness" value={live.data ? (live.data.status === "ok" ? "Healthy" : "Unhealthy") : "Checking"} unavailable={!live.data} tone={live.data?.status === "ok" ? "success" : "destructive"} />
        <MetricTile icon={DatabaseIcon} label="Readiness" value={ready.data ? (ready.data.ready ? "Ready" : "Not ready") : "Checking"} unavailable={!ready.data} tone={ready.data?.ready ? "success" : "destructive"} sub={ready.data ? `Database ${ready.data.database}${ready.data.has_data ? "" : " · no data yet"}` : undefined} />
        <MetricTile icon={ActivityIcon} label="Overall status" value={st.data?.status ?? "Checking"} unavailable={!st.data} tone={st.data?.status === "ok" ? "success" : "warning"} sub={st.data ? `TVmaze upstream: ${st.data.upstream.state}` : undefined} />
        <MetricTile icon={TimerIcon} label="Instance uptime" value={st.data ? ago(st.data.uptime_seconds).replace(" ago", "") : "N/A"} unavailable={!st.data} tone="info" sub="Current server instance" />
      </section>
      <h3 className="text-lg font-semibold">Data providers</h3>
      <Load state={pv} rows={1}>{(p) => (
        <>
          <div className="grid grid-cols-[repeat(auto-fill,minmax(min(100%,300px),1fr))] gap-3">{p.providers.map((x) => (
            <Card key={x.id} className="min-w-0 gap-2 p-4"><div className="flex flex-wrap items-center justify-between gap-2"><h4 className="font-semibold">{x.name}</h4>
              <Badge variant={sevVariant(x.severity)}><span className="material-symbols-outlined text-[14px]" aria-hidden="true">{sevIcon(x.severity)}</span>{x.state_label}</Badge></div>
              <p className="text-muted-foreground text-sm break-words">{x.message}</p><p className="text-muted-foreground text-xs">{x.classification} · {x.refresh_frequency}</p></Card>))}</div>
          <Note>{p.note}</Note>
        </>
      )}</Load>
    </div>
  )
}
