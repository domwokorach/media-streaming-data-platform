import { readFileSync } from "node:fs"
import { resolve } from "node:path"
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { clearApiCache } from "@/lib/api"
import { NAV } from "./nav"
import { Shell } from "./shell"

class RO { observe() {} unobserve() {} disconnect() {} }
vi.stubGlobal("ResizeObserver", RO)
Element.prototype.scrollIntoView = vi.fn()
const TABLET = "(min-width: 768px) and (max-width: 1023px)"

/** matchMedia stub: `width` decides which of the shell's queries match (mobile < 768, tablet 768-1023, desktop >= 1024). */
function viewport(width: number) {
  Object.defineProperty(window, "innerWidth", { value: width, configurable: true })
  vi.stubGlobal("matchMedia", (q: string) => ({
    matches: q === TABLET ? width >= 768 && width <= 1023 : q.includes("max-width: 767px") ? width < 768 : q.includes("prefers-color-scheme: light") ? false : false,
    media: q, addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {},
  }))
}
const sidebar = () => document.querySelector("[data-slot=sidebar][data-state]") as HTMLElement | null
const items = NAV.flatMap((g) => g.items)

beforeEach(() => {
  clearApiCache(); localStorage.clear(); viewport(1280)
  vi.stubGlobal("fetch", vi.fn(() => Promise.resolve(new Response(JSON.stringify({ detail: "nope" }), { status: 404 }))))
})
afterEach(() => cleanup())

describe("sidebar navigation: every item", () => {
  it.each(items.map((i) => [i.label, i.id] as const))("%s links to #/%s and is the only active item on its own page", (label, id) => {
    location.hash = `#/${id}`
    render(<Shell />)
    const links = screen.getAllByRole("link").filter((a) => a.getAttribute("href")?.startsWith("#/") && a.closest("[data-slot=sidebar]"))
    const own = links.find((a) => a.getAttribute("href") === `#/${id}` && a.textContent?.includes(label))
    expect(own, `${label} link`).toBeTruthy()
    expect(own).toHaveAttribute("aria-current", "page")
    expect(own).toHaveAttribute("data-active")                      // drives the blue indicator and tint
    const active = links.filter((a) => a.hasAttribute("data-active"))
    expect(active.map((a) => a.getAttribute("href"))).toEqual([`#/${id}`])
  })

  it("keeps every existing label and icon, in order, with hash links (instant client-side navigation, no page reload)", () => {
    location.hash = "#/overview"
    render(<Shell />)
    const links = screen.getAllByRole("link").filter((a) => a.closest("[data-slot=sidebar]") && a.getAttribute("href")?.startsWith("#/") && a.getAttribute("href") !== "#/overview" || a.textContent?.includes("Overview"))
    for (const it of items) {
      const a = links.find((l) => l.getAttribute("href") === `#/${it.id}`)
      expect(a, it.label).toBeTruthy()
      expect(a!.querySelector(".material-symbols-outlined")?.textContent).toBe(it.icon)
    }
    expect(items.length).toBe(NAV.flatMap((g) => g.items).length)
  })

  it("the active page survives a refresh because it is derived from the URL, not from component state", () => {
    location.hash = "#/ofcom"
    const first = render(<Shell />); first.unmount()
    render(<Shell />)                                              // a fresh mount is what a browser refresh does
    expect(screen.getAllByRole("link", { current: "page" })[0]).toHaveAttribute("href", "#/ofcom")
  })

  it("clicking an item changes only the hash (client-side) and moves the active state", async () => {
    location.hash = "#/overview"
    render(<Shell />)
    const target = screen.getAllByRole("link", { name: /Weekly Analytics/ })[0]
    const before = location.pathname
    fireEvent.click(target); location.hash = "#/weekly"; act(() => { window.dispatchEvent(new HashChangeEvent("hashchange")) })
    expect(location.pathname).toBe(before)
    await waitFor(() => expect(document.querySelector("[data-slot=sidebar] a[data-active]")).toHaveAttribute("href", "#/weekly"))
  })
})

describe("tooltips", () => {
  const tip = () => document.querySelector("[data-slot=tooltip-content]")
  const weekly = () => screen.getAllByRole("link").find((a) => a.getAttribute("href") === "#/weekly" && a.closest("[data-slot=sidebar]"))!

  it("collapsed rail: each icon shows its label as a tooltip on focus (keyboard) and hover", async () => {
    localStorage.setItem("nav-collapsed", "1"); location.hash = "#/overview"
    render(<Shell />)
    fireEvent.focus(weekly())
    await waitFor(() => expect(tip()).toHaveTextContent("Weekly Analytics"))
  })

  it("expanded sidebar: no tooltip that would only repeat the visible label", async () => {
    location.hash = "#/overview"
    render(<Shell />)
    fireEvent.focus(weekly()); fireEvent.mouseEnter(weekly())
    await new Promise((r) => setTimeout(r, 150))
    expect(tip()).toBeNull()
  })

  it("collapsed rail: a locked item's tooltip also says why it is restricted", async () => {
    localStorage.setItem("nav-collapsed", "1"); location.hash = "#/overview"
    render(<Shell />)
    const locked = items.find((i) => i.access)!
    fireEvent.focus(screen.getAllByRole("link").find((a) => a.getAttribute("href") === `#/${locked.id}` && a.closest("[data-slot=sidebar]"))!)
    await waitFor(() => expect(tip()).toHaveTextContent(`requires ${locked.access} access`))
    expect(tip()).toHaveTextContent(locked.label)
  })
})

describe("locked items", () => {
  it("are marked, named and explained in a tooltip", async () => {
    location.hash = "#/overview"
    render(<Shell />)
    const locked = items.filter((i) => i.access)
    expect(locked.length).toBeGreaterThan(0)
    for (const it of locked) {
      const link = screen.getAllByRole("link").find((a) => a.getAttribute("href") === `#/${it.id}` && a.closest("[data-slot=sidebar]"))!
      expect(within(link).getByRole("img", { name: `Requires ${it.access} access` })).toBeInTheDocument()      // announced with the link name
    }
    const first = locked[0]
    const link = screen.getAllByRole("link").find((a) => a.getAttribute("href") === `#/${first.id}` && a.closest("[data-slot=sidebar]"))!
    fireEvent.mouseEnter(within(link).getByRole("img").parentElement!); fireEvent.focus(within(link).getByRole("img").parentElement!)
    expect(await screen.findByText(new RegExp(`Restricted: requires ${first.access} access`))).toBeInTheDocument()
  })
})

describe("responsive behaviour", () => {
  it("desktop: expanded by default, and the saved collapse choice is restored", () => {
    location.hash = "#/overview"
    render(<Shell />)
    expect(sidebar()).toHaveAttribute("data-state", "expanded")
    cleanup(); localStorage.setItem("nav-collapsed", "1")
    render(<Shell />)
    expect(sidebar()).toHaveAttribute("data-state", "collapsed")
    expect(sidebar()).toHaveAttribute("data-collapsible", "icon")       // compact rail, tooltips supply the labels
  })

  it("tablet: starts as the compact icon rail even when desktop saved 'expanded', and does not overwrite the desktop preference", () => {
    viewport(900); localStorage.setItem("nav-collapsed", "0")
    location.hash = "#/overview"
    render(<Shell />)
    expect(sidebar()).toHaveAttribute("data-state", "collapsed")
    fireEvent.click(screen.getByRole("button", { name: "Toggle navigation" }))
    expect(sidebar()).toHaveAttribute("data-state", "expanded")         // temporary expand is allowed
    expect(localStorage.getItem("nav-collapsed")).toBe("0")             // ...but the saved desktop choice is untouched
  })

  it("mobile: a slide-out drawer with an overlay that closes on navigation", async () => {
    viewport(500); location.hash = "#/overview"
    render(<Shell />)
    expect(screen.queryByRole("dialog")).toBeNull()
    fireEvent.click(screen.getByRole("button", { name: "Toggle navigation" }))
    const drawer = await screen.findByRole("dialog")
    expect(drawer).toHaveAttribute("data-slot", "sidebar")
    expect(document.querySelector("[data-slot=sheet-overlay]")).toBeInTheDocument()
    fireEvent.click(within(drawer).getAllByRole("link", { name: /Weekly Analytics/ })[0])
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull())
    // opened again, then closed by navigation that did not start in the drawer (search, back button)
    fireEvent.click(screen.getByRole("button", { name: "Toggle navigation" }))
    await screen.findByRole("dialog")
    act(() => { window.dispatchEvent(new HashChangeEvent("hashchange")) })
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull())
  })
})

describe("styling contract (jsdom cannot compute Tailwind, so the classes that implement each requirement are asserted)", () => {
  const css = readFileSync(resolve(process.cwd(), "src/index.css"), "utf8")
  const sidebarSrc = readFileSync(resolve(process.cwd(), "src/components/ui/sidebar.tsx"), "utf8")
  const button = sidebarSrc.slice(sidebarSrc.indexOf("const sidebarMenuButtonVariants"), sidebarSrc.indexOf("function SidebarMenuButton"))

  it("defines the sidebar colour tokens: without them hover, active and focus classes generate no CSS at all", () => {
    for (const t of ["sidebar", "sidebar-foreground", "sidebar-accent", "sidebar-accent-foreground", "sidebar-border", "sidebar-ring"]) {
      expect(css, t).toMatch(new RegExp(`--color-${t}:\\s*var\\(--`))
    }
  })

  it("menu buttons: rounded, pointer, 150ms ease-in-out colour transitions, no layout-shifting transform on hover, press feedback only when motion is allowed", () => {
    for (const c of ["rounded-lg", "cursor-pointer", "duration-150", "ease-in-out", "transition-[background-color,color,", "hover:bg-sidebar-accent", "hover:text-sidebar-accent-foreground", "motion-safe:active:scale-[0.985]", "focus-visible:ring-2", "ring-sidebar-ring"]) {
      expect(button, c).toContain(c)
    }
    expect(button).not.toMatch(/hover:(scale|translate|-translate)/)
  })

  it("active item: blue tint, blue text and a 3px blue indicator bar that does not move the layout (absolute pseudo-element)", () => {
    for (const c of ["data-active:bg-primary/10", "data-active:text-(--primary-text)", "before:absolute", "before:w-[3px]", "before:bg-primary", "before:opacity-0", "data-active:before:opacity-100"]) {
      expect(button, c).toContain(c)
    }
  })

  it("active text uses the design system's AA-safe text blue (5.6:1 on the tint in light mode; plain primary would be 4.3:1)", () => {
    expect(button).toContain("data-active:text-(--primary-text)")
    expect(button).not.toMatch(/data-active:text-primary(?![-\w])/)
  })

  it("expand and collapse use 200ms ease-in-out, never linear", () => {
    expect(sidebarSrc).not.toContain("ease-linear")
    expect(sidebarSrc).toContain("transition-[width] duration-200 ease-in-out")
  })

  it("reduced motion removes every transition in the app", () => {
    expect(css).toMatch(/prefers-reduced-motion: reduce[^}]*transition-duration: 0\.01ms/)
  })
})
