import { Card } from "@/components/ui/card"
import { PageHead } from "@/components/states"

const REPO = "https://github.com/domwokorach/media-streaming-data-platform"
const SECTIONS: { title: string; links: [string, string, boolean?][] }[] = [
  { title: "API", links: [["Swagger UI", "/docs", true], ["ReDoc", "/redoc", true], ["OpenAPI document (JSON)", "/openapi.json", true]] },
  { title: "Project", links: [["Source code and README", REPO, true], ["TVmaze integration and coverage", `${REPO}/blob/master/docs/TVMAZE.md`, true], ["Frontend", `${REPO}/blob/master/docs/FRONTEND.md`, true], ["Architecture", `${REPO}/blob/master/ARCHITECTURE.md`, true]] },
  { title: "Data sources and licences", links: [["TVmaze (CC BY-SA 4.0)", "https://www.tvmaze.com/api", true], ["Office for National Statistics (OGL v3.0)", "https://www.ons.gov.uk/", true], ["Ofcom Media Nations / Barb", "https://www.ofcom.org.uk/media-use-and-attitudes/media-habits-adults/media-nations-2026", true], ["YouTube Data API", "https://developers.google.com/youtube/v3", true], ["Brandfetch logos", "https://docs.brandfetch.com/logo-api/overview", true]] },
]
export default function Docs() {
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-5">
      <PageHead title="Documentation" description="API reference, project documentation and the licences of every data source." />
      <div className="grid grid-cols-[repeat(auto-fill,minmax(min(100%,320px),1fr))] gap-3">
        {SECTIONS.map((s) => (
          <Card key={s.title} className="min-w-0 p-4"><h3 className="mb-2 font-semibold">{s.title}</h3>
            <ul className="grid gap-1.5 text-sm">{s.links.map(([label, href, ext]) => <li key={href}><a className="text-primary break-words underline-offset-2 hover:underline" href={href} {...(ext ? { target: "_blank", rel: "noopener noreferrer" } : {})}>{label}<span className="sr-only"> (opens in a new tab)</span></a></li>)}</ul></Card>))}
      </div>
    </div>
  )
}
