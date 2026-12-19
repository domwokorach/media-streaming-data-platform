export const TZ = "Europe/London"
export const fmt = (n: number | null | undefined, digits = 0): string =>
  n == null || Number.isNaN(n) ? "N/A" : Number(n).toLocaleString("en-GB", { maximumFractionDigits: digits })
export const compact = (n: number | null | undefined): string =>
  n == null ? "N/A" : Intl.NumberFormat("en-GB", { notation: "compact", maximumFractionDigits: 1 }).format(n)
export const pct = (n: number | null | undefined): string => (n == null ? "N/A" : `${n > 0 ? "+" : ""}${n}%`)
export function londonDateTime(iso: string | null | undefined): string {
  if (!iso) return "N/A"
  return new Date(iso).toLocaleString("en-GB", { timeZone: TZ, day: "2-digit", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" })
}
export function ago(sec: number | null | undefined): string {
  if (sec == null) return "never"
  if (sec < 90) return `${sec}s ago`
  if (sec < 5400) return `${Math.round(sec / 60)} min ago`
  return `${Math.round(sec / 3600)} h ago`
}
/** A date as YYYY-MM-DD in Europe/London (the display timezone), never the browser's local zone. */
export function londonYmd(d: Date): string {
  return new Intl.DateTimeFormat("en-CA", { timeZone: TZ, year: "numeric", month: "2-digit", day: "2-digit" }).format(d)
}
const formulaStart = /^[=+\-@\t\r]/
export function csvCell(v: unknown): string {
  let t = v == null ? "" : typeof v === "object" ? JSON.stringify(v) : String(v)
  if (formulaStart.test(t)) t = "'" + t          // neutralise spreadsheet formula injection
  return /[",\n]/.test(t) ? `"${t.replace(/"/g, '""')}"` : t
}
export function toCsv(rows: Record<string, unknown>[], columns: string[]): string {
  return [columns.join(","), ...rows.map((r) => columns.map((c) => csvCell(r[c])).join(","))].join("\n") + "\n"
}
export function download(name: string, text: string, type: string): void {
  const url = URL.createObjectURL(new Blob([text], { type }))
  const a = document.createElement("a")
  a.href = url
  a.download = name
  document.body.append(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 2000)
}
