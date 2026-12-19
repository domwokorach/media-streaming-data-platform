import { useState } from "react"
import type { DateRange } from "react-day-picker"
import { CalendarIcon } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Calendar } from "@/components/ui/calendar"
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { londonYmd } from "@/lib/format"
import type { Filters } from "@/lib/filters"
import type { Range } from "@/lib/types"

const PRESETS: [string, string][] = [["today", "Today"], ["yesterday", "Yesterday"], ["this_week", "This week"], ["last_week", "Last week"], ["this_month", "This month"],
  ["last_month", "Last month"], ["last_30_days", "Last 30 days"], ["last_90_days", "Last 90 days"], ["this_year", "This year"], ["last_year", "Last year"]]

const toDate = (ymd: string): Date => { const [y, m, d] = ymd.split("-").map(Number); return new Date(y, m - 1, d) }

/** Reporting-period selector: preset list plus a range calendar (ReUI c-calendar-22 composition: Calendar in a Card-style popover
 *  with the resolved period listed beneath). Dates are YYYY-MM-DD in Europe/London, shared with the vanilla dashboard filters. */
export function PeriodPicker({ filters, onChange, range, previous }: { filters: Filters; onChange: (p: Partial<Filters>) => void; range?: Range; previous?: Range | null }) {
  const [open, setOpen] = useState(false)
  const [draft, setDraft] = useState<DateRange | undefined>(range ? { from: toDate(range.start_date), to: toDate(range.end_date) } : undefined)
  const label = range ? `${range.start_date} to ${range.end_date}` : "Select period"
  const apply = () => { if (draft?.from && draft.to) { onChange({ preset: "custom", start: londonYmd(draft.from), end: londonYmd(draft.to) }); setOpen(false) } }
  return (
    <div className="flex flex-wrap items-center gap-2">
      <Select value={filters.start && filters.end ? "custom" : filters.preset} onValueChange={(v) => v && v !== "custom" && onChange({ preset: String(v) })}>
        <SelectTrigger size="sm" className="w-40" aria-label="Reporting period preset">
          <SelectValue>{filters.start && filters.end ? "Custom range" : PRESETS.find(([k]) => k === filters.preset)?.[1] ?? filters.preset}</SelectValue>
        </SelectTrigger>
        <SelectContent>{PRESETS.map(([k, l]) => <SelectItem key={k} value={k}>{l}</SelectItem>)}</SelectContent>
      </Select>
      <Popover open={open} onOpenChange={setOpen}>
        <PopoverTrigger render={<Button variant="outline" size="sm" aria-label={`Reporting period ${label}. Change period`} />}><CalendarIcon aria-hidden="true" />{label}</PopoverTrigger>
        <PopoverContent align="start" className="w-auto max-w-[calc(100vw-1rem)] p-3">
          <Calendar mode="range" selected={draft} onSelect={setDraft} numberOfMonths={1} className="bg-transparent p-0" />
          <div className="mt-2 grid gap-1 border-t pt-2 text-xs">
            <p><span className="text-muted-foreground">Selected: </span>{draft?.from ? londonYmd(draft.from) : "-"} to {draft?.to ? londonYmd(draft.to) : "-"}</p>
            {previous && <p><span className="text-muted-foreground">Compared with: </span>{previous.start_date} to {previous.end_date}</p>}
            <p className="text-muted-foreground">Times in Europe/London.</p>
          </div>
          <div className="mt-2 flex justify-end gap-2"><Button variant="ghost" size="sm" onClick={() => setOpen(false)}>Cancel</Button><Button size="sm" onClick={apply} disabled={!draft?.from || !draft.to}>Apply</Button></div>
        </PopoverContent>
      </Popover>
      <label className="flex w-auto items-center justify-start gap-2 text-left text-sm"><input type="checkbox" checked={filters.compare} onChange={(e) => onChange({ compare: e.target.checked })} className="size-4 w-4 shrink-0" />Compare with previous period</label>
    </div>
  )
}
