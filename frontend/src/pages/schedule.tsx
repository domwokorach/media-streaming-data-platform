import { useState } from "react"
import { Note, PageHead } from "@/components/states"
import { ProgrammeDetail } from "@/components/programme-detail"
import { ScheduleCalendar } from "@/components/schedule-calendar"
import { SplitView } from "@/components/split-view"
import { useApi } from "@/lib/api"

export default function Schedule() {
  const [sel, setSel] = useState<number | null>(null)
  const genres = useApi<{ items: { genre: string }[] }>("/tv/genres")
  return (
    <div>
      <PageHead title="TV Schedule" description="Daily, weekly and monthly view of TVmaze broadcasts in Europe/London time. Select a broadcast to open the programme beside the calendar." />
      <SplitView id="schedule" minHeight={700} open={sel != null} onClose={() => setSel(null)} secondaryTitle="Programme information"
        primary={<ScheduleCalendar genres={genres.data?.items.map((g) => g.genre) ?? []} onSelectProgramme={(id) => setSel(id)} />}
        secondary={sel != null ? <ProgrammeDetail id={sel} /> : <Note>Select a broadcast in the calendar to see the programme here.</Note>} />
      <p className="text-muted-foreground mt-2 text-xs">Source: TVmaze (CC BY-SA 4.0). Dates not yet ingested appear empty; that is not a confirmed absence of broadcasts.</p>
    </div>
  )
}
