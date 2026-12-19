import { describe, expect, it } from "vitest"
import { loadLayout, periodQuery, saveLayout } from "./filters"

const base = { preset: "last_30_days", start: "", end: "", compare: true, granularity: "day" }
describe("filters", () => {
  it("builds the same period query the API expects", () => {
    expect(periodQuery(base)).toBe("?preset=last_30_days&granularity=day&compare=true")
    expect(periodQuery({ ...base, start: "2026-01-01", end: "2026-01-31" })).toBe("?preset=custom&start_date=2026-01-01&end_date=2026-01-31&granularity=day&compare=true")
    expect(periodQuery({ ...base, compare: false }, { limit: 5 })).toBe("?preset=last_30_days&granularity=day&limit=5")
  })
  it("saves and restores panel layouts, tolerating corrupt storage", () => {
    saveLayout("t", { primary: 70, secondary: 30 })
    expect(loadLayout("t")).toEqual({ primary: 70, secondary: 30 })
    localStorage.setItem("panel-layout:bad", "{not json"); expect(loadLayout("bad")).toBeUndefined()
    expect(loadLayout("missing")).toBeUndefined()
  })
})
