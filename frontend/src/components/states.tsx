import type { ReactNode } from "react"
import { AlertTriangleIcon, InboxIcon, RefreshCwIcon } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Skeleton } from "@/components/ui/skeleton"

export function LoadingBlock({ rows = 3, height = 72 }: { rows?: number; height?: number }) {
  return (
    <div aria-busy="true" aria-label="Loading" className="grid grid-cols-[minmax(0,1fr)] gap-3">
      {Array.from({ length: rows }, (_, i) => <Skeleton key={i} style={{ height }} className="w-full" />)}
    </div>
  )
}

export function ErrorBlock({ error, retry }: { error: Error; retry?: () => void }) {
  return (
    <div role="alert" className="border-destructive/30 bg-destructive/5 flex flex-wrap items-start gap-3 rounded-lg border p-4">
      <AlertTriangleIcon className="text-destructive-foreground mt-0.5 size-5 shrink-0" aria-hidden="true" />
      <div className="min-w-0 flex-1">
        <p className="font-medium">Data is unavailable</p>
        <p className="text-muted-foreground text-sm break-words">{error.message}. Nothing is shown rather than guessing.</p>
      </div>
      {retry && <Button size="sm" variant="outline" onClick={retry}><RefreshCwIcon aria-hidden="true" />Retry</Button>}
    </div>
  )
}

export function EmptyBlock({ title, hint, icon }: { title: string; hint?: string; icon?: ReactNode }) {
  return (
    <div className="text-muted-foreground flex flex-col items-center gap-2 rounded-lg border border-dashed p-8 text-center">
      {icon ?? <InboxIcon className="size-8 opacity-60" aria-hidden="true" />}
      <p className="text-foreground font-medium">{title}</p>
      {hint && <p className="max-w-prose text-sm">{hint}</p>}
    </div>
  )
}

export function Note({ children, tone = "info" }: { children: ReactNode; tone?: "info" | "warn" | "bad" }) {
  const border = tone === "bad" ? "border-l-destructive" : tone === "warn" ? "border-l-warning" : "border-l-info"
  return <div role="note" className={`bg-muted ${border} rounded-md border border-l-4 px-3 py-2 text-sm`}>{children}</div>
}

export function PageHead({ title, description, actions }: { title: string; description?: string; actions?: ReactNode }) {
  return (
    <div className="mb-4 flex flex-wrap items-start justify-between gap-3">
      <div className="min-w-0">
        <h2 className="text-xl font-semibold">{title}</h2>
        {description && <p className="text-muted-foreground mt-1 max-w-3xl text-sm">{description}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  )
}

export function Source({ children }: { children: ReactNode }) {
  return <p className="text-muted-foreground mt-2 text-xs break-words">Source: {children}</p>
}
