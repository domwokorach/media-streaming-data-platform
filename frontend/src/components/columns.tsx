import type { ReactNode } from "react"
import { DataGridColumnHeader } from "@/components/reui/data-grid/data-grid-column-header"
import type { DataGridFeatures } from "@/components/reui/data-grid/data-grid"
import type { ColumnDef, RowData } from "@tanstack/react-table"
import type { GridPage, GridQuery } from "@/components/server-grid"

/** Column helper: sortable header (ReUI DataGridColumnHeader) + optional custom cell. `sortable:false` hides the sort control. */
export function col<T extends RowData & object>(id: string, title: string, cell?: (row: T) => ReactNode, opts: { size?: number; sortable?: boolean; hide?: boolean; right?: boolean } = {}): ColumnDef<DataGridFeatures, T> {
  return {
    id, accessorFn: (r: T) => (r as Record<string, unknown>)[id] as never,
    header: ({ column }) => <DataGridColumnHeader column={column as never} title={title} />,
    cell: ({ row }) => (cell ? cell(row.original) : <span className={opts.right ? "tabular-nums" : ""}>{String((row.original as Record<string, unknown>)[id] ?? "N/A")}</span>),
    size: opts.size ?? 140, enableSorting: opts.sortable !== false, enableHiding: opts.hide !== false,
    meta: opts.right ? { headerClassName: "text-right", cellClassName: "text-right tabular-nums" } : undefined,
  } as ColumnDef<DataGridFeatures, T>
}

/** In-memory paging for datasets the API returns whole (small lists): search, sort and slice follow the same GridQuery contract. */
export function localPage<T extends RowData & object>(rows: T[], q: GridQuery, searchKeys: (keyof T)[], sorters: Record<string, (r: T) => string | number | null>): GridPage<T> {
  let out = rows
  if (q.search) { const s = q.search.toLowerCase(); out = out.filter((r) => searchKeys.some((k) => String(r[k] ?? "").toLowerCase().includes(s))) }
  for (const [k, v] of Object.entries(q.filters)) if (v) out = out.filter((r) => String((r as Record<string, unknown>)[k] ?? "") === v)
  const fn = q.sort ? sorters[q.sort] : null
  if (fn) out = [...out].sort((a, b) => { const x = fn(a), y = fn(b); if (x == null) return 1; if (y == null) return -1; return (x > y ? 1 : x < y ? -1 : 0) * (q.desc ? -1 : 1) })
  return { rows: out.slice(q.offset, q.offset + q.limit), total: out.length }
}
