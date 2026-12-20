import type { CSSProperties, ReactNode } from "react"
import { Area, AreaChart, Bar, BarChart, CartesianGrid, Cell, Line, LineChart, Pie, PieChart, PolarAngleAxis, RadialBar, RadialBarChart, XAxis, YAxis } from "recharts"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import {
  ChartContainer, ChartLegend, ChartLegendContent, ChartTooltip, ChartTooltipContent, type ChartConfig,
} from "@/components/ui/chart"
import { EmptyBlock } from "@/components/states"
import { compact } from "@/lib/format"

const PALETTE = ["var(--chart-1)", "var(--chart-2)", "var(--chart-3)", "var(--chart-4)", "var(--chart-5)", "var(--chart-6)"]

export interface ScoreDatum { key: string; label: string; value: number | null; detail?: string }

/**
 * Radial score chart (ReUI c-chart-25 pattern: RadialBarChart on a fixed 0-100 domain). Only meaningful for percentages
 * (availability, success rate, coverage, completeness); items without a value are listed as N/A, never drawn as 0.
 */
export function RadialScores({ title, description, data, footer, unit = "%" }: {
  title: string; description?: string; data: ScoreDatum[]; footer?: ReactNode; unit?: string
}) {
  const known = data.filter((d): d is ScoreDatum & { value: number } => d.value != null)
  const config: ChartConfig = { value: { label: "Score" } }
  known.forEach((d, i) => { config[d.key] = { label: d.label, color: PALETTE[i % PALETTE.length] } })
  const rows = known.map((d) => ({ name: d.key, value: Math.max(0, Math.min(100, d.value)), fill: `var(--color-${d.key})` }))
  return (
    <Card className="min-w-0">
      <CardHeader><CardTitle>{title}</CardTitle>{description && <CardDescription>{description}</CardDescription>}</CardHeader>
      <CardContent>
        {rows.length ? (
          <ChartContainer config={config} className="mx-auto aspect-square max-h-[260px] w-full" role="img" aria-label={`${title}: ${known.map((d) => `${d.label} ${d.value}${unit}`).join(", ")}`}>
            <RadialBarChart data={rows} innerRadius={30} outerRadius={110} barSize={16}>
              <ChartTooltip content={<ChartTooltipContent nameKey="name" hideLabel formatter={(value, name) => (
                <div className="flex w-full items-center justify-between gap-3">
                  <span className="flex items-center gap-1.5">
                    <span className="size-2.5 shrink-0 rounded-xs bg-(--c)" style={{ "--c": `var(--color-${String(name)})` } as CSSProperties} />
                    <span className="text-muted-foreground">{config[String(name)]?.label ?? name}</span>
                  </span>
                  <span className="font-semibold tabular-nums">{Number(value)}{unit}</span>
                </div>
              )} />} />
              <PolarAngleAxis type="number" domain={[0, 100]} angleAxisId={0} tick={false} />
              <RadialBar dataKey="value" background cornerRadius={8} />
              <ChartLegend content={<ChartLegendContent nameKey="name" />} />
            </RadialBarChart>
          </ChartContainer>
        ) : <EmptyBlock title="No measurements yet" hint="Nothing is plotted until a value exists." />}
        <ul className="text-muted-foreground mt-2 grid gap-1 text-xs">
          {data.map((d) => <li key={d.key} className="flex flex-wrap justify-between gap-2"><span>{d.label}</span><span className="text-foreground font-medium tabular-nums">{d.value == null ? "N/A" : `${d.value}${unit}`}{d.detail ? ` · ${d.detail}` : ""}</span></li>)}
        </ul>
        {footer}
      </CardContent>
    </Card>
  )
}

export interface BarSeries { key: string; label: string }

/**
 * Grouped bar chart (ReUI c-chart-5 pattern: BarChart with rounded bars, styled tooltip and a legend). Used for trends and
 * comparisons. `unit` and `period` are always shown so values are never read on the wrong scale; incompatible measurements
 * must be given separate charts by the caller.
 */
export function BarTrend({ title, description, data, xKey, series, unit = "", period, source, empty, layout = "vertical", height = 240, valueFormat, stacked = false, compactAxis = false }: {
  title: string; description?: string; data: Record<string, string | number | null>[]; xKey: string; series: BarSeries[]; unit?: string
  period?: string; source?: ReactNode; empty?: string; stacked?: boolean; /** abbreviate the value axis (1.2m) so large figures fit; the tooltip keeps the full value */ compactAxis?: boolean; /** "horizontal" draws bars lengthwise (long labels); default draws columns */ layout?: "vertical" | "horizontal"; height?: number; valueFormat?: (v: number) => string
}) {
  const config: ChartConfig = {}
  series.forEach((s, i) => { config[s.key] = { label: s.label, color: PALETTE[i % PALETTE.length] } })
  const fmtVal = valueFormat ?? ((v: number) => v.toLocaleString("en-GB", { maximumFractionDigits: 1 }))
  const horizontal = layout === "horizontal"
  return (
    <Card className="min-w-0">
      <CardHeader>
        <CardTitle>{title}</CardTitle>
        <CardDescription>{[description, unit && `Unit: ${unit.trim()}`, period].filter(Boolean).join(" · ")}</CardDescription>
      </CardHeader>
      <CardContent>
        {data.length ? (
          <ChartContainer config={config} className="w-full" style={{ height, aspectRatio: "auto" }} role="img" aria-label={`${title}. ${period ?? ""}`}>
            <BarChart accessibilityLayer data={data} layout={horizontal ? "vertical" : "horizontal"} margin={{ top: 8, right: 8, bottom: 4, left: horizontal ? 8 : 0 }}>
              <CartesianGrid vertical={horizontal} horizontal={!horizontal} />
              {horizontal ? <YAxis dataKey={xKey} type="category" tickLine={false} axisLine={false} width={96} /> : <XAxis dataKey={xKey} tickLine={false} axisLine={false} tickMargin={8} interval="preserveStartEnd" />}
              {horizontal ? <XAxis type="number" tickLine={false} axisLine={false} tickFormatter={compactAxis ? compact : undefined} /> : <YAxis tickLine={false} axisLine={false} width={compactAxis ? 56 : 44} tickFormatter={compactAxis ? compact : undefined} />}
              <ChartTooltip cursor={false} content={<ChartTooltipContent indicator="dot" formatter={(value, name) => (
                <div className="flex w-full items-center justify-between gap-3">
                  <span className="flex items-center gap-1.5">
                    <span className="size-2.5 shrink-0 rounded-xs bg-(--c)" style={{ "--c": `var(--color-${String(name)})` } as CSSProperties} />
                    <span className="text-muted-foreground">{config[String(name)]?.label ?? name}</span>
                  </span>
                  <span className="font-semibold tabular-nums">{fmtVal(Number(value))}{unit}</span>
                </div>
              )} />} />
              {series.map((s) => <Bar key={s.key} dataKey={s.key} stackId={stacked ? "s" : undefined} fill={`var(--color-${s.key})`} radius={stacked ? 0 : 4} />)}
              {series.length > 1 && <ChartLegend content={<ChartLegendContent />} />}
            </BarChart>
          </ChartContainer>
        ) : <EmptyBlock title={empty ?? "No data for this selection"} hint="The chart stays empty rather than showing estimated values." />}
        {source && <p className="text-muted-foreground mt-2 text-xs break-words">Source: {source}</p>}
      </CardContent>
    </Card>
  )
}

const tooltipRow = (config: ChartConfig, unit: string, fmtVal: (v: number) => string) => (value: unknown, name: unknown) => (
  <div className="flex w-full items-center justify-between gap-3">
    <span className="flex items-center gap-1.5"><span className="size-2.5 shrink-0 rounded-xs bg-(--c)" style={{ "--c": `var(--color-${String(name)})` } as CSSProperties} /><span className="text-muted-foreground">{config[String(name)]?.label ?? String(name)}</span></span>
    <span className="font-semibold tabular-nums">{fmtVal(Number(value))}{unit}</span>
  </div>
)
const num = (v: number) => v.toLocaleString("en-GB", { maximumFractionDigits: 1 })

/** Line or stacked-area trend over time. Gaps (null) stay gaps; the unit, period and source are always printed. */
export function TrendChart({ title, description, data, xKey, series, unit = "", period, source, empty, kind = "line", height = 260, valueFormat, compactAxis = false }: {
  title: string; description?: string; data: Record<string, string | number | null>[]; xKey: string; series: BarSeries[]; unit?: string; period?: string
  source?: ReactNode; empty?: string; kind?: "line" | "area"; height?: number; valueFormat?: (v: number) => string; compactAxis?: boolean
}) {
  const config: ChartConfig = {}
  series.forEach((s, i) => { config[s.key] = { label: s.label, color: PALETTE[i % PALETTE.length] } })
  const Chart = kind === "area" ? AreaChart : LineChart
  return (
    <Card className="min-w-0">
      <CardHeader><CardTitle>{title}</CardTitle><CardDescription>{[description, unit && `Unit: ${unit.trim()}`, period].filter(Boolean).join(" · ")}</CardDescription></CardHeader>
      <CardContent>
        {data.length ? (
          <ChartContainer config={config} className="w-full" style={{ height, aspectRatio: "auto" }} role="img" aria-label={`${title}. ${period ?? ""}`}>
            <Chart accessibilityLayer data={data} margin={{ top: 8, right: 8, bottom: 4, left: 0 }}>
              <CartesianGrid vertical={false} />
              <XAxis dataKey={xKey} tickLine={false} axisLine={false} tickMargin={8} minTickGap={24} />
              <YAxis tickLine={false} axisLine={false} width={compactAxis ? 56 : 44} tickFormatter={compactAxis ? compact : undefined} />
              <ChartTooltip content={<ChartTooltipContent indicator="line" formatter={tooltipRow(config, valueFormat ? "" : unit, valueFormat ?? num)} />} />
              {series.map((s) => kind === "area"
                ? <Area key={s.key} dataKey={s.key} type="monotone" stackId="a" stroke={`var(--color-${s.key})`} fill={`var(--color-${s.key})`} fillOpacity={0.35} connectNulls={false} />
                : <Line key={s.key} dataKey={s.key} type="monotone" stroke={`var(--color-${s.key})`} strokeWidth={2} dot={data.length < 20} connectNulls={false} strokeDasharray={s.key.startsWith("previous") ? "4 4" : undefined} />)}
              {series.length > 1 && <ChartLegend content={<ChartLegendContent />} />}
            </Chart>
          </ChartContainer>
        ) : <EmptyBlock title={empty ?? "No data for this selection"} hint="The chart stays empty rather than showing estimated values." />}
        {source && <p className="text-muted-foreground mt-2 text-xs break-words">Source: {source}</p>}
      </CardContent>
    </Card>
  )
}

/** Donut for parts of a whole that share one unit. */
export function DonutChart({ title, description, data, unit = "", period, source, empty }: {
  title: string; description?: string; data: { name: string; value: number }[]; unit?: string; period?: string; source?: ReactNode; empty?: string
}) {
  const rows = data.filter((d) => d.value > 0)
  const config: ChartConfig = {}
  rows.forEach((d, i) => { config[`s${i}`] = { label: d.name, color: PALETTE[i % PALETTE.length] } })
  const total = rows.reduce((n, d) => n + d.value, 0)
  return (
    <Card className="min-w-0">
      <CardHeader><CardTitle>{title}</CardTitle><CardDescription>{[description, unit && `Unit: ${unit.trim()}`, period].filter(Boolean).join(" · ")}</CardDescription></CardHeader>
      <CardContent>
        {rows.length ? (
          <>
            <ChartContainer config={config} className="mx-auto aspect-square max-h-[220px] w-full" role="img" aria-label={`${title}: ${rows.map((d) => `${d.name} ${d.value}${unit}`).join(", ")}`}>
              <PieChart>
                <ChartTooltip content={<ChartTooltipContent hideLabel nameKey="name" />} />
                <Pie data={rows.map((d, i) => ({ ...d, key: `s${i}` }))} dataKey="value" nameKey="name" innerRadius={55} outerRadius={90} paddingAngle={2} strokeWidth={0}>
                  {rows.map((_, i) => <Cell key={i} fill={PALETTE[i % PALETTE.length]} />)}
                </Pie>
              </PieChart>
            </ChartContainer>
            <ul className="mt-2 grid gap-1 text-xs">{rows.map((d, i) => <li key={d.name} className="flex items-center justify-between gap-2"><span className="flex min-w-0 items-center gap-1.5"><span className="size-2.5 shrink-0 rounded-xs" style={{ background: PALETTE[i % PALETTE.length] }} aria-hidden="true" /><span className="truncate">{d.name}</span></span><span className="tabular-nums">{num(d.value)}{unit} ({Math.round((100 * d.value) / total)}%)</span></li>)}</ul>
          </>
        ) : <EmptyBlock title={empty ?? "No data for this selection"} />}
        {source && <p className="text-muted-foreground mt-2 text-xs break-words">Source: {source}</p>}
      </CardContent>
    </Card>
  )
}
