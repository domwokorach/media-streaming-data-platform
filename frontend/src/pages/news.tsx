import { useState } from "react"
import { BrandMark, useBrands } from "@/components/brand"
import { Load } from "@/components/load"
import { Badge } from "@/components/reui/badge"
import { Note, PageHead } from "@/components/states"
import { Button } from "@/components/ui/button"
import { Card } from "@/components/ui/card"
import { useApi } from "@/lib/api"
import { londonDateTime } from "@/lib/format"

interface Item { publisher_id: string; publisher: string; domain: string; headline: string; description: string | null; published_at: string | null; category: string | null; url: string }
interface News { items: Item[]; total: number; limit: number; offset: number; categories: string[]; publishers: { id: string; name: string; state: string; count: number }[]; attribution: string }
const LIMIT = 12

export default function NewsPage() {
  const [pub, setPub] = useState("")
  const [offset, setOffset] = useState(0)
  const { data: brands } = useBrands()
  const res = useApi<News>(`/news?limit=${LIMIT}&offset=${offset}${pub ? `&publisher=${pub}` : ""}`)
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-4">
      <PageHead title="News" description="Headlines from BBC, Sky and Channel 4 RSS feeds. Text only; each card links to the original article." />
      <div className="flex flex-wrap gap-2" role="group" aria-label="Publisher">
        {[["", "All"], ["bbc", "BBC"], ["sky", "Sky"], ["channel4", "Channel 4"]].map(([id, label]) => <Button key={id} size="sm" variant={pub === id ? "default" : "outline"} aria-pressed={pub === id} onClick={() => { setPub(id); setOffset(0) }}>{label}</Button>)}
      </div>
      <Load state={res} rows={3}>{(n) => (
        <>
          {n.items.length === 0 && <Note tone="warn">No headlines are available right now. The publishers' feeds may be temporarily unreachable.</Note>}
          <div className="grid grid-cols-[repeat(auto-fill,minmax(min(100%,300px),1fr))] gap-3">
            {n.items.map((it) => (
              <Card key={it.url} className="min-w-0 gap-2 p-4">
                <div className="flex items-center gap-2 text-xs"><BrandMark name={it.publisher} logo={brands?.broadcasters.find((b) => b.id === it.publisher_id)?.logo} size={20} /><span className="font-medium">{it.publisher}</span>{it.category && <Badge variant="outline">{it.category}</Badge>}</div>
                <h3 className="text-sm leading-snug font-semibold break-words">{/^https:\/\//.test(it.url) ? <a className="hover:underline" href={it.url} target="_blank" rel="noopener noreferrer">{it.headline}</a> : it.headline}</h3>
                {it.description && <p className="text-muted-foreground line-clamp-3 text-sm break-words">{it.description}</p>}
                <p className="text-muted-foreground mt-auto text-xs">{it.published_at ? londonDateTime(it.published_at) : "Date not supplied"}</p>
              </Card>))}
          </div>
          <div className="flex items-center justify-between gap-2"><Button size="sm" variant="outline" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - LIMIT))}>Previous</Button><span className="text-muted-foreground text-sm">{n.total ? `${offset + 1}-${Math.min(offset + LIMIT, n.total)} of ${n.total}` : "0 results"}</span><Button size="sm" variant="outline" disabled={offset + LIMIT >= n.total} onClick={() => setOffset(offset + LIMIT)}>Next</Button></div>
          <p className="text-muted-foreground text-xs">{n.attribution}</p>
        </>
      )}</Load>
    </div>
  )
}
