import { render, screen } from "@testing-library/react"
import { beforeEach, describe, expect, it, vi } from "vitest"
import { clearApiCache } from "@/lib/api"
import { Monthly } from "./analytics-series"

class RO { observe() {} unobserve() {} disconnect() {} }
vi.stubGlobal("ResizeObserver", RO)
vi.stubGlobal("matchMedia", (q: string) => ({ matches: false, media: q, addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {} }))

const point = (bucket: string, broadcasts: number | null, coverage: string) => ({ bucket, coverage, broadcasts, scheduled_hours: broadcasts == null ? null : broadcasts / 2, previous_broadcasts: null, average_audience: null })
const env = (comparison: object, coverage: object) => ({
  range: { start_date: "2026-12-01", end_date: "2026-12-31", days: 31 }, previous_range: { start_date: "2026-11-01", end_date: "2026-11-30", days: 30 }, notice: null,
  data: { points: [point("2026-12-01", 0, "complete"), point("2026-12-02", null, "missing")], stacked_channels: [], bucket_keys: ["2026-12-01", "2026-12-02"],
    totals: { broadcasts: 0, previous_broadcasts: null, change_pct: null, scheduled_hours: 0, viewing_hours: null }, coverage, comparison, audience_available: false, channel_ranking: [] },
})
const json = (b: unknown) => Promise.resolve(new Response(JSON.stringify(b), { status: 200 }))
beforeEach(() => { clearApiCache(); location.hash = "#/monthly" })

describe("period analytics with incomplete schedule history", () => {
  it("says days are missing, never shows them as zero, and explains why there is no comparison", async () => {
    vi.stubGlobal("fetch", vi.fn(() => json(env(
      { available: false, basis: null, days: 20, reason: "Schedule history is incomplete for 19 days of the previous period, so no comparison is calculated." },
      { days: 31, complete_days: 1, partial_days: 0, missing_days: 30, pending_days: 0, complete: false }))))
    render(<Monthly />)
    expect(await screen.findByText(/30 days have no schedule loaded yet/)).toBeInTheDocument()
    expect(screen.getByText(/shown as gaps, never as zero broadcasts/)).toBeInTheDocument()
    expect(screen.getByText(/so no comparison is calculated/)).toBeInTheDocument()
  })
  it("labels a like-for-like comparison with the elapsed days", async () => {
    const e = env({ available: true, basis: "elapsed", days: 20, reason: null, previous_range: { start_date: "2026-11-01", end_date: "2026-11-20" } },
      { days: 31, complete_days: 31, partial_days: 0, missing_days: 0, pending_days: 0, complete: true })
    e.data.totals = { broadcasts: 456, previous_broadcasts: 380, change_pct: 20, scheduled_hours: 356, viewing_hours: null }
    vi.stubGlobal("fetch", vi.fn(() => json(e)))
    render(<Monthly />)
    expect(await screen.findByText(/380 broadcasts in 2026-11-01 to 2026-11-20 \(same 20 days\)/)).toBeInTheDocument()
  })
})
