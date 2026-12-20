import type { ProxyOptions } from "vite"

const LOCAL_DEFAULT = "http://127.0.0.1:8051"
const SAFE = new Set(["GET", "HEAD", "OPTIONS"])

/** Accept only a bare https origin: no credentials, path, query or fragment. */
export function parseOrigin(raw: string): string {
  const u = new URL(raw)
  if (u.protocol !== "https:") throw new Error("PROD_API_ORIGIN must use https")
  if (u.username || u.password) throw new Error("PROD_API_ORIGIN must not contain credentials")
  if (u.pathname !== "/" || u.search || u.hash) throw new Error("PROD_API_ORIGIN must be an origin only")
  return u.origin
}

/**
 * Dev-server proxy for /api. With `prodOrigin` set the frontend reads live production data, but nothing can be written to it:
 * non-GET requests never leave the dev server and cookies and API keys are dropped, so a local session cannot mutate or
 * authenticate against production.
 */
export function apiProxy(prodOrigin?: string, localOrigin: string = LOCAL_DEFAULT): Record<string, string | ProxyOptions> {
  if (!prodOrigin) return { "/api": localOrigin }
  const target = parseOrigin(prodOrigin)
  return {
    "/api": {
      target,
      changeOrigin: true,
      secure: true,
      configure: (proxy) => {
        proxy.on("proxyReq", (req) => {
          for (const h of ["cookie", "authorization", "x-api-key"]) req.removeHeader(h)
        })
      },
      bypass: (req, res) => {
        if (SAFE.has(req.method ?? "GET")) return undefined
        res!.statusCode = 405
        res!.setHeader("Allow", "GET, HEAD, OPTIONS")
        res!.end(JSON.stringify({ detail: "Read-only production connection: writes are disabled in local development." }))
        return false
      },
    },
  }
}
