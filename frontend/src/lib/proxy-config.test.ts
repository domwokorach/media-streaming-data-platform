import { describe, expect, it } from "vitest"
import { apiProxy, parseOrigin } from "../../proxy-config"

describe("apiProxy", () => {
  it("targets the local backend by default", () => {
    expect(apiProxy(undefined)).toEqual({ "/api": "http://127.0.0.1:8051" })
  })
  it("accepts only a bare https origin", () => {
    expect(parseOrigin("https://example.vercel.app")).toBe("https://example.vercel.app")
    for (const bad of ["http://example.com", "https://u:p@example.com", "https://example.com/api", "https://example.com/?x=1"]) {
      expect(() => parseOrigin(bad)).toThrow()
    }
  })
  it("blocks writes to the production origin", () => {
    const cfg = apiProxy("https://example.vercel.app")["/api"] as { bypass: (req: object, res: object) => unknown }
    const res = { statusCode: 0, headers: {} as Record<string, string>, body: "", setHeader(k: string, v: string) { this.headers[k] = v }, end(b: string) { this.body = b } }
    expect(cfg.bypass({ method: "GET" }, res)).toBeUndefined()
    expect(cfg.bypass({ method: "POST" }, res)).toBe(false)
    expect(res.statusCode).toBe(405)
    expect(res.body).toContain("Read-only")
  })
})
