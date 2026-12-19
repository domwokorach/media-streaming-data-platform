import { useEffect, useState } from "react"
import { Command, CommandDialog, CommandEmpty, CommandGroup, CommandInput, CommandItem, CommandList } from "@/components/ui/command"
import { get } from "@/lib/api"
import { ALL } from "./nav"
import { MIcon } from "./material-icon"
import { go } from "./router"

interface ShowHit { id: number; name: string; year: string | null; channel: string | null }
interface PersonHit { id: number; name: string; country: string | null }

/** Global command search: pages (instant) plus programmes and people from TVmaze (debounced, cancellable). Opens with / or Ctrl/Cmd+K. */
export function CommandSearch({ open, onOpenChange }: { open: boolean; onOpenChange: (o: boolean) => void }) {
  const [q, setQ] = useState("")
  const [shows, setShows] = useState<ShowHit[]>([])
  const [people, setPeople] = useState<PersonHit[]>([])
  const [busy, setBusy] = useState(false)
  useEffect(() => {
    const on = (e: KeyboardEvent) => {
      const typing = /INPUT|TEXTAREA|SELECT/.test((document.activeElement?.tagName ?? "")) || (document.activeElement as HTMLElement | null)?.isContentEditable
      if (((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") || (e.key === "/" && !typing)) { e.preventDefault(); onOpenChange(true) }
    }
    window.addEventListener("keydown", on)
    return () => window.removeEventListener("keydown", on)
  }, [onOpenChange])
  useEffect(() => {
    if (q.trim().length < 2) { setShows([]); setPeople([]); setBusy(false); return }
    const ctl = new AbortController(); setBusy(true)
    const t = setTimeout(() => {
      get<{ shows: ShowHit[]; people: PersonHit[] }>(`/tvmaze/search?q=${encodeURIComponent(q.trim())}&limit=6`, { signal: ctl.signal })
        .then((r) => { setShows(r.shows.slice(0, 6)); setPeople(r.people.slice(0, 4)); setBusy(false) }, (e: Error) => { if (e.name !== "AbortError") { setShows([]); setPeople([]); setBusy(false) } })
    }, 250)
    return () => { clearTimeout(t); ctl.abort() }
  }, [q])
  const pick = (route: string) => { onOpenChange(false); setQ(""); go(route) }
  const needle = q.trim().toLowerCase()
  const pages = ALL().filter((p) => !needle || p.label.toLowerCase().includes(needle)).slice(0, needle ? 8 : 12)
  return (
    <CommandDialog open={open} onOpenChange={onOpenChange} title="Search" description="Search pages, programmes and people">
      <Command shouldFilter={false}>
        <CommandInput value={q} onValueChange={setQ} placeholder="Search pages, programmes and people…" aria-label="Search pages, programmes and people" />
        <CommandList>
          <CommandEmpty>{busy ? "Searching…" : "No matches"}</CommandEmpty>
          {pages.length > 0 && <CommandGroup heading="Pages">{pages.map((p) => <CommandItem key={p.id} value={`page-${p.id}`} onSelect={() => pick(p.id)}><MIcon name={p.icon} className="text-base" />{p.label}</CommandItem>)}</CommandGroup>}
          {shows.length > 0 && <CommandGroup heading="Programmes">{shows.map((s) => <CommandItem key={s.id} value={`show-${s.id}`} onSelect={() => pick(`programme/${s.id}`)}><MIcon name="movie" className="text-base" /><span className="truncate">{s.name}</span><span className="text-muted-foreground ml-auto text-xs">{[s.year, s.channel].filter(Boolean).join(" · ")}</span></CommandItem>)}</CommandGroup>}
          {people.length > 0 && <CommandGroup heading="People">{people.map((p) => <CommandItem key={p.id} value={`person-${p.id}`} onSelect={() => pick(`person/${p.id}`)}><MIcon name="person" className="text-base" />{p.name}<span className="text-muted-foreground ml-auto text-xs">{p.country}</span></CommandItem>)}</CommandGroup>}
          {needle.length >= 2 && <CommandGroup heading="More"><CommandItem value="all" onSelect={() => pick(`search/${encodeURIComponent(q.trim())}`)}><MIcon name="manage_search" className="text-base" />All results for “{q.trim()}”</CommandItem></CommandGroup>}
        </CommandList>
      </Command>
    </CommandDialog>
  )
}
