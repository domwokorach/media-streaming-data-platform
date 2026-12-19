import { MonitorIcon, MoonIcon, SunIcon } from "lucide-react"
import { useEffect, useState } from "react"
import { useTheme, type ThemeMode } from "@/app/theme"
import { PageHead } from "@/components/states"
import { Button } from "@/components/ui/button"
import { Card } from "@/components/ui/card"

const TOKENS = ["--background", "--surface", "--surface-2", "--primary", "--text", "--text-2", "--border", "--success", "--warning", "--error", "--info", "--c1", "--c2", "--c3", "--c4", "--c5", "--c6"]
const MODES: [ThemeMode, string, typeof SunIcon][] = [["system", "System", MonitorIcon], ["light", "Light", SunIcon], ["dark", "Dark", MoonIcon]]

export default function Theme() {
  const { mode, set, resolved } = useTheme()
  const [vals, setVals] = useState<Record<string, string>>({})
  useEffect(() => { const cs = getComputedStyle(document.documentElement); setVals(Object.fromEntries(TOKENS.map((t) => [t, cs.getPropertyValue(t).trim()]))) }, [resolved])
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-5">
      <PageHead title="Theme Preferences" description="The theme is remembered on this device. System follows your operating system." />
      <div role="radiogroup" aria-label="Theme" className="flex flex-wrap gap-2">
        {MODES.map(([m, label, Icon]) => <Button key={m} role="radio" aria-checked={mode === m} variant={mode === m ? "default" : "outline"} onClick={() => set(m)}><Icon aria-hidden="true" />{label}</Button>)}
      </div>
      <h3 className="text-lg font-semibold">Design tokens</h3>
      <p className="text-muted-foreground text-sm">Components use these semantic tokens; the values are live for the current theme ({resolved}).</p>
      <div className="grid grid-cols-[repeat(auto-fill,minmax(min(100%,180px),1fr))] gap-3">
        {TOKENS.map((t) => <Card key={t} className="min-w-0 gap-2 p-3"><span className="h-8 w-full rounded-md border" style={{ background: `var(${t})` }} aria-hidden="true" /><code className="text-xs break-all">{t}</code><span className="text-muted-foreground text-xs">{vals[t]}</span></Card>)}
      </div>
    </div>
  )
}
