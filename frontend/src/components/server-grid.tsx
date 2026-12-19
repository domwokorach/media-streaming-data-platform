import { useEffect, useMemo, useRef, useState, type ReactNode } from "react"
import { useTable, type ColumnDef, type PaginationState, type RowSelectionState, type SortingState, type ColumnVisibilityState, type RowData } from "@tanstack/react-table"
import { DataGrid, DataGridContainer, dataGridFeatures, type DataGridFeatures } from "@/components/reui/data-grid/data-grid"
import { DataGridColumnHeader } from "@/components/reui/data-grid/data-grid-column-header"
import { DataGridColumnVisibility } from "@/components/reui/data-grid/data-grid-column-visibility"
import { DataGridPagination } from "@/components/reui/data-grid/data-grid-pagination"
import { DataGridScrollArea } from "@/components/reui/data-grid/data-grid-scroll-area"
import { DataGridTable, DataGridTableRowSelect, DataGridTableRowSelectAll } from "@/components/reui/data-grid/data-grid-table"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { DownloadIcon, SearchIcon, Settings2Icon } from "lucide-react"
import { download, toCsv } from "@/lib/format"
import { ErrorBlock } from "@/components/states"

export interface GridQuery { offset: number; limit: number; sort: string | null; desc: boolean; search: string; filters: Record<string, string> }
export interface GridPage<T> { rows: T[]; total: number }
export interface GridFilter { key: string; label: string; options: string[] }

type Col<T extends RowData> = ColumnDef<DataGridFeatures, T>

/** Server-driven grid: pagination, search, filters and (where the API supports it) sorting run on the server. Sorting a column the
 *  server cannot sort is applied to the visible page only, and the header says so via `meta.pageSort`. */
export function ServerGrid<T extends RowData & object>({ id, columns, fetchPage, getRowId, filters = [], searchLabel = "Search", exportName, exportAllHref, onRowClick, defaultSort, pageSize = 10, selectable = true, refreshKey }: {
  id: string; columns: Col<T>[]; fetchPage: (q: GridQuery, signal: AbortSignal) => Promise<GridPage<T>>; getRowId: (r: T) => string
  filters?: GridFilter[]; searchLabel?: string; exportName: string; exportAllHref?: (format: "csv" | "json") => string; onRowClick?: (r: T) => void
  defaultSort?: { id: string; desc: boolean }; pageSize?: number; selectable?: boolean; refreshKey?: unknown
}) {
  const [pagination, setPagination] = useState<PaginationState>({ pageIndex: 0, pageSize })
  const [sorting, setSorting] = useState<SortingState>(defaultSort ? [defaultSort] : [])
  const [rowSelection, setRowSelection] = useState<RowSelectionState>({})
  const [columnVisibility, setColumnVisibility] = useState<ColumnVisibilityState>({})
  const [search, setSearch] = useState("")
  const [debounced, setDebounced] = useState("")
  const [fvals, setFvals] = useState<Record<string, string>>({})
  const [page, setPage] = useState<GridPage<T>>({ rows: [], total: 0 })
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<Error | null>(null)
  const [tick, setTick] = useState(0)
  const rowsRef = useRef<Map<string, T>>(new Map())

  useEffect(() => { const t = setTimeout(() => setDebounced(search.trim()), 300); return () => clearTimeout(t) }, [search])
  useEffect(() => { setPagination((p) => ({ ...p, pageIndex: 0 })) }, [debounced, fvals])
  const sort = sorting[0]

  useEffect(() => {
    const ctl = new AbortController()
    setLoading(true)
    fetchPage({ offset: pagination.pageIndex * pagination.pageSize, limit: pagination.pageSize, sort: sort?.id ?? null, desc: sort?.desc ?? false, search: debounced, filters: fvals }, ctl.signal)
      .then((p) => { p.rows.forEach((r) => rowsRef.current.set(getRowId(r), r)); setPage(p); setError(null); setLoading(false) },
        (e: Error) => { if (e.name !== "AbortError") { setError(e); setLoading(false) } })
    return () => ctl.abort()
    // fetchPage identity is intentionally excluded: callers define it inline; the query inputs below are the real dependencies.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pagination.pageIndex, pagination.pageSize, sort?.id, sort?.desc, debounced, fvals, tick, refreshKey])

  const allColumns = useMemo<Col<T>[]>(() => selectable ? [{
    id: "select", header: () => <DataGridTableRowSelectAll />, cell: ({ row }) => <DataGridTableRowSelect row={row} />,
    size: 40, enableSorting: false, enableHiding: false, enableResizing: false,
  } as Col<T>, ...columns] : columns, [columns, selectable])

  const table = useTable({
    features: dataGridFeatures, columns: allColumns, data: page.rows, getRowId, rowCount: page.total,
    manualPagination: true, manualSorting: true, manualFiltering: true, enableRowSelection: selectable,
    state: { pagination, sorting, rowSelection, columnVisibility }, onPaginationChange: setPagination, onSortingChange: setSorting,
    onRowSelectionChange: setRowSelection, onColumnVisibilityChange: setColumnVisibility,
  })

  const exportRows = (): Record<string, unknown>[] => {
    const picked = Object.keys(rowSelection).filter((k) => rowSelection[k]).map((k) => rowsRef.current.get(k)).filter((r): r is T => !!r)
    return (picked.length ? picked : page.rows) as Record<string, unknown>[]
  }
  const keys = (): string[] => { const r = exportRows()[0]; return r ? Object.keys(r).filter((k) => typeof (r as Record<string, unknown>)[k] !== "object" || (r as Record<string, unknown>)[k] == null || Array.isArray((r as Record<string, unknown>)[k])) : [] }
  const selected = Object.values(rowSelection).filter(Boolean).length

  return (
    <DataGrid table={table} recordCount={page.total} isLoading={loading} loadingMode="skeleton" emptyMessage="No rows match. Try clearing the search or filters."
      onRowClick={onRowClick} tableLayout={{ stripped: true, rowRounded: true, headerSticky: true, columnsVisibility: true, dense: true }}>
      <div className="grid grid-cols-[minmax(0,1fr)] min-w-0 gap-2.5" data-grid={id}>
      <div className="flex flex-wrap items-center gap-2">
        <div className="relative min-w-48 flex-1 sm:max-w-xs">
          <SearchIcon className="text-muted-foreground absolute top-1/2 left-2.5 size-4 -translate-y-1/2" aria-hidden="true" />
          <Input value={search} onChange={(e) => setSearch(e.target.value)} placeholder={searchLabel} aria-label={searchLabel} className="pl-8" maxLength={100} />
        </div>
        {filters.map((f) => (
          <Select key={f.key} value={fvals[f.key] ?? "__all"} onValueChange={(v) => setFvals((s) => ({ ...s, [f.key]: v === "__all" || v == null ? "" : String(v) }))}>
            <SelectTrigger size="sm" className="w-40" aria-label={f.label}><SelectValue>{fvals[f.key] || `All ${f.label.toLowerCase()}`}</SelectValue></SelectTrigger>
            <SelectContent><SelectItem value="__all">All {f.label.toLowerCase()}</SelectItem>{f.options.map((o) => <SelectItem key={o} value={o}>{o}</SelectItem>)}</SelectContent>
          </Select>
        ))}
        <div className="ml-auto flex flex-wrap items-center gap-2">
          {selected > 0 && <span className="text-muted-foreground text-xs" role="status">{selected} selected</span>}
          <DataGridColumnVisibility table={table} trigger={<Button variant="outline" size="sm"><Settings2Icon aria-hidden="true" />Columns</Button>} />
          <Button variant="outline" size="sm" onClick={() => download(`${exportName}.csv`, toCsv(exportRows(), keys()), "text/csv")} disabled={!page.rows.length}><DownloadIcon aria-hidden="true" />{selected ? "CSV (selected)" : "CSV (page)"}</Button>
          <Button variant="outline" size="sm" onClick={() => download(`${exportName}.json`, JSON.stringify(exportRows(), null, 2), "application/json")} disabled={!page.rows.length}>{selected ? "JSON (selected)" : "JSON (page)"}</Button>
          {exportAllHref && <Button variant="outline" size="sm" nativeButton={false} render={<a href={exportAllHref("csv")} download />}>All (CSV)</Button>}
        </div>
      </div>
        {error ? <ErrorBlock error={error} retry={() => setTick((t) => t + 1)} /> : (
          <div className="w-full space-y-2.5">
            <DataGridContainer><DataGridScrollArea><DataGridTable /></DataGridScrollArea></DataGridContainer>
            <DataGridPagination sizes={[10, 25, 50]} />
          </div>
        )}
      </div>
    </DataGrid>
  )
}

export function colHeader(title: string, opts: { pageSort?: boolean } = {}) {
  return ({ column }: { column: Parameters<typeof DataGridColumnHeader>[0]["column"] }) =>
    <DataGridColumnHeader column={column as never} title={opts.pageSort ? `${title} (page)` : title} />
}
export type { Col, ReactNode }
