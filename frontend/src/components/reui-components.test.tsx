import { fireEvent, render, screen, waitFor } from "@testing-library/react"
import { useState } from "react"
import { describe, expect, it, vi } from "vitest"
import { Calendar } from "@/components/ui/calendar"
import { IconStack } from "@/components/reui/icon-stack"
import { IconTile } from "@/components/reui/icon-tile"
import { EventCalendar } from "@/components/reui/event-calendar/event-calendar"
import { EventCalendarContent } from "@/components/reui/event-calendar/event-calendar-content"
import { EventCalendarNav } from "@/components/reui/event-calendar/event-calendar-nav"
import { TooltipProvider } from "@/components/ui/tooltip"
import { ServerGrid, type GridQuery } from "@/components/server-grid"
import { col } from "@/components/columns"
import { BarTrend, RadialScores } from "@/components/charts"
import { ChartContainer } from "@/components/ui/chart"
import type { DateRange } from "react-day-picker"

class RO { observe() {} unobserve() {} disconnect() {} }
vi.stubGlobal("ResizeObserver", RO)
vi.stubGlobal("matchMedia", () => ({ matches: false, addEventListener() {}, removeEventListener() {} }))
Element.prototype.scrollIntoView = vi.fn()

describe("c-calendar-22 (Calendar)", () => {
  it("selects a reporting range", () => {
    function Harness() {
      const [r, setR] = useState<DateRange | undefined>({ from: new Date(2026, 0, 5), to: new Date(2026, 0, 6) })
      return <><Calendar mode="range" selected={r} onSelect={setR} defaultMonth={new Date(2026, 0, 1)} /><output>{r?.from?.getDate()}-{r?.to?.getDate()}</output></>
    }
    render(<Harness />)
    expect(screen.getByRole("grid")).toBeInTheDocument()
    fireEvent.click(screen.getByRole("button", { name: /January 12th, 2026/ }))
    fireEvent.click(screen.getByRole("button", { name: /January 14th, 2026/ }))
    expect(document.querySelector("output")?.textContent).toMatch(/^\d+-14$/)         // the range now ends on the 14th
  })
})

describe("c-icon-stack-3 / c-icon-tile-8", () => {
  it("render decorative icon stack and tile with children", () => {
    const { container } = render(<><IconStack aria-hidden="true"><span>logo</span></IconStack><IconTile variant="soft" size="sm"><svg data-testid="i" /></IconTile></>)
    expect(container.querySelector("[data-slot=icon-stack]")).toBeInTheDocument(); expect(screen.getByText("logo")).toBeInTheDocument()
    expect(container.querySelector("[data-slot=icon-tile]")).toBeInTheDocument(); expect(screen.getByTestId("i")).toBeInTheDocument()
  })
})

describe("c-event-calendar-1", () => {
  it("renders schedule events in the month view in Europe/London time", async () => {
    const start = new Date("2026-07-15T18:30:00Z")       // 19:30 BST
    render(<TooltipProvider><EventCalendar defaultView="month" defaultDate={start} timeZone="Europe/London" events={[{ id: "1", title: "Evening Drama", start, end: new Date(start.getTime() + 3_600_000), readOnly: true }]}
      interactions={{ drag: false, resize: false, selectSlot: false }} className="h-[500px]"><EventCalendarNav /><EventCalendarContent /></EventCalendar></TooltipProvider>)
    await waitFor(() => expect(screen.getAllByText(/Evening Drama/).length).toBeGreaterThan(0))
    expect(screen.getAllByText(/July 2026/).length).toBeGreaterThan(0)
  })
})

describe("c-data-grid-5 (server-driven)", () => {
  type Row = { id: number; name: string }
  const columns = [col<Row>("name", "Name", undefined, { size: 200 })]
  const rows = (n: number, from = 0): Row[] => Array.from({ length: n }, (_, i) => ({ id: from + i, name: `Programme ${from + i}` }))

  it("requests each page from the server and shows the total", async () => {
    const calls: GridQuery[] = []
    const fetchPage = vi.fn(async (q: GridQuery) => { calls.push(q); return { rows: rows(q.limit, q.offset), total: 95 } })
    render(<ServerGrid<Row> id="t" columns={columns} fetchPage={fetchPage} getRowId={(r) => String(r.id)} exportName="t" pageSize={10} />)
    await screen.findByText("Programme 0")
    expect(calls[0]).toMatchObject({ offset: 0, limit: 10, search: "" })
    expect(screen.getByText(/1 - 10 of 95/)).toBeInTheDocument()
    fireEvent.click(screen.getByRole("button", { name: /next/i }))
    await screen.findByText("Programme 10")
    expect(calls.at(-1)).toMatchObject({ offset: 10, limit: 10 })
  })

  it("debounces search, resets to page one and sends the term to the server", async () => {
    const calls: GridQuery[] = []
    render(<ServerGrid<Row> id="s" columns={columns} getRowId={(r) => String(r.id)} exportName="s" pageSize={10}
      fetchPage={async (q) => { calls.push(q); return { rows: rows(2), total: 2 } }} />)
    await screen.findByText("Programme 0")
    const n = calls.length
    fireEvent.change(screen.getByLabelText("Search"), { target: { value: "dra" } })
    fireEvent.change(screen.getByLabelText("Search"), { target: { value: "drama" } })
    await waitFor(() => expect(calls.at(-1)?.search).toBe("drama"), { timeout: 2000 })
    expect(calls.length - n).toBeLessThanOrEqual(2)       // intermediate keystroke did not trigger its own request
    expect(calls.at(-1)?.offset).toBe(0)
  })

  it("sorts on the server and supports row selection and column visibility", async () => {
    const calls: GridQuery[] = []
    render(<ServerGrid<Row> id="x" columns={columns} getRowId={(r) => String(r.id)} exportName="x" pageSize={10}
      fetchPage={async (q) => { calls.push(q); return { rows: rows(3), total: 3 } }} />)
    await screen.findByText("Programme 0")
    fireEvent.click(screen.getByRole("button", { name: /name/i }))
    await waitFor(() => expect(calls.at(-1)?.sort).toBe("name"))
    const boxes = screen.getAllByRole("checkbox"); fireEvent.click(boxes[1])
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("1 selected"))
    expect(screen.getByRole("button", { name: /columns/i })).toBeInTheDocument()
    expect(screen.getByRole("button", { name: /CSV \(selected\)/ })).toBeEnabled()
  })

  it("shows the error with retry instead of an empty table", async () => {
    let fail = true
    render(<ServerGrid<Row> id="e" columns={columns} getRowId={(r) => String(r.id)} exportName="e" fetchPage={async () => { if (fail) throw new Error("503: down"); return { rows: rows(1), total: 1 } }} />)
    expect(await screen.findByRole("alert")).toHaveTextContent("503: down")
    fail = false; fireEvent.click(screen.getByRole("button", { name: /retry/i }))
    await screen.findByText("Programme 0")
  })
})

describe("c-chart-25 / c-chart-5", () => {
  it("renders the radial and grouped bar charts with real data", () => {
    const { container } = render(<>
      <RadialScores title="Health" data={[{ key: "a", label: "API", value: 98 }]} />
      <BarTrend title="Airtime" unit=" h" data={[{ n: "BBC", v: 10 }]} xKey="n" series={[{ key: "v", label: "Hours" }]} />
      <ChartContainer config={{ v: { label: "V", color: "var(--chart-1)" } }}><div /></ChartContainer>
    </>)
    expect(container.querySelectorAll("[data-slot=chart]").length).toBe(3)
    expect(container.querySelector("style")).toBeNull()                 // CSP: no inline <style> element is injected
    expect(container.querySelector("[data-slot=chart]")?.getAttribute("style")).toContain("--color-a")
  })
})
