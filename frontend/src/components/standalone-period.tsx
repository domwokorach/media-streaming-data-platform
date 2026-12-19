import { createContext, useContext } from "react"
import { PeriodPicker } from "@/components/period-picker"
import { useApi } from "@/lib/api"
import { periodQuery, useFilters } from "@/lib/filters"
import type { Range1 } from "@/lib/types"

/** Inside the app shell the header owns the reporting-period picker; pages rendered by the legacy bridge show their own. */
export const ShellContext = createContext(false)
export function StandalonePeriod() {
  const inShell = useContext(ShellContext)
  const [f, setF] = useFilters()
  const rng = useApi<Range1>(inShell ? null : `/analytics/range${periodQuery(f)}`)
  if (inShell) return null
  return <PeriodPicker filters={f} onChange={setF} range={rng.data?.range} />
}
