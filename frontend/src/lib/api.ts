import { useEffect, useRef, useState } from "react"

/** Only same-origin, relative /api paths are ever requested; no secret or key is read or sent from this bundle. */
const BASE = "/api/v1"
/** Paths already starting with /api/ (the audience routes) are used as given; everything else is under /api/v1. */
const url = (path: string) => (path.startsWith("/api/") ? path : BASE + path)
const TTL_MS = 30_000

export class ApiError extends Error {
  status: number
  constructor(message: string, status: number) {
    super(message)
    this.status = status
  }
}

type Entry = { at: number; value: unknown }
const cache = new Map<string, Entry>()
const inflight = new Map<string, Promise<unknown>>()

export function qs(params: Record<string, string | number | boolean | null | undefined>): string {
  const p = new URLSearchParams()
  for (const [k, v] of Object.entries(params)) if (v !== "" && v != null && v !== false) p.set(k, String(v))
  const s = p.toString()
  return s ? `?${s}` : ""
}

async function request<T>(path: string, signal?: AbortSignal): Promise<T> {
  const res = await fetch(url(path), { headers: { Accept: "application/json" }, signal })
  if (!res.ok) {
    let detail = res.statusText
    try {
      const j = await res.json()
      detail = Array.isArray(j.detail) ? j.detail.map((d: { msg: string }) => d.msg).join("; ") : (j.detail ?? detail)
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(`${res.status}: ${detail}`, res.status)
  }
  return (await res.json()) as T
}

/**
 * GET with a short-lived cache and de-duplication of concurrent identical requests. Callers pass an AbortSignal; aborting only
 * detaches that caller (a shared in-flight request keeps running for the others and still fills the cache).
 */
export function get<T>(path: string, opts: { signal?: AbortSignal; fresh?: boolean } = {}): Promise<T> {
  const hit = cache.get(path)
  if (!opts.fresh && hit && Date.now() - hit.at < TTL_MS) return Promise.resolve(hit.value as T)
  let p = inflight.get(path) as Promise<T> | undefined
  if (!p) {
    p = request<T>(path).then((v) => {
      cache.set(path, { at: Date.now(), value: v })
      return v
    })
    inflight.set(path, p)
    p.finally(() => inflight.delete(path)).catch(() => undefined)
  }
  const signal = opts.signal
  if (!signal) return p
  return new Promise<T>((resolve, reject) => {
    if (signal.aborted) return reject(new DOMException("Aborted", "AbortError"))
    signal.addEventListener("abort", () => reject(new DOMException("Aborted", "AbortError")), { once: true })
    p.then(resolve, reject)
  })
}

export function clearApiCache(): void {
  cache.clear()
}

export type ApiState<T> = { data: T | null; error: ApiError | Error | null; loading: boolean; reload: () => void }

/** Fetches `path` (null = skip), cancels the previous request when the path changes or the component unmounts. */
export function useApi<T>(path: string | null): ApiState<T> {
  const [state, setState] = useState<{ data: T | null; error: Error | null; loading: boolean }>({ data: null, error: null, loading: path != null })
  const [tick, setTick] = useState(0)
  const first = useRef(true)
  useEffect(() => {          // header refresh button / auto-refresh: drop the cache and reload every mounted request
    const on = () => { clearApiCache(); setTick((t) => t + 1) }
    window.addEventListener("msdp-refresh", on)
    return () => window.removeEventListener("msdp-refresh", on)
  }, [])
  useEffect(() => {
    if (path == null) return
    const ctl = new AbortController()
    setState((s) => ({ data: s.data, error: null, loading: true }))
    get<T>(path, { signal: ctl.signal, fresh: !first.current && tick > 0 }).then(
      (data) => setState({ data, error: null, loading: false }),
      (error: Error) => {
        if (error.name !== "AbortError") setState((s) => ({ data: s.data, error, loading: false }))
      },
    )
    first.current = false
    return () => ctl.abort()
  }, [path, tick])
  return { ...state, reload: () => setTick((t) => t + 1) }
}
