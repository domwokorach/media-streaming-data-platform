"""Data adapters for the dashboard.

Every number the dashboard shows is a ``Measurement`` that states where it came from.
Adapters return ``unavailable`` measurements rather than guessing, so pages never show
invented figures.
"""

from dataclasses import dataclass
from typing import Literal

Kind = Literal["measured", "target", "estimate", "unavailable"]


@dataclass(frozen=True)
class Measurement:
    label: str
    value: float | int | str | None
    kind: Kind = "measured"
    unit: str = ""
    source: str = ""
    note: str = ""
    synthetic: bool = False

    @property
    def available(self) -> bool:
        return self.kind != "unavailable" and self.value is not None

    def display(self) -> str:
        if not self.available:
            return "—"  # the card's badge says "Not available" and why
        value = self.value
        if isinstance(value, float):
            text = f"{value:,.2f}".rstrip("0").rstrip(".") if value % 1 else f"{value:,.0f}"
        elif isinstance(value, int):
            text = f"{value:,}"
        else:
            text = str(value)
        return f"{text} {self.unit}".strip() if self.unit not in ("%",) else f"{text}%"


def unavailable(label: str, reason: str, source: str = "") -> Measurement:
    return Measurement(label, None, "unavailable", source=source, note=reason)
