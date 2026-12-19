import { CalendarClockIcon, ClockIcon, FilmIcon, RadioTowerIcon } from "lucide-react"
import type { ComponentType } from "react"
import { IconStack } from "@/components/reui/icon-stack"
import { IconTile } from "@/components/reui/icon-tile"
import { Badge } from "@/components/reui/badge"
import { Button } from "@/components/ui/button"
import { Card } from "@/components/ui/card"
import { BrandMark } from "@/components/brand"
import { fmt, londonDateTime, pct } from "@/lib/format"
import type { Broadcaster } from "@/lib/types"

function Stat({ icon: Icon, label, value, hint }: { icon: ComponentType<{ className?: string }>; label: string; value: string; hint?: string }) {
  return (
    <div className="flex min-w-0 items-center gap-2" title={hint}>
      <IconTile variant="soft" size="sm" aria-hidden="true" className="text-primary"><Icon /></IconTile>
      <div className="min-w-0">
        <dt className="text-muted-foreground text-[11px] leading-tight break-words">{label}</dt>
        <dd className={`text-base leading-tight font-semibold tabular-nums ${value === "N/A" ? "text-muted-foreground" : ""}`}>{value}</dd>
      </div>
    </div>
  )
}

const STATE = {
  complete: { label: "Schedule complete", variant: "success-light" },
  partial: { label: "Partial coverage", variant: "warning-light" },
  not_ingested: { label: "Not ingested", variant: "warning-light" },
} as const

/** One broadcaster group. Figures are the genuine schedule counts from /analytics/broadcasters; a period that has not been ingested
 *  shows N/A (never a zero), and the card says so. Fixed grid keeps every card the same height and lets long names wrap. */
export function BroadcasterCard({ b, selected, onSelect, updatedAt }: { b: Broadcaster; selected?: boolean; onSelect?: () => void; updatedAt?: string | null }) {
  const st = STATE[b.data_state]
  const shown = b.channels.slice(0, 4)
  return (
    <Card className={`h-full min-w-0 gap-3 p-4 ${selected ? "ring-primary ring-2" : ""}`} aria-label={`${b.name} broadcaster`}>
      <div className="flex min-w-0 items-center gap-3">
        <IconStack aria-hidden="true" className="text-primary h-16 w-14 shrink-0" style={{ "--icon-stack-content-x": "68%", "--icon-stack-content-y": "57%" } as React.CSSProperties}>
          <BrandMark name={b.name} logo={b.logo} size={22} />
        </IconStack>
        <div className="min-w-0">
          <h3 className="text-base leading-tight font-semibold break-words">{b.name}</h3>
          <p className="text-muted-foreground text-xs break-all">{b.domain}</p>
        </div>
      </div>
      <div className="flex flex-wrap items-center gap-1.5">
        <Badge variant={st.variant} title={b.coverage_note}>{st.label}</Badge>
        {b.change_pct != null && <Badge variant={b.change_pct >= 0 ? "success-light" : "destructive-light"}>{pct(b.change_pct)} vs previous</Badge>}
      </div>
      <dl className="grid grid-cols-2 gap-x-3 gap-y-3">
        <Stat icon={FilmIcon} label="Programmes" value={fmt(b.programmes)} />
        <Stat icon={CalendarClockIcon} label="Scheduled broadcasts" value={fmt(b.broadcasts)} />
        <Stat icon={RadioTowerIcon} label="Discovered channels" value={fmt(b.channel_count)} hint={b.channels.join(", ")} />
        <Stat icon={ClockIcon} label="Scheduled hours" value={fmt(b.scheduled_hours, 1)} />
      </dl>
      <dl className="grid grid-cols-2 gap-x-3 text-xs">
        <div><dt className="text-muted-foreground">Audience viewers</dt><dd className="text-muted-foreground font-medium">N/A</dd></div>
        <div><dt className="text-muted-foreground">Audience share</dt><dd className="text-muted-foreground font-medium">N/A</dd></div>
      </dl>
      <p className="text-muted-foreground text-xs">Audience figures need a measurement source (e.g. Barb); TVmaze provides none. Source: TVmaze schedule{updatedAt ? ` · updated ${londonDateTime(updatedAt)}` : ""}.</p>
      {shown.length > 0 && (
        <ul className="flex flex-wrap gap-1" aria-label={`${b.name} channels`}>
          {shown.map((c) => <li key={c}><Badge variant="outline" className="max-w-full break-words whitespace-normal">{c}</Badge></li>)}
          {b.channels.length > shown.length && <li><Badge variant="outline">+{b.channels.length - shown.length}</Badge></li>}
        </ul>
      )}
      <Button variant="outline" size="sm" className="mt-auto w-full" aria-pressed={onSelect ? !!selected : undefined} aria-label={`View analytics for ${b.name}`}
        {...(onSelect ? { onClick: onSelect } : { nativeButton: false, render: <a href="#/broadcasters" /> })}>View analytics</Button>
    </Card>
  )
}
