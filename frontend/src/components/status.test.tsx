import { render, screen } from "@testing-library/react"
import { describe, expect, it } from "vitest"
import { Delta, Freshness, YtStatusBadge } from "./status"
import type { Change } from "@/lib/types"

const ch = (o: Partial<Change>): Change => ({ current: 1, previous: 1, absolute_change: null, percent_change: null, direction: "unavailable", reason: null, ...o })

describe("Delta", () => {
  it("shows direction, absolute and percentage change with a screen-reader label", () => {
    render(<Delta change={ch({ direction: "up", absolute_change: 200, percent_change: 25 })} />)
    expect(screen.getByText(/Up:/)).toBeTruthy()
    expect(screen.getByText(/\+200/)).toBeTruthy()
    expect(screen.getByText(/\+25%/)).toBeTruthy()
  })
  it("shows a negative change as down", () => {
    render(<Delta change={ch({ direction: "down", absolute_change: -5, percent_change: -10 })} />)
    expect(screen.getByText(/Down:/)).toBeTruthy()
  })
  it("never turns an unavailable comparison into zero", () => {
    render(<Delta change={ch({ direction: "unavailable", reason: "previous missing" })} />)
    expect(screen.getByText("No comparison")).toBeTruthy()
    expect(screen.queryByText(/0%/)).toBeNull()
  })
  it("reports a zero denominator as an absolute change only", () => {
    render(<Delta change={ch({ direction: "up", absolute_change: 5, percent_change: null })} />)
    expect(screen.getByText(/\+5/)).toBeTruthy()
    expect(screen.queryByText(/%/)).toBeNull()
  })
})

describe("YtStatusBadge", () => {
  it.each([["live", "Live"], ["not_live", "Not live"], ["scheduled", "Scheduled"], ["viewers_unavailable", "Live · viewers unavailable"], ["api_key_missing", "API key missing"],
    ["quota_exceeded", "Quota exceeded"], ["connection_error", "Connection error"], ["stale", "Stale data"]] as const)("%s is labelled %s", (status, label) => {
    render(<YtStatusBadge status={status} />)
    expect(screen.getByText(label)).toBeTruthy()
  })
})

describe("Freshness", () => {
  it("says never updated when there is no timestamp", () => {
    render(<Freshness at={null} />)
    expect(screen.getByText("Never updated")).toBeTruthy()
  })
})
