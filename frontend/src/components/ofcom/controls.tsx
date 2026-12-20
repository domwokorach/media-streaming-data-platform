import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import type { OfcomPeriod } from "@/lib/ofcom"

export interface Pick { label: string; value: string; options: string[]; onChange: (v: string) => void; all?: string }

/** A labelled select. `value` "" means "all" (when `all` is given). */
export function PickSelect({ label, value, options, onChange, all }: Pick) {
  return (
    <Select value={value || "__all"} onValueChange={(v) => onChange(v == null || v === "__all" ? "" : String(v))}>
      <SelectTrigger size="sm" className="w-full min-w-0 sm:w-auto sm:min-w-40" aria-label={label}><SelectValue>{value || all || label}</SelectValue></SelectTrigger>
      <SelectContent>
        {all && <SelectItem value="__all">{all}</SelectItem>}
        {options.map((o) => <SelectItem key={o} value={o}>{o}</SelectItem>)}
      </SelectContent>
    </Select>
  )
}

export interface Range { from: string; to: string }
/** Year range limited to the dataset's own reporting period: years outside it cannot be selected. */
export function YearRange({ period, range, onChange }: { period: OfcomPeriod | undefined; range: Range; onChange: (r: Range) => void }) {
  if (!period) return null
  const years = Array.from({ length: period.last - period.first + 1 }, (_, i) => String(period.first + i))
  return (
    <div className="flex flex-wrap items-center gap-2" role="group" aria-label="Reporting years">
      <PickSelect label="From year" value={range.from} options={years} all={`From ${period.first}`} onChange={(from) => onChange({ ...range, from })} />
      <PickSelect label="To year" value={range.to} options={years} all={`To ${period.last}`} onChange={(to) => onChange({ ...range, to })} />
    </div>
  )
}
