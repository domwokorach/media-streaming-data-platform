import { render, screen } from "@testing-library/react"
import { beforeEach, describe, expect, it, vi } from "vitest"
import { clearApiCache } from "@/lib/api"
import Audience from "./audience"

class RO { observe() {} unobserve() {} disconnect() {} }
vi.stubGlobal("ResizeObserver", RO)
vi.stubGlobal("matchMedia", (q: string) => ({ matches: false, media: q, addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {} }))
const json = (b: unknown, status = 200) => Promise.resolve(new Response(JSON.stringify(b), { status }))
function mock(routes: Record<string, unknown>) {
  vi.stubGlobal("fetch", vi.fn((url: string) => {
    const hit = Object.entries(routes).find(([k]) => url.includes(k))
    return hit ? json(hit[1]) : json({ detail: "not mocked" }, 404)
  }))
}
const EMPTY = { source: "Barb", source_url: "https://www.barb.co.uk/x", available: false, period: null, channels: [], broadcasters: [], total_reach: null, last_updated: null, reason: "No Barb weekly viewing summary has been imported." }
const s3 = (over: object) => ({ region: "eu-west-2", access: "iam-role", private_bucket: true, check_interval_seconds: 3600, notice: "n", sources: [{
  id: "barb", title: "Barb weekly viewing summary", key: "barb/raw/Weekly-Viewing-Summary-Report.csv", kind: "audience", attribution: "a", classification: "c", persistence: "s3",
  state: "needs_period", imports: [], error: null, last_run: null, object: { size_bytes: 16755, last_modified: null, imported: false },
  awaiting: "The file is present and is imported only once its reporting period is supplied.", ...over }] })

beforeEach(() => clearApiCache())

describe("UK Television Audience (Barb) page", () => {
  it("explains why nothing is shown when the S3 file is waiting for reporting dates, and shows no audience figure", async () => {
    mock({ "/api/audience/history": { available: false }, "/api/viewing-hours": { available: false }, "/api/audience": EMPTY, "/ingestion/s3/status": s3({}) })
    const { container } = render(<Audience />)
    expect(await screen.findByText("No Barb audience data imported yet")).toBeInTheDocument()
    expect(await screen.findByText(/Barb file in S3: Needs reporting dates/)).toBeInTheDocument()
    expect(screen.getByText(/16.4 KB export is present/)).toBeInTheDocument()
    expect(screen.getByText(/only once its reporting period is supplied/)).toBeInTheDocument()
    expect(container.textContent).not.toMatch(/NaN|undefined|\bnull\b|\d+(\.\d)?%/)
  })

  it("still renders the empty state when the S3 status endpoint is unavailable", async () => {
    mock({ "/api/audience/history": { available: false }, "/api/viewing-hours": { available: false }, "/api/audience": EMPTY })
    render(<Audience />)
    expect(await screen.findByText("No Barb audience data imported yet")).toBeInTheDocument()
    expect(screen.queryByText(/Barb file in S3/)).toBeNull()
  })
})
