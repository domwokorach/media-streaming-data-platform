import { useEffect, useState } from "react"

export interface Route { id: string; args: string[] }
const parse = (): Route => {
  const parts = (location.hash.replace(/^#\//, "") || "overview").split("/")
  return { id: parts[0] || "overview", args: parts.slice(1).map(decodeURIComponent) }
}
export function useRoute(): Route {
  const [r, setR] = useState<Route>(parse)
  useEffect(() => {
    const on = () => { setR(parse()); window.scrollTo(0, 0) }
    window.addEventListener("hashchange", on)
    return () => window.removeEventListener("hashchange", on)
  }, [])
  return r
}
export const go = (route: string) => { location.hash = `#/${route}` }
