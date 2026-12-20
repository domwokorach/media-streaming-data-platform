import { fireEvent, render, screen, waitFor, within } from "@testing-library/react"
import { beforeEach, describe, expect, it, vi } from "vitest"
import { clearApiCache } from "@/lib/api"
import Ofcom from "./ofcom"

class RO { observe() {} unobserve() {} disconnect() {} }
vi.stubGlobal("ResizeObserver", RO)
vi.stubGlobal("matchMedia", (q: string) => ({ matches: false, media: q, addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {} }))

const FRESH = { state: "current", ingested_at: "2026-12-20T10:00:00+00:00", checked_at: "2026-12-20T12:00:00+00:00", age_seconds: 7200, checked_age_seconds: 60, source_last_modified: "2026-12-20T09:00:00+00:00", latest_year: 2025, error: null }
const attribution = { publisher: "Ofcom", text: "Source: Ofcom. Ofcom/broadcasters.", licence_note: "n", classification: "industry-statistics", is_audience_measurement: false, notice: "n" }
const meta = (id: string, title: string, over: object = {}) => ({ dataset_id: id, title, sector: "tv", status: "valid", attribution, reporting_period: { first: 2013, last: 2025, granularity: "year", basis: "Year as published by Ofcom", label: "2013–2025" },
  freshness: FRESH, unit_note: "Value is CPI adjusted.", notes: [], issues: { errors: 0, warnings: 0 }, ...over })
const env = (datasets: object[], data: object, warnings: string[] = []) => ({ datasets, data, classification: "industry-statistics", is_audience_measurement: false, notice: "Not audience.", warnings })
const KPI = { id: "pay-tv-revenue", label: "Pay TV revenue", year: 2025, value: 6_216_269_544, previous: 6_185_000_000, units: "£", change: 31_000_000, change_pct: 0.5, dataset_id: "tv-industry", sector: "tv", price_base: 2025 }
const json = (b: unknown, status = 200) => Promise.resolve(new Response(JSON.stringify(b), { status }))

function mock(routes: Record<string, unknown | (() => Promise<Response>)>) {
  vi.stubGlobal("fetch", vi.fn((url: string) => {
    const hit = Object.entries(routes).find(([k]) => url.includes(k))
    if (!hit) return json({ detail: "not mocked" }, 404)
    return typeof hit[1] === "function" ? (hit[1] as () => Promise<Response>)() : json(hit[1])
  }))
}
const DATASETS = { items: [
  { id: "tv-industry", key: "tv-industry-revenue-output-spend.csv", format: "csv", sector: "tv", title: "TV industry revenue, output and spend", description: "", status: "valid", expected_columns: [], reporting_period: meta("x", "x").reporting_period, freshness: FRESH, rows: 728, size_bytes: 702792, attribution },
  { id: "telecoms", key: "telecoms-data.xlsx", format: "xlsx", sector: "telecoms", title: "UK telecoms", description: "", status: "not_ingested", expected_columns: [], reporting_period: null, freshness: { ...FRESH, state: "unavailable", checked_at: null }, rows: null, size_bytes: null, attribution: null },
], notice: "Ofcom industry statistics. Not audience viewing figures." }

beforeEach(() => { clearApiCache(); location.hash = "#/ofcom" })

describe("Ofcom Analytics page", () => {
  it("shows headline figures with value, year, unit, price basis and the source, period and freshness bar", async () => {
    mock({ "/ofcom/analytics/overview": env([meta("tv-industry", "TV industry revenue, output and spend")], { kpis: [KPI], datasets: [] }) })
    render(<Ofcom />)
    expect(await screen.findByText("Pay TV revenue")).toBeInTheDocument()
    expect(screen.getByText("£6.2bn")).toBeInTheDocument()
    expect(screen.getByText(/2025 · \+0.5% on 2024 · 2025 prices/)).toBeInTheDocument()
    const bar = screen.getByTestId("source-tv-industry")
    expect(within(bar).getByText("Reporting period 2013–2025")).toBeInTheDocument()
    expect(within(bar).getByText(/Current · verified against source/)).toBeInTheDocument()
    expect(within(bar).getByText(/Source: Ofcom\. Ofcom\/broadcasters/)).toBeInTheDocument()
    expect(within(bar).getByText(/Latest year in data:/)).toHaveTextContent("2025")
    expect(screen.getByText(/not audience viewing figures/i)).toBeInTheDocument()
  })

  it("says a dataset is unavailable instead of estimating it", async () => {
    mock({ "/ofcom/analytics/overview": env([meta("tv-industry", "TV")], { kpis: [KPI], datasets: [] }, ["Telecoms is unavailable"]) })
    render(<Ofcom />)
    expect(await screen.findByText(/Telecoms is unavailable/)).toHaveTextContent("omitted rather than estimated")
  })

  it("flags stale data and the reason", async () => {
    mock({ "/ofcom/analytics/overview": env([meta("tv-industry", "TV", { freshness: { ...FRESH, state: "stale", error: "access_denied" } })], { kpis: [KPI], datasets: [] }) })
    render(<Ofcom />)
    expect(await screen.findByText(/Stale · source check failed \(access_denied\)/)).toBeInTheDocument()
  })

  it("shows an explicit error and no numbers when the API is down", async () => {
    mock({ "/ofcom/analytics/overview": () => json({ detail: "Ofcom data unavailable (no_credentials)" }, 503) })
    render(<Ofcom />)
    expect(await screen.findByRole("alert")).toHaveTextContent("Ofcom data unavailable (no_credentials)")
    expect(screen.queryByText(/£/)).toBeNull()
  })

  it("switches tab by route and loads only that tab's data", async () => {
    mock({ "/ofcom/analytics/overview": env([meta("tv-industry", "TV")], { kpis: [KPI], datasets: [] }), "/ofcom/datasets": DATASETS })
    render(<Ofcom />)
    await screen.findByText("Pay TV revenue")
    fireEvent.click(screen.getByRole("tab", { name: "Datasets and schema" }))
    expect(location.hash).toBe("#/ofcom/datasets")
    const calls = (fetch as unknown as { mock: { calls: string[][] } }).mock.calls.map((c) => c[0])
    expect(calls.some((u) => u.includes("/ofcom/analytics/radio"))).toBe(false)
  })

  it("lists datasets with validation state, 'Not loaded yet' for unloaded ones, and expands the schema", async () => {
    location.hash = "#/ofcom/datasets"
    const detail = { dataset: meta("tv-industry", "TV industry revenue, output and spend"), key: "k", format: "csv", sample: [{ Year: "2025", Value: "91,506" }], source: { size_bytes: 1, last_modified: null }, processing: null,
      schema: { expected: [], rows: 728, sheet: null, columns: [{ name: "Year", declared: "int", observed: { int: 728 }, nulls: 0, null_pct: 0, distinct: 13, distinct_capped: false, min: 2013, max: 2025 }],
        issues: [{ level: "warning", code: "unexpected_columns", message: "Columns not in the expected schema: Extra", count: 1, examples: ["Extra"] }] } }
    mock({ "/ofcom/datasets/tv-industry": detail, "/ofcom/datasets": DATASETS })
    render(<Ofcom />)
    expect(await screen.findByText("Valid")).toBeInTheDocument()
    expect(screen.getByText("Not loaded yet")).toBeInTheDocument()
    expect(screen.getAllByText("N/A").length).toBeGreaterThan(0)
    fireEvent.click(screen.getAllByRole("button", { name: "Show schema" })[0])
    await waitFor(() => expect(screen.getByText(/Columns not in the expected schema: Extra/)).toBeInTheDocument())
    expect(screen.getByRole("columnheader", { name: "Expected" })).toBeInTheDocument()
    expect(screen.getByText("2013 to 2025")).toBeInTheDocument()
  })

  it("never renders NaN, undefined or null as text", async () => {
    mock({ "/ofcom/analytics/overview": env([meta("tv-industry", "TV")], { kpis: [{ ...KPI, previous: null, change: null, change_pct: null, price_base: null }], datasets: [] }) })
    const { container } = render(<Ofcom />)
    await screen.findByText("Pay TV revenue")
    expect(container.textContent).not.toMatch(/NaN|undefined|\bnull\b/)
    expect(screen.getByText(/no prior-year figure/)).toBeInTheDocument()
  })

  const barb = (over: object = {}) => ({ id: "barb", title: "Barb weekly viewing summary", key: "barb/raw/Weekly-Viewing-Summary-Report.csv", kind: "audience", attribution: "Source: Barb. Imported from an operator-supplied export.",
    classification: "Official audience measurement (Barb)", persistence: "s3", state: "not_imported", imports: [], error: null, last_run: null, object: { size_bytes: 16755, last_modified: "2026-12-20T13:35:45+00:00", imported: false }, ...over })
  const s3 = (b: object) => ({ region: "eu-west-2", access: "iam-role", private_bucket: true, check_interval_seconds: 3600, notice: "Barb figures are historical reporting periods imported from files, never real-time.", sources: [b, DATASETS.items[0]] })

  it("S3 ingestion: a Barb file without reporting dates is shown as needing them, with nothing imported", async () => {
    location.hash = "#/ofcom/ingestion"
    mock({ "/ingestion/s3/status": s3(barb({ state: "needs_period", last_run: { status: "needs_period", message: "The file verified but states no reporting dates.", at: "2026-12-20T14:00:00+00:00" } })) })
    render(<Ofcom />)
    expect(await screen.findByText("Needs reporting dates")).toBeInTheDocument()
    expect(screen.getByText(/states no reporting dates/)).toBeInTheDocument()
    expect(screen.getByText("Private bucket")).toBeInTheDocument(); expect(screen.getByText("Access: IAM role")).toBeInTheDocument()
    expect(screen.queryByText("Reporting period")).toBeNull()
    expect(document.body.textContent).not.toMatch(/media-streaming-ofcom-data|AKIA/)
  })

  it("S3 ingestion: an imported period shows the verified definitions and says it is historical, not real-time", async () => {
    location.hash = "#/ofcom/ingestion"
    mock({ "/ingestion/s3/status": s3(barb({ state: "imported", object: { size_bytes: 1, last_modified: null, imported: true }, imports: [{ period_type: "four_week", period_start: "2026-11-02", period_end: "2026-11-29", channels: 8, imported_at: "2026-12-20T14:00:00+00:00", sha256: "abc", revision: false }],
      definitions: { measurement: "Total Four Screen Viewing (As Viewed)", universe: "UK TV & Broadband Households", universe_size: 1000000, period_type: "four_week", reach: "thousands (000s) and %", share: "% of total TV viewing time",
        minutes: "average daily minutes per person", latest_period: { start: "2026-11-02", end: "2026-11-29" }, historical: "A reporting period published after the fact and imported from a file. It is not real-time." } })) })
    render(<Ofcom />)
    expect(await screen.findByText("Imported", { selector: "span,div" , ignore: "th" })).toBeInTheDocument()
    expect(screen.getByText("average daily minutes per person")).toBeInTheDocument()
    expect(screen.getByText(/It is not real-time/)).toBeInTheDocument()
    expect(screen.getAllByText("2026-11-02 to 2026-11-29")).toHaveLength(2)      // definitions block and the imports table
    expect(screen.getByText(/never real-time/)).toBeInTheDocument()
  })
})

