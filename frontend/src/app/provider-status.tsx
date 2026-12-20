import { AlertTriangleIcon, CheckCircle2Icon, CircleDashedIcon, InfoIcon, XCircleIcon } from "lucide-react"
import { useEffect } from "react"
import type { ComponentType } from "react"
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover"
import { Button } from "@/components/ui/button"
import { Spinner } from "@/components/ui/spinner"
import { useApi } from "@/lib/api"
import { londonDateTime } from "@/lib/format"
import { go } from "./router"
import type { Providers } from "@/lib/types"

const BUSY = new Set(["connecting", "synchronising"])   // in progress: a spinner, not a static icon (the text label still carries the meaning)
type Sev = { icon: ComponentType<{ className?: string }>; cls: string }
const SEV: Record<string, Sev> = {
  ok: { icon: CheckCircle2Icon, cls: "text-success-foreground" }, info: { icon: InfoIcon, cls: "text-info-foreground" },
  warn: { icon: AlertTriangleIcon, cls: "text-warning-foreground" }, bad: { icon: XCircleIcon, cls: "text-destructive-foreground" }, neutral: { icon: CircleDashedIcon, cls: "text-muted-foreground" },
}

/** Connection state is always conveyed by an icon shape AND a text label, never colour alone. */
export function ProviderStatus() {
  const { data, error, reload } = useApi<Providers>("/providers")
  // A cold serverless instance may still be on its first fetches: re-check every 5 s until the status has settled.
  const unsettled = data != null && ["connecting", "synchronising"].includes(data.overall.state)
  useEffect(() => {
    if (!unsettled) return
    const t = window.setTimeout(reload, 5000)
    return () => window.clearTimeout(t)
  }, [unsettled, data, reload])
  const overall = error && !data ? { severity: "bad", state_label: "API unreachable", message: error.message } : data?.overall
  const sev = SEV[overall?.severity ?? "neutral"] ?? SEV.neutral
  const Icon = sev.icon
  const active = data?.providers.filter((p) => p.state !== "provider_disabled").length
  return (
    <Popover>
      <PopoverTrigger render={<Button variant="outline" size="sm" className="gap-1.5 max-md:h-10 max-md:min-w-10" aria-label={`Data providers: ${overall?.state_label ?? "checking"}. Show details`} />}>
        {data && BUSY.has(data.overall.state) ? <Spinner className={`size-4 ${sev.cls}`} aria-hidden="true" role="presentation" /> : <Icon className={`size-4 ${sev.cls}`} aria-hidden="true" />}
        <span className="hidden lg:inline">{overall ? (overall.state_label === "Connected" && active != null ? `Connected · ${active}` : overall.state_label) : "Checking"}</span>
      </PopoverTrigger>
      <PopoverContent align="end" className="w-80 max-w-[calc(100vw-1rem)]">
        <p className="mb-2 text-sm font-medium">Data providers</p>
        <ul className="grid gap-2">
          {(data?.providers ?? []).map((p) => { const s = SEV[p.severity] ?? SEV.neutral, I = s.icon; return (
            <li key={p.id} className="flex items-start gap-2 text-sm">{BUSY.has(p.state) ? <Spinner className={`mt-0.5 size-3.5 shrink-0 ${s.cls}`} aria-hidden="true" role="presentation" /> : <I className={`mt-0.5 size-4 shrink-0 ${s.cls}`} aria-hidden="true" />}<div className="min-w-0"><p className="leading-tight font-medium">{p.name}: {p.state_label}</p><p className="text-muted-foreground text-xs break-words">{p.message}</p><p className="text-muted-foreground text-xs">Last successful sync: {p.last_success_at ? londonDateTime(p.last_success_at) : "never"}</p></div></li>) })}
        </ul>
        <Button variant="link" size="sm" className="mt-2 h-auto p-0" onClick={() => go("data-sources")}>Open Data Sources</Button>
      </PopoverContent>
    </Popover>
  )
}
