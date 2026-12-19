import { ExternalLinkIcon } from "lucide-react"
import { Badge } from "@/components/reui/badge"
import { ErrorBlock, LoadingBlock, Note } from "@/components/states"
import { Button } from "@/components/ui/button"
import { useApi } from "@/lib/api"
import { londonDateTime } from "@/lib/format"
import type { ScheduleItem } from "@/lib/types"

interface Detail {
  programme_id: number; programme_name: string; network: string | null; streaming_platform: string | null; country: string | null; genres: string[]
  language: string | null; runtime: number | null; programme_rating: number | null; programme_status: string | null; description: string | null
  image: string | null; source_url: string | null; premiered: string | null; scheduled_episodes: ScheduleItem[]; detail_source: string
}
const safe = (u: string | null) => (u && /^https:\/\/(static|www)\.tvmaze\.com\//.test(u) ? u : null)

/** Programme panel used beside the calendar and the catalogue grid. Reads the existing /tv/programmes/{id} endpoint. */
export function ProgrammeDetail({ id }: { id: number }) {
  const { data: p, error, loading, reload } = useApi<Detail>(`/tv/programmes/${id}`)
  if (loading && !p) return <LoadingBlock rows={3} />
  if (error && !p) return <ErrorBlock error={error} retry={reload} />
  if (!p) return null
  const img = safe(p.image), link = safe(p.source_url)
  return (
    <article className="grid grid-cols-[minmax(0,1fr)] gap-3" aria-label={`${p.programme_name} details`}>
      <div className="flex gap-3">
        {img ? <img src={img} alt={`${p.programme_name} artwork`} loading="lazy" decoding="async" referrerPolicy="no-referrer" className="aspect-[2/3] w-24 shrink-0 rounded-md object-cover" /> : <div className="bg-muted aspect-[2/3] w-24 shrink-0 rounded-md" aria-hidden="true" />}
        <div className="min-w-0">
          <h3 className="text-lg leading-tight font-semibold break-words">{p.programme_name}</h3>
          <p className="text-muted-foreground mt-1 text-sm break-words">{[p.network ?? p.streaming_platform, p.country, p.language].filter(Boolean).join(" · ") || "Channel not listed"}</p>
          <div className="mt-2 flex flex-wrap gap-1">{p.genres.map((g) => <Badge key={g} variant="outline">{g}</Badge>)}</div>
        </div>
      </div>
      <p className="text-sm leading-relaxed break-words">{p.description ?? "No description supplied by TVmaze."}</p>
      <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-sm">
        {[["Status", p.programme_status], ["Premiered", p.premiered], ["Runtime", p.runtime ? `${p.runtime} min` : null], ["Community rating", p.programme_rating != null ? `${p.programme_rating} / 10` : null]].map(([k, v]) => (
          <div key={k as string} className="contents"><dt className="text-muted-foreground">{k}</dt><dd>{v ?? "N/A"}</dd></div>
        ))}
      </dl>
      <Note>The TVmaze rating is a community score, not an audience measurement.</Note>
      <div>
        <h4 className="mb-1 text-sm font-medium">Scheduled broadcasts ({p.scheduled_episodes.length})</h4>
        {p.scheduled_episodes.length ? <ul className="grid gap-1 text-sm">{p.scheduled_episodes.slice(0, 8).map((e) => (
          <li key={e.episode_id} className="flex flex-wrap justify-between gap-2"><span className="break-words">{e.episode_title ?? "Untitled"}</span><span className="text-muted-foreground">{londonDateTime(e.broadcast_utc)}</span></li>))}</ul>
          : <p className="text-muted-foreground text-sm">No broadcasts stored for this programme.</p>}
      </div>
      <div className="flex flex-wrap gap-2">
        <Button size="sm" nativeButton={false} render={<a href={`#/programme/${p.programme_id}`} />}>Full programme page</Button>
        {link && <Button size="sm" variant="outline" nativeButton={false} render={<a href={link} target="_blank" rel="noopener noreferrer" />}><ExternalLinkIcon aria-hidden="true" />TVmaze</Button>}
      </div>
    </article>
  )
}
