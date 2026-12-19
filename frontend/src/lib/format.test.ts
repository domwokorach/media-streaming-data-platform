import { describe, expect, it } from "vitest"
import { ago, compact, csvCell, fmt, londonYmd, pct, toCsv } from "./format"

describe("format", () => {
  it("shows N/A for missing numbers, never zero", () => {
    expect(fmt(null)).toBe("N/A"); expect(fmt(undefined)).toBe("N/A"); expect(fmt(NaN)).toBe("N/A"); expect(compact(null)).toBe("N/A"); expect(pct(null)).toBe("N/A")
    expect(fmt(0)).toBe("0"); expect(fmt(1234.56, 1)).toBe("1,234.6"); expect(pct(5)).toBe("+5%")
  })
  it("neutralises spreadsheet formulas and quotes CSV safely", () => {
    expect(csvCell("=HYPERLINK(\"x\")")).toBe("\"'=HYPERLINK(\"\"x\"\")\"")
    expect(csvCell("+1")).toBe("'+1"); expect(csvCell("a,b")).toBe("\"a,b\""); expect(csvCell(null)).toBe("")
    expect(toCsv([{ a: 1, b: "x\ny" }], ["a", "b"])).toBe("a,b\n1,\"x\ny\"\n")
  })
  it("uses Europe/London for calendar dates, including across the clock change", () => {
    expect(londonYmd(new Date("2026-06-30T23:30:00Z"))).toBe("2026-07-01")       // 00:30 BST on 1 July
    expect(londonYmd(new Date("2026-12-31T23:30:00Z"))).toBe("2026-12-31")       // GMT
  })
  it("describes data age", () => {
    expect(ago(null)).toBe("never"); expect(ago(30)).toBe("30s ago"); expect(ago(600)).toBe("10 min ago"); expect(ago(7200)).toBe("2 h ago")
  })
})
