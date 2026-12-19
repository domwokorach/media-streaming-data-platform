import { useCallback, useEffect, useState } from "react"
import { qs } from "./api"

/** The same global filter object the vanilla dashboard keeps in localStorage ("filters"), so both UIs share one reporting period. */
export interface Filters { preset: string; start: string; end: string; compare: boolean; granularity: string }
const DEFAULT: Filters = { preset: "last_30_days", start: "", end: "", compare: true, granularity: "day" }
const KEY = "filters"
const EVENT = "msdp-filters"

function read(): Filters {
  try {
    return { ...DEFAULT, ...(JSON.parse(localStorage.getItem(KEY) || "{}") as Partial<Filters>) }
  } catch {
    return DEFAULT
  }
}

export function useFilters(): [Filters, (patch: Partial<Filters>) => void] {
  const [f, setF] = useState<Filters>(read)
  useEffect(() => {
    const on = () => setF(read())
    window.addEventListener(EVENT, on)
    return () => window.removeEventListener(EVENT, on)
  }, [])
  const update = useCallback((patch: Partial<Filters>) => {
    const next = { ...read(), ...patch }
    if (patch.preset && patch.preset !== "custom") { next.start = ""; next.end = "" }
    try { localStorage.setItem(KEY, JSON.stringify(next)) } catch { /* storage blocked: state stays in memory */ }
    window.dispatchEvent(new Event(EVENT))
    window.dispatchEvent(new CustomEvent("msdp-filters-saved", { detail: next }))   // lets the vanilla shell refresh its in-memory copy
    setF(next)
  }, [])
  return [f, update]
}

export function periodQuery(f: Filters, extra: Record<string, string | number | boolean | undefined> = {}): string {
  const custom = f.start && f.end
  return qs({ preset: custom ? "custom" : f.preset, start_date: custom ? f.start : "", end_date: custom ? f.end : "", granularity: f.granularity, compare: f.compare, ...extra })
}

/** Panel layouts are remembered per browser; an unreadable store simply means the default layout. */
export function loadLayout(id: string): Record<string, number> | undefined {
  try {
    const raw = JSON.parse(localStorage.getItem(`panel-layout:${id}`) || "null")
    return raw && typeof raw === "object" ? (raw as Record<string, number>) : undefined
  } catch {
    return undefined
  }
}
export function saveLayout(id: string, layout: Record<string, number>): void {
  try { localStorage.setItem(`panel-layout:${id}`, JSON.stringify(layout)) } catch { /* ignore */ }
}
