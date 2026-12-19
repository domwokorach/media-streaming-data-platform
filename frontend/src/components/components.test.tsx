import { render, screen } from "@testing-library/react"
import { UsersIcon } from "lucide-react"
import { describe, expect, it, vi } from "vitest"
import { MetricTile } from "./metric-tile"
import { BarTrend, RadialScores } from "./charts"
import { BrandMark } from "./brand"
import { SplitView } from "./split-view"
import { ErrorBlock } from "./states"

class RO { observe() {} unobserve() {} disconnect() {} }
vi.stubGlobal("ResizeObserver", RO)

describe("MetricTile", () => {
  it("shows N/A instead of a value when unavailable", () => {
    render(<MetricTile icon={UsersIcon} label="Audience" value="123" unavailable sub="No source" />)
    expect(screen.getByText("N/A")).toBeInTheDocument(); expect(screen.queryByText("123")).toBeNull(); expect(screen.getByText("No source")).toBeInTheDocument()
  })
  it("shows the value when available", () => {
    render(<MetricTile icon={UsersIcon} label="Channels" value="27" />)
    expect(screen.getByText("27")).toBeInTheDocument()
  })
})

describe("charts", () => {
  it("lists missing radial measurements as N/A and never plots them as zero", () => {
    render(<RadialScores title="Health" data={[{ key: "a", label: "API", value: 99.5 }, { key: "b", label: "Cache", value: null }]} />)
    expect(screen.getByText("Cache").nextSibling).toHaveTextContent("N/A"); expect(screen.getByText("API").nextSibling).toHaveTextContent("99.5%")
    expect(screen.getByRole("img", { name: /API 99.5%/ })).toBeInTheDocument()
  })
  it("shows an empty state, the unit and the period when there is no data", () => {
    render(<BarTrend title="Airtime" unit=" h" period="2026-01-01 to 2026-01-31" data={[]} xKey="x" series={[{ key: "v", label: "V" }]} empty="Nothing ingested" />)
    expect(screen.getByText("Nothing ingested")).toBeInTheDocument(); expect(screen.getByText(/Unit: h/)).toBeInTheDocument(); expect(screen.getByText(/2026-01-01 to 2026-01-31/)).toBeInTheDocument()
  })
  it("attributes the source", () => {
    render(<BarTrend title="T" data={[]} xKey="x" series={[{ key: "v", label: "V" }]} source="TVmaze" />)
    expect(screen.getByText(/Source: TVmaze/)).toBeInTheDocument()
  })
})

describe("BrandMark", () => {
  it("falls back to initials when there is no logo or it is not https", () => {
    const { container, rerender } = render(<BrandMark name="Channel Four" logo={null} />)
    expect(container).toHaveTextContent("CF"); expect(container.querySelector("img")).toBeNull()
    rerender(<BrandMark name="BBC" logo={{ url: "http://insecure.example/x.png" }} />)
    expect(container.querySelector("img")).toBeNull()
    rerender(<BrandMark name="BBC" logo={{ url: "https://cdn.brandfetch.io/bbc.co.uk?c=abc" }} />)
    expect(container.querySelector("img")).toHaveAttribute("src", "https://cdn.brandfetch.io/bbc.co.uk?c=abc")
  })
})

describe("SplitView", () => {
  it("stacks on small screens and keeps the secondary pane in a closed drawer", () => {
    vi.stubGlobal("matchMedia", () => ({ matches: false, addEventListener() {}, removeEventListener() {} }))
    render(<SplitView id="t" primary={<p>primary</p>} secondary={<p>secondary</p>} secondaryTitle="Details" open={false} onClose={() => undefined} />)
    expect(screen.getByText("primary")).toBeInTheDocument(); expect(screen.queryByText("secondary")).toBeNull()
  })
  it("renders a resizable split with a labelled handle on desktop", () => {
    vi.stubGlobal("matchMedia", () => ({ matches: true, addEventListener() {}, removeEventListener() {} }))
    render(<SplitView id="t2" primary={<p>primary</p>} secondary={<p>secondary</p>} secondaryTitle="Details" open={false} onClose={() => undefined} />)
    expect(screen.getByText("primary")).toBeInTheDocument(); expect(screen.getByText("secondary")).toBeInTheDocument()
    expect(screen.getByRole("separator")).toBeInTheDocument()
  })
})

describe("ErrorBlock", () => {
  it("announces the error and offers retry", () => {
    const retry = vi.fn(); render(<ErrorBlock error={new Error("502: down")} retry={retry} />)
    expect(screen.getByRole("alert")).toHaveTextContent("502: down"); screen.getByRole("button", { name: /retry/i }).click(); expect(retry).toHaveBeenCalled()
  })
})
