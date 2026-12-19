import type { ComponentType, ReactNode } from "react"
import { IconTile } from "@/components/reui/icon-tile"
import { Card } from "@/components/ui/card"
import { cn } from "@/lib/utils"

export type Tone = "primary" | "success" | "warning" | "destructive" | "info" | "neutral"
const TONES: Record<Tone, string> = {
  primary: "text-primary", success: "text-success-foreground", warning: "text-warning-foreground",
  destructive: "text-destructive-foreground", info: "text-info-foreground", neutral: "text-muted-foreground",
}

/** Metric card: IconTile + label + value. Unavailable measurements show "N/A" and the reason, never a placeholder number. */
export function MetricTile({ icon: Icon, label, value, sub, tone = "primary", unavailable = false, badge, title }: {
  icon: ComponentType<{ className?: string }>; label: string; value: ReactNode; sub?: ReactNode; tone?: Tone; unavailable?: boolean; badge?: ReactNode; title?: string
}) {
  return (
    <Card className="min-w-0 gap-2 p-4" title={title}>
      <div className="flex items-start gap-3">
        <IconTile variant="soft" aria-hidden="true" className={cn(TONES[unavailable ? "neutral" : tone])}><Icon /></IconTile>
        <div className="min-w-0 flex-1">
          <p className="text-muted-foreground text-xs leading-tight break-words">{label}</p>
          <p className={cn("mt-1 text-2xl leading-tight font-semibold tabular-nums break-words", unavailable && "text-muted-foreground")}>{unavailable ? "N/A" : value}</p>
        </div>
        {badge}
      </div>
      {sub && <p className="text-muted-foreground text-xs leading-snug break-words">{sub}</p>}
    </Card>
  )
}
