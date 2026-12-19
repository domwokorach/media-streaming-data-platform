import type { ReactNode } from "react"
import type { ApiState } from "@/lib/api"
import { ErrorBlock, LoadingBlock } from "@/components/states"

/** Renders loading, error (with retry) or data for one independent request, so one failing endpoint never blanks a page. */
export function Load<T>({ state, children, rows = 2, height = 96 }: { state: ApiState<T>; children: (data: T) => ReactNode; rows?: number; height?: number }) {
  if (state.error && !state.data) return <ErrorBlock error={state.error} retry={state.reload} />
  if (!state.data) return <LoadingBlock rows={rows} height={height} />
  return <>{children(state.data)}</>
}
