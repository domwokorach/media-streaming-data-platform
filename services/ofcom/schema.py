"""Schema inspection: header validation plus a streaming per-column profile (constant memory)."""
import re
from collections import Counter
from dataclasses import dataclass, field

from .datasets import DatasetSpec

_MISSING = {"", "-", "–", "—", "n/a", "na", "none", "null"}
MAX_DISTINCT = 25
YEAR = re.compile(r"^(19|20)\d{2}$")


def clean(value) -> str:
    """Cell text with the BOM, non-breaking spaces and surrounding whitespace removed."""
    return "" if value is None else str(value).replace("﻿", "").replace("\xa0", " ").strip()


def parse_number(value) -> float | None:
    """'1,234' -> 1234.0. Blank and placeholder dashes -> None. Anything else non-numeric raises ValueError."""
    if isinstance(value, bool):
        raise ValueError("boolean")
    if isinstance(value, (int, float)):
        return float(value)
    text = clean(value)
    if text.lower() in _MISSING:
        return None
    return float(text.replace(",", ""))


def classify(value) -> str:
    text = clean(value)
    if text.lower() in _MISSING:
        return "empty"
    if re.fullmatch(r"-?\d+", text):
        return "int"
    try:
        float(text.replace(",", ""))
        return "number"
    except ValueError:
        return "text"


@dataclass
class Issue:
    level: str                    # error | warning | info
    code: str
    message: str
    count: int = 1
    examples: list[str] = field(default_factory=list)

    def out(self) -> dict:
        return {"level": self.level, "code": self.code, "message": self.message, "count": self.count, "examples": self.examples}


class Issues:
    def __init__(self):
        self._items: dict[str, Issue] = {}

    def add(self, level: str, code: str, message: str, example: str | None = None, count: int = 1) -> None:
        item = self._items.get(code)
        if item is None:
            item = self._items[code] = Issue(level, code, message, 0)
        item.count += count
        if example and len(item.examples) < 3:
            item.examples.append(example[:160])

    def has_errors(self) -> bool:
        return any(i.level == "error" for i in self._items.values())

    def count(self, code: str) -> int:
        return self._items[code].count if code in self._items else 0

    def out(self) -> list[dict]:
        order = {"error": 0, "warning": 1, "info": 2}
        return [i.out() for i in sorted(self._items.values(), key=lambda i: (order[i.level], i.code))]


@dataclass
class _Col:
    kinds: Counter = field(default_factory=Counter)
    distinct: set = field(default_factory=set)
    overflow: bool = False
    low: float | None = None
    high: float | None = None


class Profiler:
    """Accumulates observed types, nulls, distinct values (capped) and numeric range for every column."""

    def __init__(self, header: list[str]):
        self.header = header
        self.cols = [_Col() for _ in header]
        self.rows = 0

    def add(self, row) -> None:
        self.rows += 1
        for i, col in enumerate(self.cols):
            value = row[i] if i < len(row) else None
            kind = classify(value)
            col.kinds[kind] += 1
            if kind == "empty":
                continue
            if kind in ("int", "number"):
                n = float(clean(value).replace(",", ""))
                col.low = n if col.low is None else min(col.low, n)
                col.high = n if col.high is None else max(col.high, n)
            if not col.overflow:
                col.distinct.add(clean(value)[:60])
                if len(col.distinct) > MAX_DISTINCT:
                    col.overflow = True
                    col.distinct.clear()

    def report(self, spec: DatasetSpec, issues: Issues, tolerated: int = 0) -> list[dict]:
        """`tolerated` = text cells already explained by the processor (footnote rows), so they are not also a type warning."""
        declared = {c.name: c for c in spec.columns}
        out = []
        for name, col in zip(self.header, self.cols):
            nulls = col.kinds.get("empty", 0)
            observed = {k: v for k, v in col.kinds.items() if k != "empty"}
            want = declared.get(name)
            unexplained = observed.get("text", 0) - tolerated
            if want and want.kind in ("int", "number") and unexplained > 0:
                issues.add("warning", "column_type_mismatch",
                           f"{name} is declared {want.kind} but {unexplained} rows hold text", count=unexplained)
            out.append({"name": name, "declared": want.kind if want else None, "observed": observed, "nulls": nulls,
                        "null_pct": round(100 * nulls / self.rows, 1) if self.rows else None,
                        "distinct": None if col.overflow else len(col.distinct), "distinct_capped": col.overflow,
                        "examples": sorted(col.distinct)[:5] if not col.overflow else [],
                        "min": col.low, "max": col.high})
        return out


def dedupe_header(raw) -> tuple[list[str], list[str]]:
    """Cleaned header with repeated names suffixed ('Landline', 'Landline (2)'); also returns the names that repeated."""
    seen: Counter = Counter()
    header, dupes = [], []
    for cell in raw:
        name = clean(cell)
        seen[name] += 1
        if seen[name] > 1:
            dupes.append(name)
            name = f"{name} ({seen[name]})"
        header.append(name)
    return header, dupes


def validate_header(spec: DatasetSpec, header: list[str], issues: Issues) -> None:
    present = set(header)
    missing = [c for c in spec.required if c not in present]
    if missing:
        issues.add("error", "missing_columns", f"Required columns missing: {', '.join(missing)}", example=", ".join(missing))
    if spec.id == "telecoms":
        years = [h for h in header if YEAR.match(h)]
        if len(years) < 5:
            issues.add("error", "missing_year_columns", f"Expected year columns (2007, 2008, ...); found {len(years)}")
        return
    extra = [h for h in header if h not in {c.name for c in spec.columns}]
    if extra:
        issues.add("warning", "unexpected_columns", f"Columns not in the expected schema: {', '.join(extra)}", example=", ".join(extra))
