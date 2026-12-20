import { MoonIcon, RefreshCwIcon, SearchIcon, SlidersHorizontalIcon, SunIcon } from "lucide-react"
import { Suspense, useCallback, useEffect, useState, type ReactNode } from "react"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Breadcrumb, BreadcrumbItem, BreadcrumbList, BreadcrumbPage, BreadcrumbSeparator } from "@/components/ui/breadcrumb"
import { Button } from "@/components/ui/button"
import { PeriodPicker } from "@/components/period-picker"
import { LoadingBlock } from "@/components/states"
import { ShellContext } from "@/components/standalone-period"
import { Separator } from "@/components/ui/separator"
import { Sheet, SheetContent, SheetHeader, SheetTitle, SheetDescription } from "@/components/ui/sheet"
import {
  Sidebar, SidebarContent, SidebarFooter, SidebarGroup, SidebarGroupContent, SidebarGroupLabel, SidebarHeader, SidebarInset, SidebarMenu,
  SidebarMenuButton, SidebarMenuItem, SidebarProvider, SidebarRail, SidebarTrigger, useSidebar,
} from "@/components/ui/sidebar"
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip"
import { clearApiCache, useApi } from "@/lib/api"
import { ago } from "@/lib/format"
import { periodQuery, useFilters } from "@/lib/filters"
import type { Range1, Status } from "@/lib/types"
import { CommandSearch } from "./command-search"
import { ErrorBoundary } from "./error-boundary"
import { MIcon } from "./material-icon"
import { findRoute, GROUP_LABEL, NAV, type NavItem } from "./nav"
import { PageFor } from "./pages"
import { ProviderStatus } from "./provider-status"
import { go, useRoute } from "./router"
import { useTheme } from "./theme"

const PERIOD_ROUTES = new Set(["overview", "weekly", "monthly", "yearly", "population", "channels", "uk-tv", "streaming", "netflix", "broadcasters", "workspace", "schedule"])
const TABLET = "(min-width: 768px) and (max-width: 1023px)"
const isTablet = () => typeof window !== "undefined" && window.matchMedia?.(TABLET).matches === true
const hasKey = () => { try { return !!sessionStorage.getItem("api-key") } catch { return false } }

const LOCK_TEXT = (it: NavItem) => `Restricted: requires ${it.access} access (an API key with the ${it.access} role).`

function AppSidebar({ routeId }: { routeId: string }) {
  const { isMobile, setOpenMobile } = useSidebar()
  useEffect(() => {          // navigation from anywhere else (search, links, back button) also closes the slide-out
    const close = () => setOpenMobile(false)
    window.addEventListener("hashchange", close)
    return () => window.removeEventListener("hashchange", close)
  }, [setOpenMobile])
  const link = (it: NavItem) => (
    <SidebarMenuItem key={it.id}>
      <SidebarMenuButton isActive={routeId === it.id} tooltip={it.access ? { children: <span>{it.label}<br /><span className="opacity-80">{LOCK_TEXT(it)}</span></span> } : it.label}
        render={<a href={`#/${it.id}`} aria-current={routeId === it.id ? "page" : undefined} onClick={() => isMobile && setOpenMobile(false)} />}>
        <MIcon name={it.icon} className="text-[20px]" /><span>{it.label}</span>
        {it.access && (
          <Tooltip>
            <TooltipTrigger render={<span className="ml-auto inline-flex group-data-[collapsible=icon]:hidden" />}><MIcon name="lock" className="text-muted-foreground text-[14px]" label={`Requires ${it.access} access`} /></TooltipTrigger>
            <TooltipContent side="right">{LOCK_TEXT(it)}</TooltipContent>
          </Tooltip>
        )}
      </SidebarMenuButton>
    </SidebarMenuItem>
  )
  return (
    <Sidebar collapsible="icon">
      <SidebarHeader>
        <a href="#/overview" className="hover:bg-sidebar-accent flex cursor-pointer items-center gap-2 rounded-lg p-1.5 transition-colors duration-150 ease-in-out outline-none focus-visible:ring-2 focus-visible:ring-ring" aria-label="Media Streaming Data Platform, overview">
          <span className="bg-primary text-primary-foreground flex size-8 shrink-0 items-center justify-center rounded-lg"><MIcon name="monitoring" className="text-[20px]" /></span>
          <span className="grid min-w-0 text-left leading-tight group-data-[collapsible=icon]:hidden"><b className="truncate text-sm">Media Streaming</b><small className="text-muted-foreground truncate text-xs">Data Platform</small></span>
        </a>
      </SidebarHeader>
      <SidebarContent>
        {NAV.map((g) => (
          <SidebarGroup key={g.id}><SidebarGroupLabel>{g.label}</SidebarGroupLabel><SidebarGroupContent><SidebarMenu>{g.items.map(link)}</SidebarMenu></SidebarGroupContent></SidebarGroup>
        ))}
      </SidebarContent>
      <SidebarFooter>
        <SidebarMenu>
          <SidebarMenuItem><SidebarMenuButton tooltip="API documentation (Swagger UI)" render={<a href="/docs" target="_blank" rel="noopener noreferrer" aria-label="API documentation, opens in a new tab" />}><MIcon name="api" className="text-[20px]" /><span>API docs</span></SidebarMenuButton></SidebarMenuItem>
        </SidebarMenu>
      </SidebarFooter>
      <SidebarRail />
    </Sidebar>
  )
}

function ThemeToggle() {
  const { resolved, set } = useTheme()
  const next = resolved === "dark" ? "light" : "dark"
  return (
    <Tooltip><TooltipTrigger render={<Button variant="outline" size="icon-sm" className="max-md:size-10" onClick={() => set(next)} aria-label={`Switch to ${next} theme`} />}>{resolved === "dark" ? <SunIcon aria-hidden="true" /> : <MoonIcon aria-hidden="true" />}</TooltipTrigger><TooltipContent>Switch to {next} theme</TooltipContent></Tooltip>
  )
}

function RefreshButton() {
  const [spin, setSpin] = useState(false)
  const refresh = useCallback(() => { clearApiCache(); window.dispatchEvent(new Event("msdp-refresh")); setSpin(true); setTimeout(() => setSpin(false), 900) }, [])
  return <Tooltip><TooltipTrigger render={<Button variant="outline" size="icon-sm" className="max-md:size-10" onClick={refresh} aria-label="Refresh data now" />}><RefreshCwIcon className={spin ? "animate-spin motion-reduce:animate-none" : ""} aria-hidden="true" /></TooltipTrigger><TooltipContent>Refresh data</TooltipContent></Tooltip>
}

function PeriodControl() {
  const [f, setF] = useFilters()
  const rng = useApi<Range1>(`/analytics/range${periodQuery(f)}`)
  const [sheet, setSheet] = useState(false)
  const label = rng.data ? `${rng.data.range.start_date} to ${rng.data.range.end_date}` : "Period"
  return (
    <>
      <div className="hidden xl:block"><PeriodPicker filters={f} onChange={setF} range={rng.data?.range} /></div>
      <Button variant="outline" size="sm" className="xl:hidden max-md:h-10 max-md:px-3" onClick={() => setSheet(true)} aria-label={`Reporting period ${label}. Open filters`}><SlidersHorizontalIcon aria-hidden="true" /><span className="hidden lg:inline">{label}</span></Button>
      <Sheet open={sheet} onOpenChange={setSheet}>
        <SheetContent side="bottom" className="max-h-[85dvh] overflow-y-auto p-4">
          <SheetHeader className="p-0 pb-3"><SheetTitle>Reporting period</SheetTitle><SheetDescription>Applies to every analytics page. Times are Europe/London.</SheetDescription></SheetHeader>
          <PeriodPicker filters={f} onChange={(p) => { setF(p); if (p.preset && p.preset !== "custom") setSheet(false) }} range={rng.data?.range} />
        </SheetContent>
      </Sheet>
    </>
  )
}

function Header({ routeId, onSearch }: { routeId: string; onSearch: () => void }) {
  const r = findRoute(routeId)
  return (
    <header className="bg-background/95 supports-[backdrop-filter]:bg-background/80 sticky top-0 z-20 flex h-14 shrink-0 items-center gap-2 border-b px-3 backdrop-blur md:px-4">
      <SidebarTrigger aria-label="Toggle navigation" className="max-md:size-10" />
      <Separator orientation="vertical" className="hidden h-5 sm:block" />
      <Breadcrumb className="min-w-0 flex-1">
        <BreadcrumbList className="flex-nowrap">
          <BreadcrumbItem className="hidden sm:inline-flex">{GROUP_LABEL(r?.group ?? "analytics")}</BreadcrumbItem>
          <BreadcrumbSeparator className="hidden sm:block" />
          <BreadcrumbItem className="min-w-0"><BreadcrumbPage className="truncate font-medium">{r?.label ?? "Not found"}</BreadcrumbPage></BreadcrumbItem>
        </BreadcrumbList>
      </Breadcrumb>
      <Button variant="outline" size="sm" className="text-muted-foreground w-9 justify-center px-0 max-md:h-10 max-md:w-10 lg:w-56 lg:justify-start lg:px-3" onClick={onSearch} aria-label="Search pages, programmes and people">
        <SearchIcon aria-hidden="true" /><span className="hidden lg:inline">Search…</span><kbd className="bg-muted ml-auto hidden rounded border px-1.5 text-[10px] lg:inline" aria-hidden="true">/</kbd>
      </Button>
      {PERIOD_ROUTES.has(routeId) && <PeriodControl />}
      <ProviderStatus />
      <RefreshButton />
      <ThemeToggle />
    </header>
  )
}

function BottomNav({ routeId }: { routeId: string }) {
  const { toggleSidebar } = useSidebar()
  const items = NAV.flatMap((g) => g.items).filter((i) => i.bottom)
  return (
    <nav aria-label="Primary" className="bg-background fixed inset-x-0 bottom-0 z-30 grid grid-cols-6 border-t pb-[env(safe-area-inset-bottom)] md:hidden">
      {items.map((i) => (
        <a key={i.id} href={`#/${i.id}`} aria-current={routeId === i.id ? "page" : undefined} className={`flex min-h-14 flex-col items-center justify-center gap-0.5 px-0.5 text-[10px] leading-tight ${routeId === i.id ? "text-primary font-semibold" : "text-muted-foreground"}`}>
          <MIcon name={i.icon} className="text-[22px]" /><span className="max-w-full truncate">{i.label.replace("Television ", "").replace("Programme ", "").replace(" Analytics", "")}</span>
        </a>
      ))}
      <button type="button" onClick={toggleSidebar} className="text-muted-foreground flex min-h-14 flex-col items-center justify-center gap-0.5 text-[10px]" aria-label="More navigation"><MIcon name="menu" className="text-[22px]" />More</button>
    </nav>
  )
}

function StaleNotice() {
  const { data } = useApi<Status>("/status")
  if (!data?.sync.stale) return null
  return (
    <Alert className="mb-4" role="status"><MIcon name="schedule" className="text-[18px]" />
      <AlertTitle>Data may be out of date</AlertTitle>
      <AlertDescription>The last successful TVmaze sync was {ago(data.sync.age_seconds)}. Figures below are the last stored copy.</AlertDescription>
    </Alert>
  )
}

export function Shell(): ReactNode {
  const route = useRoute()
  const [searchOpen, setSearchOpen] = useState(false)
  const [open, setOpen] = useState(() => { if (isTablet()) return false; try { const v = localStorage.getItem("nav-collapsed"); return v == null ? innerWidth >= 1024 : v !== "1" } catch { return innerWidth >= 1024 } })
  useEffect(() => { if (!isTablet()) { try { localStorage.setItem("nav-collapsed", open ? "0" : "1") } catch { /* ignore */ } } }, [open])
  useEffect(() => {          // entering the tablet range (768-1023 px) returns to the compact icon rail; desktop keeps its saved choice
    const mq = window.matchMedia(TABLET)
    const on = () => { if (mq.matches) setOpen(false) }
    mq.addEventListener("change", on)
    return () => mq.removeEventListener("change", on)
  }, [])
  useEffect(() => { document.getElementById("main")?.focus({ preventScroll: true }); const r = findRoute(route.id); document.title = `${r?.label ?? "Media Streaming"} · Media Streaming Data Platform` }, [route.id])
  useEffect(() => {      // automatic refresh of whatever is on screen; pauses while the tab is hidden
    const t = setInterval(() => { if (!document.hidden && !["settings", "docs", "theme"].includes(route.id)) window.dispatchEvent(new Event("msdp-refresh")) }, 120_000)
    return () => clearInterval(t)
  }, [route.id])
  return (
    <ShellContext.Provider value={true}>
      <SidebarProvider open={open} onOpenChange={setOpen}>
        <a href="#main" className="bg-primary text-primary-foreground sr-only z-50 rounded-md px-3 py-2 focus:not-sr-only focus:fixed focus:top-2 focus:left-2" onClick={(e) => { e.preventDefault(); document.getElementById("main")?.focus() }}>Skip to content</a>
        <AppSidebar routeId={route.id} />
        <SidebarInset className="min-w-0">
          <Header routeId={route.id} onSearch={() => setSearchOpen(true)} />
          <main id="main" tabIndex={-1} className="mx-auto w-full max-w-[1760px] min-w-0 flex-1 p-4 pb-24 outline-none md:p-6 md:pb-8">
            <StaleNotice />
            <ErrorBoundary resetKey={route.id + route.args.join("/")}>
              <Suspense fallback={<LoadingBlock rows={4} />}><PageFor route={route} /></Suspense>
            </ErrorBoundary>
          </main>
          <footer className="text-muted-foreground border-t px-4 py-4 text-xs leading-relaxed md:px-6">
            Schedules, programme, episode and people data provided by <a className="underline" href="https://www.tvmaze.com/" target="_blank" rel="noopener noreferrer">TVmaze.com</a>, licensed <a className="underline" href="https://creativecommons.org/licenses/by-sa/4.0/" target="_blank" rel="noopener noreferrer">CC BY-SA 4.0</a>.
            Population data: Office for National Statistics (OGL v3.0). Times in Europe/London. Programme ratings are community scores, not audience viewing figures. Logos via Brandfetch; names and logos are trademarks of their owners.
            {hasKey() ? " Operator key active for this tab." : ""}
          </footer>
        </SidebarInset>
        <BottomNav routeId={route.id} />
        <CommandSearch open={searchOpen} onOpenChange={setSearchOpen} />
      </SidebarProvider>
    </ShellContext.Provider>
  )
}
export { go }
