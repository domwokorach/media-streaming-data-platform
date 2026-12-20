import { AlertTriangleIcon, CheckCircle2Icon, ClockIcon, FileSpreadsheetIcon, InfoIcon } from "lucide-react"
import { Badge } from "@/components/reui/badge"
import { londonDateTime } from "@/lib/format"
import { freshnessLabel, type OfcomMeta } from "@/lib/ofcom"

/** Attribution, reporting period and data freshness for one dataset. Always shown beside the charts it feeds. */
export function SourceBar({ meta }: { meta: OfcomMeta }) {
  const f = meta.freshness, fl = freshnessLabel(f), Icon = f.state === "current" ? CheckCircle2Icon : f.state === "stale" ? AlertTriangleIcon : ClockIcon
  return (
    <div className="bg-muted/50 grid min-w-0 gap-1.5 rounded-lg border p-3 text-xs" data-testid={`source-${meta.dataset_id}`}>
      <div className="flex flex-wrap items-center gap-2">
        <span className="inline-flex items-center gap-1 font-medium"><FileSpreadsheetIcon className="size-3.5" aria-hidden="true" />{meta.title}</span>
        <Badge variant="outline" title={meta.reporting_period.basis}>Reporting period {meta.reporting_period.label}</Badge>
        <Badge variant={fl.tone}><Icon className="size-3" aria-hidden="true" />{fl.text}</Badge>
        {(meta.issues.errors > 0 || meta.issues.warnings > 0) && <Badge variant="warning-light">{meta.issues.errors + meta.issues.warnings} validation notice(s)</Badge>}
      </div>
      <p className="text-muted-foreground break-words">{meta.attribution.text}</p>
      <p className="text-muted-foreground">
        Latest year in data: <span className="text-foreground font-medium">{f.latest_year ?? "N/A"}</span>
        {f.checked_at && <> · source last checked {londonDateTime(f.checked_at)}</>}
        {f.source_last_modified && <> · file updated {londonDateTime(f.source_last_modified)}</>}
      </p>
      {meta.unit_note && <p className="text-muted-foreground flex gap-1 break-words"><InfoIcon className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />{meta.unit_note}</p>}
      {meta.notes.map((n) => <p key={n} className="text-muted-foreground break-words">Dataset note: {n}</p>)}
    </div>
  )
}
