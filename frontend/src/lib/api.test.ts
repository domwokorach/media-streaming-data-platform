import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { ApiError, clearApiCache, get, qs } from "./api"

const ok = (body: unknown) => Promise.resolve(new Response(JSON.stringify(body), { status: 200 }))
beforeEach(() => { clearApiCache(); vi.restoreAllMocks() })
afterEach(() => vi.unstubAllGlobals())

describe("api client", () => {
  it("builds query strings without empty values", () => {
    expect(qs({ a: 1, b: "", c: null, d: undefined, e: false, f: "x y" })).toBe("?a=1&f=x+y")
    expect(qs({})).toBe("")
  })
  it("only requests same-origin /api/v1 paths and caches repeated reads", async () => {
    const f = vi.fn(() => ok({ n: 1 })); vi.stubGlobal("fetch", f)
    await get("/status"); await get("/status")
    expect(f).toHaveBeenCalledTimes(1)
    expect(f.mock.calls[0][0]).toBe("/api/v1/status")
    expect((f.mock.calls[0][1] as RequestInit).headers).toEqual({ Accept: "application/json" })     // no credentials or keys are ever attached
  })
  it("de-duplicates concurrent identical requests", async () => {
    const f = vi.fn(() => ok({ n: 1 })); vi.stubGlobal("fetch", f)
    await Promise.all([get("/a"), get("/a"), get("/a")])
    expect(f).toHaveBeenCalledTimes(1)
  })
  it("aborting detaches the caller without failing the shared request", async () => {
    let resolve!: (r: Response) => void
    vi.stubGlobal("fetch", vi.fn(() => new Promise<Response>((r) => { resolve = r })))
    const ctl = new AbortController()
    const first = get("/slow", { signal: ctl.signal }); const second = get("/slow")
    ctl.abort()
    await expect(first).rejects.toMatchObject({ name: "AbortError" })
    resolve(new Response(JSON.stringify({ done: true }), { status: 200 }))
    await expect(second).resolves.toEqual({ done: true })
  })
  it("surfaces FastAPI error details with the status", async () => {
    vi.stubGlobal("fetch", vi.fn(() => Promise.resolve(new Response(JSON.stringify({ detail: [{ msg: "bad date" }, { msg: "bad id" }] }), { status: 422 }))))
    const err = await get("/x").catch((e: ApiError) => e)
    expect(err).toBeInstanceOf(ApiError)
    expect(err).toMatchObject({ status: 422, message: "422: bad date; bad id" })
  })
  it("does not cache failures", async () => {
    const f = vi.fn().mockResolvedValueOnce(new Response("{}", { status: 500, statusText: "boom" })).mockImplementation(() => ok({ n: 2 }))
    vi.stubGlobal("fetch", f)
    await expect(get("/flaky")).rejects.toThrow("500")
    await expect(get("/flaky")).resolves.toEqual({ n: 2 })
  })
})
