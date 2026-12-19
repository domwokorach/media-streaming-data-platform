import { useCallback, useEffect, useState } from "react"

export type ThemeMode = "system" | "light" | "dark"
const KEY = "theme-mode"          // same key the vanilla dashboard and theme-init.js use

export function readMode(): ThemeMode {
  try { const v = localStorage.getItem(KEY); return v === "light" || v === "dark" || v === "system" ? v : "system" } catch { return "system" }
}
export function applyMode(mode: ThemeMode): void {
  const dark = mode === "dark" || (mode === "system" && !matchMedia("(prefers-color-scheme: light)").matches)
  document.documentElement.dataset.theme = dark ? "dark" : "light"
  document.documentElement.dataset.themeMode = mode
  window.dispatchEvent(new Event("themechange"))
}
export function useTheme() {
  const [mode, setMode] = useState<ThemeMode>(readMode)
  const set = useCallback((m: ThemeMode) => { try { localStorage.setItem(KEY, m) } catch { /* storage blocked */ } setMode(m); applyMode(m) }, [])
  useEffect(() => {
    const mq = matchMedia("(prefers-color-scheme: light)")
    const on = () => { if (readMode() === "system") applyMode("system") }
    mq.addEventListener("change", on)
    return () => mq.removeEventListener("change", on)
  }, [])
  return { mode, set, resolved: (document.documentElement.dataset.theme === "dark" ? "dark" : "light") as "light" | "dark" }
}
