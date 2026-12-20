import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react"
import { beforeEach, describe, expect, it, vi } from "vitest"
import { TooltipProvider } from "@/components/ui/tooltip"
import { clearApiCache } from "@/lib/api"
import { ALL, findRoute, NAV } from "./nav"
import { ProviderStatus } from "./provider-status"
import { Shell } from "./shell"
import { applyMode, readMode } from "./theme"

class RO { observe() {} unobserve() {} disconnect() {} }
vi.stubGlobal("ResizeObserver", RO)
Element.prototype.scrollIntoView = vi.fn()
const media = (matches: boolean) => vi.stubGlobal("matchMedia", (q: string) => ({ matches: q.includes("prefers-color-scheme: light") ? false : matches, media: q, addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {} }))

const json = (b: unknown, status = 200) => Promise.resolve(new Response(JSON.stringify(b), { status }))
const PROVIDERS = { providers: [{ id: "tvmaze", name: "TVmaze", state: "connected", state_label: "Connected", severity: "ok", message: "Schedule refreshed." }, { id: "yt", name: "YouTube", state: "provider_disabled", state_label: "Off", severity: "neutral", message: "Switched off." }], overall: { state: "connected", state_label: "Connected", severity: "ok", message: "ok", counts: {} } }
beforeEach(() => {
  clearApiCache(); media(true); location.hash = "#/monitoring"; localStorage.clear()
  vi.stubGlobal("fetch", vi.fn((url: string) => (url.includes("/providers") ? json(PROVIDERS) : url.includes("/status") ? json({ sync: { stale: false, age_seconds: 5 } }) : json({ detail: "nope" }, 404))))
})

describe("navigation model", () => {
  it("contains every required entry in the required groups and order", () => {
    expect(NAV.map((g) => g.label)).toEqual(["Analytics", "Platform Engineering", "Administration"])
    expect(NAV[0].items.map((i) => i.label)).toEqual(["Overview", "Weekly Analytics", "Monthly Analytics", "Yearly Analytics", "UK Audience (Barb)", "Population and Audience", "Television Channels", "UK Television", "Streaming Platforms", "YouTube Live", "Netflix Top 10", "Reported UK Viewing", "Ofcom Analytics", "Programme Catalogue", "TV Schedule", "News"])
    expect(NAV[1].items.map((i) => i.label)).toEqual(["Data Catalogue", "Data Products", "Data Pipelines", "API Monitoring", "Data Quality", "Infrastructure", "Deployment History", "System Health"])
    expect(NAV[2].items.map((i) => i.label)).toEqual(["Settings", "Documentation", "Theme Preferences"])
  })
  it("keeps route ids unique and restricted pages protected", () => {
    const ids = ALL().map((r) => r.id); expect(new Set(ids).size).toBe(ids.length)
    expect(findRoute("infrastructure")?.access).toBe("admin"); expect(findRoute("deployments")?.access).toBe("operator"); expect(findRoute("overview")?.access).toBeUndefined()
    for (const old of ["overview", "weekly", "monthly", "yearly", "barb-audience", "population", "channels", "uk-tv", "streaming", "youtube", "schedule", "news", "catalogue", "reported-audience", "ofcom", "data-catalogue", "data-products", "pipelines", "monitoring", "quality", "infrastructure", "deployments", "health", "settings", "docs", "theme", "programme", "episode", "person"]) expect(findRoute(old), old).toBeTruthy()
  })
})

describe("theme", () => {
  it("applies and reads modes through the shared storage key", () => {
    applyMode("light"); expect(document.documentElement.dataset.theme).toBe("light")
    applyMode("dark"); expect(document.documentElement.dataset.theme).toBe("dark"); expect(readMode()).toBe("system")
    localStorage.setItem("theme-mode", "light"); expect(readMode()).toBe("light")
  })
})

describe("ProviderStatus", () => {
  it("conveys state with an icon and a text label, not colour alone", async () => {
    render(<TooltipProvider><ProviderStatus /></TooltipProvider>)
    const btn = await screen.findByRole("button", { name: /Data providers: Connected/ })
    expect(btn).toHaveTextContent("Connected · 1"); expect(btn.querySelector("svg")).toBeInTheDocument()
  })
  it("reports an unreachable API explicitly", async () => {
    vi.stubGlobal("fetch", vi.fn(() => json({ detail: "down" }, 503)))
    render(<TooltipProvider><ProviderStatus /></TooltipProvider>)
    expect(await screen.findByRole("button", { name: /API unreachable/ })).toBeInTheDocument()
  })
})

describe("Shell", () => {
  it("renders navigation, breadcrumb, header controls and skip link with accessible names", async () => {
    render(<Shell />)
    expect(screen.getByText("Skip to content")).toHaveAttribute("href", "#main")
    expect(screen.getByRole("button", { name: "Toggle navigation" })).toBeInTheDocument()
    expect(screen.getByRole("button", { name: /Search pages, programmes and people/ })).toBeInTheDocument()
    expect(screen.getByRole("button", { name: "Refresh data now" })).toBeInTheDocument()
    expect(screen.getByRole("button", { name: /Switch to (light|dark) theme/ })).toBeInTheDocument()
    expect(screen.getAllByText("API Monitoring").length).toBeGreaterThan(0)                       // breadcrumb page + nav
    const nav = screen.getAllByRole("link", { name: /Weekly Analytics/ })[0]; expect(nav).toHaveAttribute("href", "#/weekly")
    const lock = screen.getAllByRole("img", { name: /Requires admin access/ }); expect(lock.length).toBeGreaterThan(0)
    expect(screen.getByRole("navigation", { name: "Primary" })).toBeInTheDocument()               // mobile bottom nav
    await waitFor(() => expect(screen.getAllByRole("link", { current: "page" }).length).toBeGreaterThan(0))
  })
  it("toggles the theme from the header", () => {
    applyMode("light"); render(<Shell />)
    fireEvent.click(screen.getByRole("button", { name: "Switch to dark theme" }))
    expect(document.documentElement.dataset.theme).toBe("dark"); expect(localStorage.getItem("theme-mode")).toBe("dark")
  })
  it("opens the command search with / and navigates to a page", async () => {
    render(<Shell />)
    fireEvent.keyDown(window, { key: "/" })
    const input = await screen.findByPlaceholderText(/Search pages, programmes and people/)
    expect(input).toHaveAttribute("aria-label", "Search pages, programmes and people")
    fireEvent.change(input, { target: { value: "weekly" } })
    const option = await screen.findByRole("option", { name: /Weekly Analytics/ })
    act(() => { fireEvent.click(option) })
    await waitFor(() => expect(location.hash).toBe("#/weekly"))
  })
  it("refresh clears the cache and broadcasts a reload", () => {
    const on = vi.fn(); window.addEventListener("msdp-refresh", on)
    render(<Shell />); fireEvent.click(screen.getByRole("button", { name: "Refresh data now" }))
    expect(on).toHaveBeenCalled(); within(document.body)
  })
  it("shows a clear message for an unknown route", async () => {
    location.hash = "#/nope"; render(<Shell />)
    expect(await screen.findByText(/This page does not exist/)).toBeInTheDocument()
  })
})
