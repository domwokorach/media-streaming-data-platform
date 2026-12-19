import { StrictMode, Suspense, lazy, type ComponentType } from "react"
import { createRoot, type Root } from "react-dom/client"
import { TooltipProvider } from "@/components/ui/tooltip"
import { LoadingBlock } from "@/components/states"
import "./index.css"

/** Routes served by React. Each is a separate lazy chunk, so the vanilla dashboard only downloads what the visited page needs. */
const ROUTES: Record<string, () => Promise<{ default: ComponentType }>> = {
  overview: () => import("./pages/overview"),
  schedule: () => import("./pages/schedule"),
  catalogue: () => import("./pages/catalogue"),
  channels: () => import("./pages/channels").then((m) => ({ default: m.Channels })),
  streaming: () => import("./pages/channels").then((m) => ({ default: m.Streaming })),
  broadcasters: () => import("./pages/broadcasters"),
  monitoring: () => import("./pages/ops").then((m) => ({ default: m.ApiMonitoring })),
  ingestion: () => import("./pages/ops").then((m) => ({ default: m.Ingestion })),
  quality: () => import("./pages/ops").then((m) => ({ default: m.DataQuality })),
  workspace: () => import("./pages/workspace"),
}
const lazyCache = new Map<string, ComponentType>()
const roots = new WeakMap<Element, Root>()

function pageFor(route: string): ComponentType {
  let c = lazyCache.get(route)
  if (!c) { c = lazy(ROUTES[route]); lazyCache.set(route, c) }
  return c
}

export interface MsdpReactApi { has(route: string): boolean; mount(el: Element, route: string): void; unmount(el: Element): void }

const api: MsdpReactApi = {
  has: (route) => route in ROUTES,
  mount(el, route) {
    api.unmount(el)
    const Page = pageFor(route)
    const host = document.createElement("div")
    host.className = "msdp-react"
    el.replaceChildren(host)
    const root = createRoot(host)
    roots.set(el, root)
    root.render(<StrictMode><TooltipProvider><Suspense fallback={<LoadingBlock rows={4} />}><Page /></Suspense></TooltipProvider></StrictMode>)
  },
  unmount(el) {
    const r = roots.get(el)
    if (r) { r.unmount(); roots.delete(el) }
  },
}
;(window as unknown as { MsdpReact: MsdpReactApi }).MsdpReact = api
window.dispatchEvent(new Event("msdp-react-ready"))
