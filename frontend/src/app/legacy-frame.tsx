import { useEffect, useRef, useState } from "react"

/** Hosts a page that has not been migrated to React yet (the original view, chrome hidden via ?embed=1) inside the new shell.
 *  Same-origin only; the frame sizes itself to its content so the shell, not the frame, scrolls. */
export function LegacyFrame({ route, title }: { route: string; title: string }) {
  const ref = useRef<HTMLIFrameElement>(null)
  const [height, setHeight] = useState(640)
  useEffect(() => {
    const t = setInterval(() => {
      try { const d = ref.current?.contentDocument; if (d?.body) setHeight(Math.max(480, d.documentElement.scrollHeight)) } catch { /* cross-origin: keep size */ }
    }, 400)
    const sync = () => { try { const d = ref.current?.contentDocument; if (d) d.documentElement.dataset.theme = document.documentElement.dataset.theme ?? "light" } catch { /* ignore */ } }
    window.addEventListener("themechange", sync)
    return () => { clearInterval(t); window.removeEventListener("themechange", sync) }
  }, [route])
  return <iframe ref={ref} key={route} title={title} src={`/?legacy=1&embed=1#/${route}`} style={{ height }} className="block w-full border-0" onLoad={() => window.dispatchEvent(new Event("themechange"))} />
}
