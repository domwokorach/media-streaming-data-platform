import { AlertTriangleIcon, ArrowDownIcon, ArrowUpIcon, CheckCircle2Icon, CircleDashedIcon, ClockIcon, EyeOffIcon, KeyRoundIcon, MinusIcon, RadioIcon, ShieldAlertIcon, WifiOffIcon, XCircleIcon } from "lucide-react"
import type { ComponentType } from "react"
import { Badge } from "@/components/reui/badge"
import { fmt, londonDateTime } from "@/lib/format"
import type { Change, YtStatus } from "@/lib/types"

type Variant = "success-light" | "destructive-light" | "warning-light" | "info-light" | "outline"
const YT: Record<YtStatus, { label: string; variant: Variant; icon: ComponentType<{ className?: string }> }> = {
  live: { label: "Live", variant: "success-light", icon: RadioIcon },
  viewers_unavailable: { label: "Live · viewers unavailable", variant: "info-light", icon: EyeOffIcon },
  scheduled: { label: "Scheduled", variant: "info-light", icon: ClockIcon },
  not_live: { label: "Not live", variant: "outline", icon: CircleDashedIcon },
  stale: { label: "Stale data", variant: "warning-light", icon: ClockIcon },
  api_key_missing: { label: "API key missing", variant: "warning-light", icon: KeyRoundIcon },
  quota_exceeded: { label: "Quota exceeded", variant: "warning-light", icon: AlertTriangleIcon },
  connection_error: { label: "Connection error", variant: "destructive-light", icon: WifiOffIcon },
  api_key_rejected: { label: "API key rejected", variant: "destructive-light", icon: XCircleIcon },
  api_access_restricted: { label: "API access restricted", variant: "destructive-light", icon: ShieldAlertIcon },
  unverified: { label: "Channel unverified", variant: "warning-light", icon: AlertTriangleIcon },
  disabled: { label: "Disabled", variant: "outline", icon: CircleDashedIcon },
  pending: { label: "Checking", variant: "outline", icon: CircleDashedIcon },
  synchronising: { label: "Checking", variant: "outline", icon: CircleDashedIcon },
}

/** Status is always an icon shape AND a text label (never colour alone). "Not live" is only ever shown for a successful, fresh check. */
export function YtStatusBadge({ status }: { status: YtStatus }) {
  const s = YT[status] ?? YT.pending, Icon = s.icon
  return <Badge variant={s.variant}><Icon className="size-3" aria-hidden="true" />{s.label}</Badge>
}

/** Change versus the previous comparable period. Shape + sign + text; unavailable changes explain why instead of showing 0. */
export function Delta({ change, unit = "", digits = 1 }: { change: Change | undefined; unit?: string; digits?: number }) {
  if (!change || change.direction === "unavailable") return <span className="text-muted-foreground text-xs" title={change?.reason ?? undefined}>No comparison</span>
  const Icon = change.direction === "up" ? ArrowUpIcon : change.direction === "down" ? ArrowDownIcon : MinusIcon
  const tone = change.direction === "up" ? "text-success-foreground" : change.direction === "down" ? "text-destructive-foreground" : "text-muted-foreground"
  const word = change.direction === "up" ? "Up" : change.direction === "down" ? "Down" : "No change"
  const abs = change.absolute_change == null ? null : `${change.absolute_change > 0 ? "+" : ""}${fmt(change.absolute_change, digits)}${unit}`
  const p = change.percent_change == null ? null : `${change.percent_change > 0 ? "+" : ""}${fmt(change.percent_change, 1)}%`
  return (
    <span className={`inline-flex flex-wrap items-center gap-1 text-xs font-medium ${tone}`} title={change.reason ?? undefined}>
      <Icon className="size-3.5" aria-hidden="true" /><span className="sr-only">{word}: </span>{abs}{p ? ` (${p})` : ""}<span className="sr-only"> versus previous period</span>
    </span>
  )
}

/** Data freshness: last successful update time with a plain text state. */
export function Freshness({ at, label = "Updated" }: { at: string | null | undefined; label?: string }) {
  if (!at) return <span className="text-muted-foreground inline-flex items-center gap-1 text-xs"><XCircleIcon className="size-3.5" aria-hidden="true" />Never updated</span>
  return <span className="text-muted-foreground inline-flex items-center gap-1 text-xs"><CheckCircle2Icon className="size-3.5" aria-hidden="true" />{label} {londonDateTime(at)}</span>
}
