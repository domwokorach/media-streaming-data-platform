import { ClockIcon, PercentIcon, TvIcon, UsersIcon } from "lucide-react"
import { BarTrend, TrendChart } from "@/components/charts"
import { BrandMark, useBrands } from "@/components/brand"
import { Load } from "@/components/load"
import { MetricTile } from "@/components/metric-tile"
import { Delta, Freshness } from "@/components/status"
import { EmptyBlock, Note, PageHead } from "@/components/states"
import { Card } from "@/components/ui/card"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { useApi } from "@/lib/api"
import { compact, fmt } from "@/lib/format"
import { BARB_STATE, type S3BarbStatus, type S3Status } from "@/lib/ofcom"
import type { BarbAudience, BarbHistory, ViewingHours } from "@/lib/types"

const hrs = (h: number | null | undefined, d = 2) => (h == null ? "N/A" : `${fmt(h, d)} h`)

/** Why nothing is shown yet, read from the private S3 source's own status. Never invents a figure or a date. */
function ImportStatus() {
  const res = useApi<S3Status>("/ingestion/s3/status")
  const barb = res.data?.sources.find((x): x is S3BarbStatus => x.id === "barb")
  if (!barb) return null
  const st = BARB_STATE[barb.state] ?? { label: barb.state, tone: "outline" as const }
  const awaiting = barb.awaiting
  return (
    <Note tone={barb.state === "needs_period" || barb.state === "rejected" ? "warn" : undefined}>
      <strong>Barb file in S3: {st.label}.</strong>{" "}
      {barb.object ? `A ${fmt(barb.object.size_bytes / 1024, 1)} KB export is present. ` : ""}
      {awaiting ?? barb.last_run?.message ?? (barb.error ? `S3 could not be read (${barb.error}).` : "")}
    </Note>
  )
}

export default function Audience() {
  const aud = useApi<BarbAudience>("/api/audience")
  const hist = useApi<BarbHistory>("/api/audience/history")
  const vh = useApi<ViewingHours>("/api/viewing-hours")
  const { data: brands } = useBrands()
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-5">
      <PageHead title="UK Television Audience (Barb)" description="Measured UK audience from Barb's weekly viewing summary, with change against the previous comparable period. Barb is the UK TV industry currency; TVmaze ratings are never used as audience." />
      <Load state={aud} rows={3}>{(a) => {
        if (!a.available || !a.period) return (
          <>
            <EmptyBlock title="No Barb audience data imported yet" hint={a.reason} icon={<TvIcon className="size-8 opacity-60" aria-hidden="true" />} />
            <ImportStatus />
            <Note>Barb publishes the table at <a className="underline" href={a.source_url} target="_blank" rel="noreferrer noopener">its weekly viewing summary page</a>, which offers a CSV download but no public API. An administrator imports that CSV via <code>POST /api/audience/import</code>. No figures are estimated in the meantime.</Note>
          </>
        )
        const p = a.period, tr = a.total_reach
        const fourWeek = p.type === "four_week"
        return (
          <>
            <section className="grid grid-cols-[repeat(auto-fill,minmax(min(100%,220px),1fr))] gap-3">
              <MetricTile icon={UsersIcon} label="Total TV audience reach" value={tr?.thousands != null ? `${compact(tr.thousands * 1000)}` : "N/A"} unavailable={tr?.thousands == null}
                sub={tr ? `${tr.channel} · ${p.universe}` : "Barb's weekly table has no published all-TV total in this import"} />
              <MetricTile icon={PercentIcon} label="Audience reach %" value={tr?.pct != null ? `${fmt(tr.pct, 1)}%` : "N/A"} unavailable={tr?.pct == null} tone="success"
                sub={p.universe_size ? `of the Barb universe (${fmt(p.universe_size)}), not the ONS population` : "Needs the Barb universe size"} />
              <MetricTile icon={TvIcon} label="Reporting period" value={`${p.start} to ${p.end}`} tone="info" sub={`${fourWeek ? "Four-week" : "Weekly"} · ${p.basis}`} />
              <MetricTile icon={ClockIcon} label="Last import" value={a.last_updated ? new Date(a.last_updated).toLocaleDateString("en-GB") : "N/A"} unavailable={!a.last_updated} tone="neutral" sub={<Freshness at={a.last_updated} />} />
            </section>
            <Note>Historical reporting period {p.start} to {p.end}, imported {a.last_updated ? new Date(a.last_updated).toLocaleDateString("en-GB") : "on an unknown date"}. This is a published {fourWeek ? "four-week" : "weekly"} report, not real-time viewing.</Note>
            {a.missing_previous && <Note tone="warn">{a.missing_previous} Change is shown as unavailable rather than zero.</Note>}
            {a.comparison_note && <Note tone="warn">{a.comparison_note}</Note>}
            <section aria-label="Broadcaster audience share" className="grid grid-cols-[repeat(auto-fill,minmax(min(100%,230px),1fr))] gap-3">
              {a.broadcasters.map((b) => (
                <Card key={b.id} className="min-w-0 gap-2 p-4">
                  <div className="flex items-center gap-3"><BrandMark name={b.name} logo={brands?.broadcasters.find((x) => x.domain === b.domain)?.logo ?? null} size={26} /><h3 className="font-semibold">{b.name}</h3></div>
                  <p className="text-2xl font-semibold tabular-nums">{b.share_pct == null ? <span className="text-muted-foreground">N/A</span> : `${fmt(b.share_pct, 1)}%`}</p>
                  <p className="text-muted-foreground text-xs">Audience share{b.share_method === "sum_of_channels" ? " (sum of its channels)" : ""}</p>
                  <Delta change={b.change.share_pct} unit=" pts" />
                </Card>
              ))}
            </section>
            <BarTrend title="Audience share by broadcaster" unit="%" layout="horizontal" height={240} period={`${p.start} to ${p.end}`} data={a.broadcasters.filter((b) => b.share_pct != null).map((b) => ({ name: b.name, share: b.share_pct }))} xKey="name"
              series={[{ key: "share", label: "Audience share" }]} empty="No broadcaster has a complete published share in this import" source="Barb weekly viewing summary (authorised import)" />
            <Card className="min-w-0 p-0">
              <div className="overflow-x-auto"><Table>
                <TableHeader><TableRow><TableHead>Channel</TableHead><TableHead className="text-right">Reach (000s)</TableHead><TableHead className="text-right">Change</TableHead><TableHead className="text-right">Share</TableHead><TableHead className="text-right">Change</TableHead><TableHead className="text-right">Avg daily mins</TableHead></TableRow></TableHeader>
                <TableBody>{a.channels.map((c) => (
                  <TableRow key={c.channel}>
                    <TableCell className="font-medium">{c.channel}</TableCell>
                    <TableCell className="text-right tabular-nums">{fmt(c.reach_thousands)}</TableCell>
                    <TableCell className="text-right"><Delta change={c.change.reach_thousands} digits={0} /></TableCell>
                    <TableCell className="text-right tabular-nums">{c.share_pct == null ? "N/A" : `${fmt(c.share_pct, 1)}%`}</TableCell>
                    <TableCell className="text-right"><Delta change={c.change.share_pct} unit=" pts" /></TableCell>
                    <TableCell className="text-right tabular-nums">{fmt(c.avg_daily_minutes, 1)}</TableCell>
                  </TableRow>))}</TableBody>
              </Table></div>
            </Card>
            <Note>Source: <a className="underline" href={a.source_url} target="_blank" rel="noreferrer noopener">Barb</a>, {p.basis}, universe: {p.universe}. Percentage change = (current − previous) ÷ previous × 100 against the previous {fourWeek ? "four-week" : "week"}; points change for shares.</Note>
          </>
        )
      }}</Load>
      <Load state={hist} rows={1} height={260}>{(h) => !h.available || !h.labels?.length ? null : (
        <>
          <TrendChart title="Audience share trend" description="Share of viewing per broadcaster, imported periods only" unit="%" data={h.labels.map((l, i) => Object.fromEntries([["period", l], ...h.series.map((s) => [s.id, s.share_pct[i] ?? null])]))}
            xKey="period" series={h.series.map((s) => ({ key: s.id, label: s.name }))} empty="Not enough periods imported" source="Barb weekly viewing summary" />
          {!!h.gaps?.length && <Note tone="warn">Periods starting {h.gaps.join(", ")} were not imported; they are gaps, not zero.</Note>}
        </>
      )}</Load>
      <Load state={vh} rows={1} height={200}>{(v) => !v.available ? null : (
        <section className="grid gap-3">
          <h3 className="text-lg font-semibold">Viewing time</h3>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            {v.broadcasters.map((b) => (
              <MetricTile key={b.id} icon={ClockIcon} label={`${b.name} · average per person`} value={`${hrs(b.avg_daily_hours)} / day`} unavailable={b.avg_daily_hours == null} tone="info"
                sub={b.avg_daily_hours != null ? `${hrs(b.avg_weekly_hours, 1)} per week` : (b.note ?? undefined)} />
            ))}
          </div>
          {v.aggregate_note && <Note>{v.aggregate_note} Aggregate viewing hours are not shown. {v.conversion}.</Note>}
        </section>
      )}</Load>
    </div>
  )
}
