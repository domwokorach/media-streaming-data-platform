/** Navigation model. Route ids are the existing hash routes (#/overview, #/weekly, ...), so every bookmark and link keeps working. */
export type Access = "operator" | "admin"
export interface NavItem { id: string; label: string; icon: string; access?: Access; bottom?: boolean }
export interface NavGroup { id: string; label: string; items: NavItem[] }

export const NAV: NavGroup[] = [
  { id: "analytics", label: "Analytics", items: [
    { id: "overview", label: "Overview", icon: "dashboard", bottom: true },
    { id: "weekly", label: "Weekly Analytics", icon: "view_week" },
    { id: "monthly", label: "Monthly Analytics", icon: "calendar_view_month" },
    { id: "yearly", label: "Yearly Analytics", icon: "insights" },
    { id: "barb-audience", label: "UK Audience (Barb)", icon: "monitoring" },
    { id: "population", label: "Population and Audience", icon: "public" },
    { id: "channels", label: "Television Channels", icon: "live_tv", bottom: true },
    { id: "uk-tv", label: "UK Television", icon: "tv" },
    { id: "streaming", label: "Streaming Platforms", icon: "play_circle" },
    { id: "youtube", label: "YouTube Live", icon: "smart_display" },
    { id: "netflix", label: "Netflix Top 10", icon: "leaderboard" },
    { id: "reported-audience", label: "Reported UK Viewing", icon: "assessment" },
    { id: "ofcom", label: "Ofcom Analytics", icon: "bar_chart" },
    { id: "catalogue", label: "Programme Catalogue", icon: "video_library" },
    { id: "schedule", label: "TV Schedule", icon: "calendar_month", bottom: true },
    { id: "news", label: "News", icon: "newspaper", bottom: true },
  ] },
  { id: "platform", label: "Platform Engineering", items: [
    { id: "data-catalogue", label: "Data Catalogue", icon: "database" },
    { id: "data-products", label: "Data Products", icon: "inventory_2" },
    { id: "pipelines", label: "Data Pipelines", icon: "account_tree" },
    { id: "monitoring", label: "API Monitoring", icon: "speed" },
    { id: "quality", label: "Data Quality", icon: "fact_check" },
    { id: "infrastructure", label: "Infrastructure", icon: "dns", access: "admin" },
    { id: "deployments", label: "Deployment History", icon: "history", access: "operator" },
    { id: "health", label: "System Health", icon: "health_and_safety" },
  ] },
  { id: "admin", label: "Administration", items: [
    { id: "settings", label: "Settings", icon: "settings" },
    { id: "docs", label: "Documentation", icon: "menu_book" },
    { id: "theme", label: "Theme Preferences", icon: "palette" },
  ] },
]

/** Routes that exist but are not in the sidebar (detail pages and TVmaze tools). They keep their original URLs. */
export const EXTRA: { id: string; label: string; icon: string; group: string }[] = [
  { id: "broadcasters", label: "Broadcasters", icon: "cell_tower", group: "analytics" },
  { id: "workspace", label: "Analytics Workspace", icon: "splitscreen", group: "analytics" },
  { id: "audience", label: "Audience Analytics", icon: "monitoring", group: "analytics" },
  { id: "streaming-schedule", label: "Streaming Schedule", icon: "live_tv", group: "analytics" },
  { id: "people", label: "People Directory", icon: "groups", group: "analytics" },
  { id: "search", label: "Search", icon: "search", group: "analytics" },
  { id: "programme", label: "Programme Details", icon: "movie", group: "analytics" },
  { id: "episode", label: "Episode Details", icon: "tv_gen", group: "analytics" },
  { id: "person", label: "Cast and Crew Profile", icon: "person", group: "analytics" },
  { id: "api-explorer", label: "API Explorer", icon: "api", group: "platform" },
  { id: "data-sources", label: "Data Sources", icon: "source", group: "platform" },
  { id: "ingestion", label: "Data Ingestion", icon: "cloud_sync", group: "platform" },
]

const flat = () => NAV.flatMap((g) => g.items.map((i) => ({ ...i, group: g.id })))
export const ALL = () => [...flat(), ...EXTRA.map((e) => ({ ...e, access: undefined as Access | undefined, bottom: false }))]
export const GROUP_LABEL = (id: string) => NAV.find((g) => g.id === id)?.label ?? ""
export function findRoute(id: string) { return ALL().find((r) => r.id === id) }
