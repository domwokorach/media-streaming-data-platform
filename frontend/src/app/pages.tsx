import { lazy, type ComponentType } from "react"
import { Note } from "@/components/states"
import { LegacyFrame } from "./legacy-frame"
import type { Route } from "./router"

type Loader = () => Promise<{ default: ComponentType }>
const ops = () => import("../pages/ops")
const channels = () => import("../pages/channels")
export const PAGE_LOADERS: Record<string, Loader> = {
  overview: () => import("../pages/overview"),
  weekly: () => import("../pages/analytics-series").then((m) => ({ default: m.Weekly })),
  monthly: () => import("../pages/analytics-series").then((m) => ({ default: m.Monthly })),
  yearly: () => import("../pages/analytics-series").then((m) => ({ default: m.Yearly })),
  "barb-audience": () => import("../pages/audience"),
  population: () => import("../pages/population"),
  channels: () => channels().then((m) => ({ default: m.Channels })),
  "uk-tv": () => import("../pages/uk-tv"),
  streaming: () => channels().then((m) => ({ default: m.Streaming })),
  youtube: () => import("../pages/youtube"),
  netflix: () => import("../pages/netflix"),
  "reported-audience": () => import("../pages/reported"),
  ofcom: () => import("../pages/ofcom"),
  catalogue: () => import("../pages/catalogue"),
  schedule: () => import("../pages/schedule"),
  news: () => import("../pages/news"),
  "data-catalogue": () => import("../pages/data-catalogue"),
  pipelines: () => ops().then((m) => ({ default: m.Ingestion })),
  ingestion: () => ops().then((m) => ({ default: m.Ingestion })),
  monitoring: () => ops().then((m) => ({ default: m.ApiMonitoring })),
  quality: () => ops().then((m) => ({ default: m.DataQuality })),
  health: () => import("../pages/health"),
  docs: () => import("../pages/docs"),
  theme: () => import("../pages/theme"),
  broadcasters: () => import("../pages/broadcasters"),
  workspace: () => import("../pages/workspace"),
}
/** Pages not yet migrated to React keep working inside the shell (original view, chrome hidden). Restricted ones keep their own access checks. */
export const LEGACY_ROUTES = new Set(["data-products", "infrastructure", "deployments", "settings", "audience", "streaming-schedule", "people", "search", "programme", "episode", "person", "api-explorer", "data-sources"])
const LAZY: Record<string, ComponentType> = Object.fromEntries(Object.entries(PAGE_LOADERS).map(([id, load]) => [id, lazy(load)]))

export function PageFor({ route }: { route: Route }) {
  const Page = LAZY[route.id]
  if (Page) return <Page />
  if (LEGACY_ROUTES.has(route.id)) return <LegacyFrame route={[route.id, ...route.args.map(encodeURIComponent)].join("/")} title={route.id} />
  return <Note tone="warn">This page does not exist. Use the navigation or search to find what you need.</Note>
}
