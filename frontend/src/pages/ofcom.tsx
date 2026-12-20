import { useState, type ReactNode } from "react"
import { BarChart3Icon, DatabaseIcon, LandmarkIcon, RadioIcon, SmartphoneIcon, TvIcon } from "lucide-react"
import { BarTrend, TrendChart } from "@/components/charts"
import { PickSelect, YearRange, type Range } from "@/components/ofcom/controls"
import { SourceBar } from "@/components/ofcom/source-bar"
import { Load } from "@/components/load"
import { MetricTile } from "@/components/metric-tile"
import { Badge } from "@/components/reui/badge"
import { Note, PageHead } from "@/components/states"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { go, useRoute } from "@/app/router"
import { qs, useApi } from "@/lib/api"
import { fmt, londonDateTime } from "@/lib/format"
import {
  BARB_STATE, formatValue, plain, wide, type OfcomDataset, type OfcomEnvelope, type OfcomKpi, type OfcomOverview, type OfcomSummary, type PsbData,
  type RadioData, type S3BarbStatus, type S3Status, type TelecomsData, type TvData,
} from "@/lib/ofcom"

const TABS = [["overview", "Overview"], ["tv", "TV"], ["radio", "Radio"], ["psb", "Public service broadcasters"], ["telecoms", "Telecoms"], ["datasets", "Datasets and schema"], ["ingestion", "S3 ingestion"]] as const
type Tab = (typeof TABS)[number][0]
const ICONS = { tv: TvIcon, radio: RadioIcon, psb: LandmarkIcon, telecoms: SmartphoneIcon } as const
const SOURCE = "Ofcom"
const range = (r: Range) => ({ year_from: r.from, year_to: r.to })

function Kpis({ kpis, empty }: { kpis: OfcomKpi[]; empty?: string }) {
  if (!kpis.length) return <Note tone="warn">{empty ?? "No headline figures are available for this dataset."}</Note>
  return (
    <section aria-label="Headline figures" className="grid grid-cols-[repeat(auto-fill,minmax(min(100%,230px),1fr))] gap-3">
      {kpis.map((k) => {
        const Icon = ICONS[(k.sector as keyof typeof ICONS) ?? "tv"] ?? BarChart3Icon
        const change = k.change_pct == null ? "no prior-year figure" : `${k.change_pct > 0 ? "+" : ""}${k.change_pct}% on ${k.year - 1}`
        const basis = k.price_base ? ` · ${k.price_base} prices` : k.unit_inferred ? " · unit inferred" : ""
        return <MetricTile key={`${k.dataset_id}-${k.id}`} icon={Icon} label={k.label} value={formatValue(k.value, k.units)} sub={`${k.year} · ${change}${basis}`} title={`${plain(k.value)} ${k.units ?? ""}`} />
      })}
    </section>
  )
}

function Cards({ children }: { children: ReactNode }) {
  return <div className="grid gap-3 lg:grid-cols-2">{children}</div>
}

function Grid({ head, rows, caption }: { head: string[]; rows: ReactNode[][]; caption: string }) {
  return (
    <div className="min-w-0 overflow-x-auto rounded-lg border">
      <Table>
        <caption className="sr-only">{caption}</caption>
        <TableHeader><TableRow>{head.map((h, i) => <TableHead key={h} className={i ? "text-right" : ""}>{h}</TableHead>)}</TableRow></TableHeader>
        <TableBody>{rows.map((r, i) => <TableRow key={i}>{r.map((c, j) => <TableCell key={j} className={j ? "text-right tabular-nums" : "font-medium"}>{c}</TableCell>)}</TableRow>)}</TableBody>
      </Table>
    </div>
  )
}

function Overview() {
  const res = useApi<OfcomEnvelope<OfcomOverview>>("/ofcom/analytics/overview")
  return (
    <Load state={res} rows={3}>{(r) => (
      <>
        {r.warnings.map((w) => <Note key={w} tone="warn">{w}. Its figures are omitted rather than estimated.</Note>)}
        <Kpis kpis={r.data.kpis} />
        <Card className="min-w-0"><CardHeader><CardTitle>Datasets behind these figures</CardTitle><CardDescription>Each headline is one published row with its own year and unit. Nothing is summed across datasets.</CardDescription></CardHeader>
          <CardContent className="grid gap-3">{r.datasets.map((m) => <SourceBar key={m.dataset_id} meta={m} />)}</CardContent></Card>
      </>
    )}</Load>
  )
}

function Tv() {
  const [rg, setRg] = useState<Range>({ from: "", to: "" })
  const [chart, setChart] = useState("")
  const res = useApi<OfcomEnvelope<TvData>>(`/ofcom/analytics/tv${qs({ ...range(rg), chart })}`)
  return (
    <Load state={res} rows={3}>{(r) => {
      const d = r.data, meta = r.datasets[0], sel = d.selected
      const { rows, keys } = wide(d.series.map((s) => ({ ...s, label: s.channel_type ? `${s.breakdown} (${s.channel_type})` : s.breakdown })), "label")
      const latest = d.series.map((s) => ({ label: s.channel_type ? `${s.breakdown} (${s.channel_type})` : s.breakdown, last: s.points[s.points.length - 1] })).filter((s) => s.last)
      const base = sel.price_base ? `CPI adjusted, ${sel.price_base} prices` : "no price adjustment (hours)"
      return (
        <>
          <SourceBar meta={meta} />
          <Kpis kpis={d.kpis.map((k) => ({ ...k, sector: "tv" }))} />
          <div className="flex flex-wrap items-center gap-2">
            <PickSelect label="Chart" value={chart || sel.chart} options={d.charts.map((c) => c.chart).filter((c, i, a) => a.indexOf(c) === i)} onChange={setChart} />
            <YearRange period={meta.reporting_period} range={rg} onChange={setRg} />
          </div>
          <Cards>
            <TrendChart title={sel.chart} description={`${sel.metric} · ${base}`} data={rows} xKey="year" series={keys} unit={sel.units === "£" ? " £" : ` ${sel.units}`} period={meta.reporting_period.label} source={SOURCE}
              valueFormat={(v) => formatValue(v, sel.units)} compactAxis empty="No rows for this chart and period" />
            <Card className="min-w-0"><CardHeader><CardTitle>Latest year by breakdown</CardTitle><CardDescription>{sel.chart} · {base}</CardDescription></CardHeader>
              <CardContent><Grid caption="Latest value for each breakdown" head={["Breakdown", "Year", "Value"]} rows={latest.map((s) => [s.label, s.last.year, formatValue(s.last.value, sel.units)])} /></CardContent></Card>
          </Cards>
          <Note>{d.price_note} Revenue figures are at 2025 prices and spend figures at 2024 prices, as each row's source note states, so revenue and spend are not directly comparable.</Note>
        </>
      )
    }}</Load>
  )
}

function Radio() {
  const [rg, setRg] = useState<Range>({ from: "", to: "" })
  const res = useApi<OfcomEnvelope<RadioData>>(`/ofcom/analytics/radio${qs(range(rg))}`)
  return (
    <Load state={res} rows={3}>{(r) => {
      const d = r.data, meta = r.datasets[0]
      const parts = d.series.filter((s) => s.segment !== "Total commercial")
      const years = [...new Set(parts.flatMap((s) => s.points.map((p) => p.year)))].sort((a, b) => a - b)
      const rows = years.map((y) => ({ year: String(y), ...Object.fromEntries(parts.map((s, i) => [`s${i}`, s.points.find((p) => p.year === y)?.value ?? null])) }))
      const total = d.series.find((s) => s.segment === "Total commercial")
      const tRows = (total?.points ?? []).map((p) => ({ year: String(p.year), total: p.value }))
      return (
        <>
          <SourceBar meta={meta} />
          <YearRange period={meta.reporting_period} range={rg} onChange={setRg} />
          <Cards>
            <BarTrend title="Revenue by segment" description="Components published for each year" data={rows} xKey="year" stacked unit={` ${d.unit}`} period={meta.reporting_period.label} source={SOURCE}
              series={parts.map((s, i) => ({ key: `s${i}`, label: s.segment }))} />
            <TrendChart title="Total commercial radio revenue" data={tRows} xKey="year" series={[{ key: "total", label: "Total commercial" }]} unit={` ${d.unit}`} period={meta.reporting_period.label} source={SOURCE} kind="area" valueFormat={(v) => formatValue(v, d.unit)} />
          </Cards>
          <Card className="min-w-0"><CardHeader><CardTitle>Latest year and change</CardTitle><CardDescription>{d.latest_year}{d.previous_year ? ` against ${d.previous_year}` : ""} · {d.unit} (unit inferred, nominal)</CardDescription></CardHeader>
            <CardContent><Grid caption="Commercial radio revenue by segment" head={["Segment", `${d.latest_year}`, "Change", "Change %"]}
              rows={d.summary.map((s) => [s.segment, s.value == null ? "N/A" : `£${fmt(s.value)}m`, s.change == null ? "N/A" : `${s.change > 0 ? "+" : ""}${fmt(s.change)}`, s.change_pct == null ? "N/A" : `${s.change_pct > 0 ? "+" : ""}${s.change_pct}%`])} /></CardContent></Card>
          <p className="text-muted-foreground text-xs">{d.reconciliation.mismatched_years.length ? `Segments do not add to the total in ${d.reconciliation.mismatched_years.join(", ")}.` : `Segments add up to the published total in all ${d.reconciliation.years_checked} years.`}</p>
        </>
      )
    }}</Load>
  )
}

function Psb() {
  const [rg, setRg] = useState<Range>({ from: "", to: "" })
  const [scope, setScope] = useState("Total")
  const [tod, setTod] = useState("All Day")
  const res = useApi<OfcomEnvelope<PsbData>>(`/ofcom/analytics/psb${qs({ ...range(rg), scope, time_of_day: tod })}`)
  return (
    <Load state={res} rows={3}>{(r) => {
      const d = r.data, hours = r.datasets.find((m) => m.dataset_id === "psb-hours-spend")
      const period = hours?.reporting_period
      const ch = d.hours_by_channel ? wide(d.hours_by_channel.map((s) => ({ ...s })), "channel", 6) : null
      const sp = d.spend_by_channel ? wide(d.spend_by_channel.map((s) => ({ ...s })), "channel", 6) : null
      const genre = (d.hours_by_genre ?? []).map((g) => ({ genre: g.genre, hours: g.points.length ? g.points[g.points.length - 1].value : 0 })).sort((a, b) => b.hours - a.hours)
      const latest = d.latest_year
      const src = d.spend_by_source
      const srcW = src ? wide(src.series.map((s) => ({ ...s, label: `${s.type}` })), "label", 6) : null
      return (
        <>
          {r.warnings.map((w) => <Note key={w} tone="warn">{w}. Its charts are omitted rather than estimated.</Note>)}
          {r.datasets.map((m) => <SourceBar key={m.dataset_id} meta={m} />)}
          {d.kpis && <Kpis kpis={d.kpis.map((k) => ({ ...k, sector: "psb", dataset_id: "psb-hours-spend" }))} />}
          <div className="flex flex-wrap items-center gap-2">
            <PickSelect label="Output scope" value={scope} options={["Total", "First-run UK originations"]} onChange={setScope} />
            <PickSelect label="Time of day" value={tod} options={["All Day", "Daytime", "Peak"]} onChange={setTod} />
            <YearRange period={period} range={rg} onChange={setRg} />
          </div>
          {ch && sp && d.units && (
            <Cards>
              <BarTrend title="Hours of output by channel" description={scope} data={ch.rows} xKey="year" series={ch.keys} stacked unit=" hours" period={period?.label} source={SOURCE} valueFormat={plain} compactAxis />
              <BarTrend title="Spend by channel" description={`${scope} · unit inferred, price basis not stated`} data={sp.rows} xKey="year" series={sp.keys} stacked unit=" £000" period={period?.label} source={SOURCE} valueFormat={plain} compactAxis />
              <BarTrend title={`Hours by genre, ${latest ?? ""}`} description={`${scope} · latest year in the selection`} data={genre} xKey="genre" layout="horizontal" height={380} series={[{ key: "hours", label: "Hours" }]} unit=" hours" period={latest ? `Year ${latest}` : undefined} source={SOURCE} valueFormat={plain} />
              <Card className="min-w-0"><CardHeader><CardTitle>Top sub-genres, {latest}</CardTitle><CardDescription>All-day hours · {scope}</CardDescription></CardHeader>
                <CardContent><Grid caption="Top sub-genres by hours" head={["Sub-genre", "Genre", "Hours"]} rows={(d.top_sub_genres ?? []).map((s) => [s.sub_genre, s.genre, fmt(s.hours)])} /></CardContent></Card>
            </Cards>
          )}
          {srcW && src && (
            <TrendChart title="First-run origination spend by source" description="Nominal terms (stated in the file) · unit inferred as £" data={srcW.rows} xKey="year" series={srcW.keys} unit=" £" period={r.datasets.find((m) => m.dataset_id === "psb-spend-by-source")?.reporting_period.label}
              source={SOURCE} valueFormat={(v) => formatValue(v, "£")} compactAxis />
          )}
          {d.reconciliation && (
            <p className="text-muted-foreground flex flex-wrap items-center gap-2 text-xs">
              <Badge variant={d.reconciliation.mismatch_count ? "warning-light" : "success-light"}>{d.reconciliation.mismatch_count ? `${d.reconciliation.mismatch_count} mismatches` : "Reconciled"}</Badge>
              The by-channel and by-genre views are the same totals split two ways: {d.reconciliation.groups_checked} year/measure/scope groups were compared.
            </p>
          )}
        </>
      )
    }}</Load>
  )
}

function Telecoms() {
  const [rg, setRg] = useState<Range>({ from: "", to: "" })
  const [sector, setSector] = useState("")
  const [title, setTitle] = useState("Summary of UK telecoms revenues: Retail mobile")
  const res = useApi<OfcomEnvelope<TelecomsData>>(`/ofcom/analytics/telecoms${qs({ ...range(rg), sector, title })}`)
  return (
    <Load state={res} rows={3}>{(r) => {
      const d = r.data, meta = r.datasets[0], sel = d.selected
      const options = d.series.map((s) => s.title)
      return (
        <>
          <SourceBar meta={meta} />
          <Kpis kpis={d.kpis.map((k) => ({ ...k, sector: "telecoms" }))} />
          <div className="flex flex-wrap items-center gap-2">
            <PickSelect label="Sector" value={sector} options={d.sectors} all="All sectors" onChange={(v) => { setSector(v); setTitle("") }} />
            <PickSelect label="Series" value={title} options={options} all="Choose a series" onChange={setTitle} />
            <YearRange period={meta.reporting_period} range={rg} onChange={setRg} />
          </div>
          {!sel && <Note>Choose a series to chart it. {d.series.length} series are available{sector ? ` in ${sector}` : ""}.</Note>}
          {sel && (
            <Cards>
              {d.points.length > 0
                ? <TrendChart title={sel.title} description={`${sel.sector} · ${sel.metric}`} data={d.points.map((p) => ({ year: String(p.year), value: p.value }))} xKey="year" series={[{ key: "value", label: sel.breakdown || sel.legend }]}
                    unit={sel.unit ? ` ${sel.unit}` : ""} period={`${sel.first_year}–${sel.last_year}`} source={SOURCE} valueFormat={(v) => formatValue(v, sel.unit)} />
                : null}
              {d.categories.length > 0
                ? <BarTrend title={sel.title} description={`${sel.breakdown} · survey results by category`} data={d.categories.map((c) => ({ category: c.category, value: c.value }))} xKey="category" layout="horizontal" height={300}
                    series={[{ key: "value", label: sel.breakdown || "Value" }]} unit={sel.unit ? ` ${sel.unit}` : ""} source={SOURCE} valueFormat={plain} />
                : null}
              {d.points.length === 0 && d.categories.length === 0 && <Note tone="warn">No published values for this series in the selected years. Cells marked "-" in the file are not published, not zero.</Note>}
            </Cards>
          )}
          {sel?.source_note && <Note>{sel.source_note}</Note>}
        </>
      )
    }}</Load>
  )
}

const STATUS = { valid: ["success-light", "Valid"], valid_with_warnings: ["warning-light", "Valid with notices"], invalid: ["destructive-light", "Invalid"], not_ingested: ["outline", "Not loaded yet"] } as const

/** Integer columns are years and codes, so their range is printed without digit grouping (2013, not 2,013). */
function Detail({ id }: { id: string }) {
  const res = useApi<OfcomDataset>(`/ofcom/datasets/${id}`)
  return (
    <Load state={res} rows={2}>{(d) => (
      <div className="grid min-w-0 gap-3">
        <SourceBar meta={d.dataset} />
        {d.schema.issues.length === 0 ? <Note>No validation issues.</Note> : (
          <ul className="grid gap-2" aria-label="Validation issues">
            {d.schema.issues.map((i) => (
              <li key={i.code} className="min-w-0 rounded-md border p-2 text-sm">
                <Badge variant={i.level === "error" ? "destructive-light" : i.level === "warning" ? "warning-light" : "info-light"}>{i.level}</Badge>{" "}
                {i.message} <span className="text-muted-foreground">({fmt(i.count)})</span>
                {i.examples[0] && <p className="text-muted-foreground mt-1 text-xs break-words">e.g. {i.examples[0]}</p>}
              </li>
            ))}
          </ul>
        )}
        <Grid caption={`Columns of ${d.dataset.title}`} head={["Column", "Expected", "Observed", "Empty", "Distinct", "Range"]}
          rows={d.schema.columns.map((c) => [c.name, c.declared ?? "not in schema", Object.entries(c.observed).map(([k, v]) => `${k} ${fmt(v)}`).join(", ") || "-", `${fmt(c.nulls)}${c.null_pct != null ? ` (${c.null_pct}%)` : ""}`,
            c.distinct_capped ? "25+" : c.distinct ?? "-", c.min != null ? (c.declared === "int" ? `${c.min} to ${c.max}` : `${plain(c.min)} to ${plain(c.max ?? 0)}`) : "-"])} />
        {d.sample.length > 0 && <Grid caption="First rows" head={Object.keys(d.sample[0])} rows={d.sample.slice(0, 5).map((row) => Object.values(row).map((v) => (v.length > 40 ? `${v.slice(0, 40)}…` : v)))} />}
      </div>
    )}</Load>
  )
}

function Datasets() {
  const res = useApi<{ items: OfcomSummary[]; notice: string }>("/ofcom/datasets")
  const [open, setOpen] = useState("")
  return (
    <Load state={res} rows={3}>{(r) => (
      <>
        <Note>{r.notice}</Note>
        <div className="min-w-0 overflow-x-auto rounded-lg border">
          <Table>
            <caption className="sr-only">The five Ofcom datasets</caption>
            <TableHeader><TableRow><TableHead>Dataset</TableHead><TableHead>File</TableHead><TableHead>Validation</TableHead><TableHead>Reporting period</TableHead><TableHead className="text-right">Rows</TableHead><TableHead>Freshness</TableHead><TableHead><span className="sr-only">Schema</span></TableHead></TableRow></TableHeader>
            <TableBody>{r.items.map((i) => {
              const [variant, label] = STATUS[i.status as keyof typeof STATUS] ?? STATUS.not_ingested
              return (
                <TableRow key={i.id}>
                  <TableCell className="font-medium">{i.title}</TableCell>
                  <TableCell className="text-muted-foreground text-xs break-all">{i.key}{i.size_bytes ? ` · ${fmt(i.size_bytes / 1048576, 1)} MB` : ""}</TableCell>
                  <TableCell><Badge variant={variant}>{label}</Badge></TableCell>
                  <TableCell>{i.reporting_period?.label ?? "N/A"}</TableCell>
                  <TableCell className="text-right tabular-nums">{i.rows == null ? "N/A" : fmt(i.rows)}</TableCell>
                  <TableCell className="text-xs">{i.freshness.checked_at ? `Checked ${londonDateTime(i.freshness.checked_at)}` : "Never checked"}</TableCell>
                  <TableCell><button type="button" className="text-primary text-sm underline" aria-expanded={open === i.id} onClick={() => setOpen(open === i.id ? "" : i.id)}>{open === i.id ? "Hide schema" : "Show schema"}</button></TableCell>
                </TableRow>
              )
            })}</TableBody>
          </Table>
        </div>
        {open && <Detail id={open} />}
      </>
    )}</Load>
  )
}

function Ingestion() {
  const res = useApi<S3Status>("/ingestion/s3/status")
  return (
    <Load state={res} rows={3}>{(r) => {
      const barb = r.sources.find((x): x is S3BarbStatus => x.id === "barb")
      const others = r.sources.filter((x) => x.id !== "barb") as OfcomSummary[]
      const st = barb ? (BARB_STATE[barb.state] ?? { label: barb.state, tone: "outline" as const }) : null
      return (
        <>
          <Note>{r.notice}</Note>
          <p className="flex flex-wrap items-center gap-2 text-xs">
            <Badge variant="success-light">Private bucket</Badge><Badge variant="outline">Region {r.region}</Badge>
            <Badge variant="outline">{r.access === "iam-role" ? "Access: IAM role" : "Access: local AWS profile"}</Badge>
            <span className="text-muted-foreground">Source objects are checked at most every {Math.round(r.check_interval_seconds / 60)} min; the bucket name and credentials are never shown.</span>
          </p>
          {barb && st && (
            <Card className="min-w-0"><CardHeader><CardTitle className="flex flex-wrap items-center gap-2">{barb.title}<Badge variant={st.tone}>{st.label}</Badge></CardTitle>
              <CardDescription>{barb.attribution}</CardDescription></CardHeader>
              <CardContent className="grid gap-3 text-sm">
                {barb.state === "needs_period" && <Note tone="warn">{barb.last_run?.message}</Note>}
                {barb.state === "rejected" && <Note tone="bad">{barb.last_run?.message}</Note>}
                {barb.error && <Note tone="bad">S3 could not be read ({barb.error}).</Note>}
                <p className="text-muted-foreground text-xs">File <code>{barb.key}</code>{barb.object ? ` · ${fmt(barb.object.size_bytes / 1024, 1)} KB · uploaded ${barb.object.last_modified ? londonDateTime(barb.object.last_modified) : "N/A"}` : ""} · history stored {barb.persistence === "s3" ? "durably in S3" : "on local disk only (lost when the instance restarts)"}</p>
                {barb.definitions ? (
                  <dl className="grid gap-x-6 gap-y-1 sm:grid-cols-2">
                    {([["Measurement", barb.definitions.measurement], ["Universe", `${barb.definitions.universe} (${fmt(barb.definitions.universe_size)})`], ["Reach", barb.definitions.reach],
                      ["Share", barb.definitions.share], ["Minutes", barb.definitions.minutes], ["Latest reporting period", `${barb.definitions.latest_period.start} to ${barb.definitions.latest_period.end}`]] as const)
                      .map(([k, v]) => <div key={k} className="min-w-0"><dt className="text-muted-foreground text-xs">{k}</dt><dd className="break-words">{v}</dd></div>)}
                  </dl>
                ) : null}
                {barb.definitions && <Note>{barb.definitions.historical}</Note>}
                {barb.imports.length > 0 && <Grid caption="Imported Barb reporting periods" head={["Period", "Type", "Channels", "Imported"]}
                  rows={barb.imports.map((i) => [`${i.period_start} to ${i.period_end}${i.revision ? " (revision)" : ""}`, i.period_type === "four_week" ? "Four-week" : "Weekly", fmt(i.channels), londonDateTime(i.imported_at)])} />}
              </CardContent></Card>
          )}
          <Card className="min-w-0"><CardHeader><CardTitle>Ofcom datasets</CardTitle><CardDescription>Annual industry statistics, validated and cached from S3.</CardDescription></CardHeader>
            <CardContent><Grid caption="Ofcom dataset ingestion status" head={["Dataset", "Validation", "Rows", "Last checked", "Freshness"]}
              rows={others.map((i) => [i.title, (STATUS[i.status as keyof typeof STATUS] ?? STATUS.not_ingested)[1], i.rows == null ? "N/A" : fmt(i.rows), i.freshness.checked_at ? londonDateTime(i.freshness.checked_at) : "Never",
                i.freshness.state === "current" ? "Current" : i.freshness.state === "stale" ? `Stale${i.freshness.error ? ` (${i.freshness.error})` : ""}` : "No data"])} /></CardContent></Card>
        </>
      )
    }}</Load>
  )
}

export default function Ofcom() {
  const route = useRoute()
  const tab = (TABS.find(([id]) => id === route.args[0])?.[0] ?? "overview") as Tab
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-5">
      <PageHead title="Ofcom Analytics" description="Official Ofcom industry statistics for television, commercial radio, public service broadcasters and telecoms, read from the platform's data store and cached after validation."
        actions={<Badge variant="info-light"><DatabaseIcon className="size-3" aria-hidden="true" />Industry statistics, not audience data</Badge>} />
      <Note>Ofcom revenue, spend and output figures describe the industry. They are not audience viewing figures and are never combined with Barb or YouTube audience metrics.</Note>
      <Tabs value={tab} onValueChange={(v) => go(`ofcom/${v}`)}>
        <div className="max-w-full overflow-x-auto"><TabsList aria-label="Ofcom sections">{TABS.map(([id, label]) => <TabsTrigger key={id} value={id}>{label}</TabsTrigger>)}</TabsList></div>
      </Tabs>
      <section aria-label={TABS.find(([id]) => id === tab)?.[1]} className="grid min-w-0 grid-cols-[minmax(0,1fr)] gap-4">
        {tab === "overview" && <Overview />}{tab === "tv" && <Tv />}{tab === "radio" && <Radio />}{tab === "psb" && <Psb />}{tab === "telecoms" && <Telecoms />}{tab === "datasets" && <Datasets />}{tab === "ingestion" && <Ingestion />}
      </section>
    </div>
  )
}
