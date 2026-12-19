import { useMemo } from "react"
import { BarTrend } from "@/components/charts"
import { col, localPage } from "@/components/columns"
import { Load } from "@/components/load"
import { Note, PageHead } from "@/components/states"
import { ServerGrid } from "@/components/server-grid"
import { useApi } from "@/lib/api"
import type { Envelope, RankingRow, StreamingData } from "@/lib/types"

export default function Netflix() {
  const st = useApi<Envelope<StreamingData>>("/analytics/streaming?preset=last_30_days")
  const columns = useMemo(() => [
    col<RankingRow>("rank", "Rank", undefined, { size: 70, right: true }), col<RankingRow>("title", "Title", (r) => <span className="font-medium break-words">{r.title}</span>, { size: 260 }),
    col<RankingRow>("category", "Category", undefined, { size: 110 }), col<RankingRow>("week", "Week", undefined, { size: 110 }),
    col<RankingRow>("season_title", "Season", (r) => r.season_title?.split(": ").slice(1).join(": ") || "N/A", { size: 150, sortable: false }), col<RankingRow>("weeks_in_top10", "Weeks in Top 10", (r) => r.weeks_in_top10 ?? "N/A", { size: 140, right: true })], [])
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-5">
      <PageHead title="Netflix Top 10" description="Netflix's published weekly UK Top 10. These are popularity rankings, not viewer counts and not television audience." />
      <Load state={st} rows={2}>{({ data }) => !data.rankings.available ? <Note tone="warn">Netflix rankings are not loaded yet. Nothing is estimated in the meantime.</Note> : (
        <>
          <Note>{data.rankings.notice}</Note>
          <BarTrend title="Weeks in the Top 10" description="TV titles in the latest week" unit=" weeks" layout="horizontal" height={320} period={data.rankings.items[0] ? `Week of ${data.rankings.items[0].week}` : undefined}
            data={data.rankings.items.filter((r) => r.category.toLowerCase().includes("tv") && r.weeks_in_top10 != null).slice(0, 10).map((r) => ({ title: `#${r.rank} ${r.title}`.slice(0, 30), weeks: r.weeks_in_top10 }))} xKey="title" series={[{ key: "weeks", label: "Weeks in Top 10" }]} source={`${data.rankings.source}, ${data.rankings.refresh_frequency}`} />
          <ServerGrid<RankingRow> id="nflx" columns={columns} getRowId={(r) => `${r.week}-${r.category}-${r.rank}`} exportName="netflix-top10" selectable={false} searchLabel="Search titles"
            filters={[{ key: "category", label: "Category", options: [...new Set(data.rankings.items.map((r) => r.category))] }, { key: "week", label: "Week", options: [...new Set(data.rankings.items.map((r) => r.week))] }]}
            fetchPage={async (g) => localPage(data.rankings.items, g, ["title"], { rank: (r) => r.rank, title: (r) => r.title.toLowerCase(), weeks_in_top10: (r) => r.weeks_in_top10, week: (r) => r.week, category: (r) => r.category })} defaultSort={{ id: "rank", desc: false }} />
        </>
      )}</Load>
    </div>
  )
}
