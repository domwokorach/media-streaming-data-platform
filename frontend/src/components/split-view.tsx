import { useEffect, useState, type ReactNode } from "react"
import { ResizableHandle, ResizablePanel, ResizablePanelGroup } from "@/components/ui/resizable"
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet"
import { loadLayout, saveLayout } from "@/lib/filters"

export function useMediaQuery(query: string): boolean {
  const [m, setM] = useState(() => (typeof matchMedia === "function" ? matchMedia(query).matches : false))
  useEffect(() => {
    if (typeof matchMedia !== "function") return
    const mq = matchMedia(query)
    const on = () => setM(mq.matches)
    on()
    mq.addEventListener("change", on)
    return () => mq.removeEventListener("change", on)
  }, [query])
  return m
}

/**
 * Resizable two-pane workspace (ReUI c-resizable-4 / react-resizable-panels). The layout is saved per `id` in localStorage.
 * Below 1024px a split is unusable, so the primary pane stacks full width and the secondary one opens in an accessible drawer.
 */
export function SplitView({ id, primary, secondary, secondaryTitle, open, onClose, minHeight = 520, orientation = "horizontal" }: {
  id: string; primary: ReactNode; secondary: ReactNode; secondaryTitle: string; open: boolean; onClose: () => void; minHeight?: number
  orientation?: "horizontal" | "vertical"
}) {
  const wide = useMediaQuery("(min-width: 1024px)")
  if (!wide) {
    return (
      <div>
        {primary}
        <Sheet open={open} onOpenChange={(o) => { if (!o) onClose() }}>
          <SheetContent side="bottom" className="max-h-[85dvh] overflow-y-auto p-4">
            <SheetHeader className="p-0 pb-2"><SheetTitle>{secondaryTitle}</SheetTitle><SheetDescription className="sr-only">Details of the selected item</SheetDescription></SheetHeader>
            {secondary}
          </SheetContent>
        </Sheet>
      </div>
    )
  }
  const defaultLayout = loadLayout(id)
  return (
    <ResizablePanelGroup id={id} orientation={orientation} className="rounded-xl border" style={{ minHeight }} defaultLayout={defaultLayout}
      onLayoutChanged={(layout) => saveLayout(id, layout)}>
      <ResizablePanel id="primary" defaultSize="65%" minSize="30%" className="min-w-0 min-h-0 overflow-hidden"><div className="h-full overflow-auto p-3">{primary}</div></ResizablePanel>
      <ResizableHandle withHandle aria-label={`Resize ${secondaryTitle} panel`} />
      <ResizablePanel id="secondary" defaultSize="35%" minSize="20%" collapsible className="min-w-0 min-h-0 overflow-hidden"><div className="h-full overflow-auto p-3" aria-label={secondaryTitle} role="region">{secondary}</div></ResizablePanel>
    </ResizablePanelGroup>
  )
}
