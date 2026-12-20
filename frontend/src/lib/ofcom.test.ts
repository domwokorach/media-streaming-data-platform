import { describe, expect, it } from "vitest"
import { formatValue, freshnessLabel, wide } from "./ofcom"

describe("formatValue", () => {
  it("reads each published unit correctly", () => {
    expect(formatValue(6_200_000_000, "£")).toBe("£6.2bn")
    expect(formatValue(2_914_000, "£000")).toBe("£2.9bn")        // £000: thousands, so 2.9m thousand = £2.9bn
    expect(formatValue(674, "£m")).toBe("£674m")
    expect(formatValue(14.9, "£bn")).toBe("£14.9bn")
    expect(formatValue(31_445, "hours")).toBe("31.4k h")
    expect(formatValue(35, "%")).toBe("35%"); expect(formatValue(35.55, "%")).toBe("35.6%")
    expect(formatValue(41.7, "GB")).toBe("41.7 GB")
  })
  it("never turns a missing value into a number", () => {
    expect(formatValue(null, "£")).toBe("N/A"); expect(formatValue(undefined, "hours")).toBe("N/A")
  })
})

describe("wide", () => {
  it("keeps gaps as null (no interpolation) and limits to the largest series", () => {
    const { rows, keys } = wide([
      { name: "a", points: [{ year: 2023, value: 5 }, { year: 2025, value: 9 }] },
      { name: "b", points: [{ year: 2024, value: 1 }] },
      { name: "c", points: [{ year: 2024, value: 100 }] },
    ], "name", 2)
    expect(keys.map((k) => k.label)).toEqual(["c", "a"])
    expect(rows).toEqual([{ year: "2023", s0: null, s1: 5 }, { year: "2024", s0: 100, s1: null }, { year: "2025", s0: null, s1: 9 }])
  })
})

describe("freshnessLabel", () => {
  const base = { ingested_at: null, checked_at: null, age_seconds: null, checked_age_seconds: null, source_last_modified: null, latest_year: 2025 }
  it("says stale and why, never silently current", () => {
    expect(freshnessLabel({ ...base, state: "stale", error: "access_denied" }).text).toContain("access_denied")
    expect(freshnessLabel({ ...base, state: "current", error: null }).tone).toBe("success-light")
    expect(freshnessLabel({ ...base, state: "unavailable", error: null }).text).toBe("No data")
  })
})
