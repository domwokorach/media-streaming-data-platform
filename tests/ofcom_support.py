"""Ofcom test doubles: an in-memory S3 client and small synthetic files with the same schemas as the real datasets (no network)."""
import io
from datetime import UTC, datetime

from openpyxl import Workbook

from services.ofcom.config import OfcomSettings
from services.ofcom.s3 import S3Source
from services.ofcom.service import OfcomService

BUCKET = "test-ofcom-bucket"


class ClientError(Exception):
    """Same shape as botocore's ClientError, without importing it."""

    def __init__(self, code: str):
        super().__init__(code)
        self.response = {"Error": {"Code": code}}


class FakeBody:
    def __init__(self, data: bytes, log: list):
        self._io, self._log = io.BytesIO(data), log

    def read(self, n: int = -1) -> bytes:
        chunk = self._io.read(n)
        self._log.append(len(chunk))
        return chunk

    def close(self) -> None:
        pass


class FakeS3:
    """head_object / get_object / put_object over a dict. Counts calls so tests can prove what was (not) downloaded."""

    def __init__(self, objects: dict[str, bytes] | None = None):
        self.objects = dict(objects or {})
        self.meta = {k: 1 for k in self.objects}
        self.calls: list[tuple[str, str]] = []
        self.read_sizes: list[int] = []
        self.fail: Exception | None = None

    def set(self, key: str, data: bytes) -> None:
        self.objects[key] = data
        self.meta[key] = self.meta.get(key, 0) + 1

    def _check(self, op: str, bucket: str, key: str) -> None:
        self.calls.append((op, key))
        if self.fail:
            raise self.fail
        assert bucket == BUCKET, f"unexpected bucket {bucket}"

    def head_object(self, Bucket: str, Key: str) -> dict:
        self._check("head", Bucket, Key)
        if Key not in self.objects:
            raise ClientError("404")
        return {"ETag": f'"etag-{Key}-{self.meta[Key]}"', "ContentLength": len(self.objects[Key]),
                "LastModified": datetime(2026, 12, 1, tzinfo=UTC)}

    def get_object(self, Bucket: str, Key: str) -> dict:
        self._check("get", Bucket, Key)
        if Key not in self.objects:
            raise ClientError("NoSuchKey")
        return {"Body": FakeBody(self.objects[Key], self.read_sizes)}

    def put_object(self, Bucket: str, Key: str, Body: bytes, ContentType: str = "") -> dict:
        self._check("put", Bucket, Key)
        self.set(Key, Body)
        return {}

    def list_objects_v2(self, Bucket: str, Prefix: str = "", ContinuationToken: str | None = None) -> dict:
        self._check("list", Bucket, Prefix)
        return {"Contents": [{"Key": k} for k in sorted(self.objects) if k.startswith(Prefix)]}

    def count(self, op: str, key: str | None = None) -> int:
        return sum(1 for o, k in self.calls if o == op and key in (None, k))


def csv_bytes(header: list[str], rows: list[list], bom: bool = True) -> bytes:
    def cell(v):
        s = "" if v is None else str(v)
        return '"' + s.replace('"', '""') + '"' if any(c in s for c in ',"\n') else s
    text = "\n".join(",".join(cell(c) for c in r) for r in [header, *rows]) + "\n"
    return (("﻿" if bom else "") + text).encode()


def xlsx_bytes(header: list, rows: list[list]) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "in"
    ws.append(header)
    for r in rows:
        ws.append(r)
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


RADIO = csv_bytes(["Year", "Segment", "Nominal"], [
    *[[y, s, v] for y, parts in ((2023, (100, 90, 300, 100)), (2024, (110, 95, 310, 105))) for s, v in zip(
        ("Commercial sponsorship", "Local commercial", "National commercial", "Other relevant turnover"), parts)],
    [2023, "Total commercial", 590], [2024, "Total commercial", 620], [None, None, None],
    ["Note: per capita figures are no longer published.", None, None]])

_TV_NOTE_2025 = "Source: Ofcom/broadcasters. Figures are adjusted for CPI at 2025 prices."
_TV_NOTE_2024 = "Source: Ofcom/broadcasters. Note: Figures are adjusted for CPI at 2024 prices."
TV = csv_bytes(["Year", "Metric", "Chart", "Channel type", "Breakdown", "Nominal value", "Value", "Units", "Source notes"], [
    [2024, "Revenues (£)", "Total revenues by type (£)", "", "Pay TV", "5,000,000,000", "6,000,000,000", "£", _TV_NOTE_2025],
    [2025, "Revenues (£)", "Total revenues by type (£)", "", "Pay TV", "6,200,000,000", "6,200,000,000", "£", _TV_NOTE_2025],
    [2024, "Revenues (£)", "Linear vs online (£)", "TV advertising", "Linear TV", "3,000", "3,200", "£", _TV_NOTE_2025],
    [2025, "Revenues (£)", "Linear vs online (£)", "TV advertising", "Linear TV", "2,800", "2,800", "£", _TV_NOTE_2025],
    [2025, "Spend (£)", "Total by genre (multichannel)", "Multichannel", "News", "140", "140", "£", _TV_NOTE_2024],
    [2025, "Output (hours)", "Total by genre (multichannel)", "Multichannel", "News", "", "91,506", "hours", "Source: Ofcom/broadcasters."],
])


def psb_hours_csv(extra_rows: int = 0) -> bytes:
    """Channel and genre views carry the same totals (as in the real file); `extra_rows` pads with duplicate-key rows for streaming tests."""
    src = "Source: Ofcom/broadcasters. Note: Nominal-CPI text."
    rows = []
    for year, hours, spend in ((2023, 100, 1000), (2024, 110, 1200)):
        for chart, legends in (("PSB output and spend, by channel", ("BBC One", "ITV")), ("PSB output and spend, by genre", ("Drama", "News"))):
            for leg in legends:
                for cat, v in (("Hours", hours / 2), ("Spend", spend / 2)):
                    for fr in ("First-run UK originations", "Total"):
                        rows.append([leg, year, fr, "All Day", v, cat, chart, src])
        rows.append(["BBC One", year, "Total", "All Day", 5, "Drama", "PSB hours of output, by genre", src])
        rows.append(["Soap opera", year, "Total", "All Day", 3, "Drama", "PSB hours of output, by sub-genre", src])
    rows.append(["Other", 2008, "First-run UK originations", "All Day", 7, "All PSB channels", "PSB third party spend, by genre", src])
    rows += [["BBC One", 2024, "Total", "Peak", 1, "Drama", "PSB hours of output, by genre", src]] * extra_rows
    return csv_bytes(["Legend", "Year", "First-run or total", "Time of day", "Value", "Category", "Chart", "Source"], rows)


PSB_SPEND = xlsx_bytes(["Year", "Chart title", "Type", "Value Type", "Value", "Source"], [
    [2023, "Overall PSB investment in first-run originations", "Direct (PSB channels)", "Spend", 3_000_000, "Source: Ofcom. Nominal terms."],
    [2024, "Overall PSB investment in first-run originations", "Direct (PSB channels)", "Spend", 3_100_000, "Source: Ofcom. Nominal terms."],
])

TELECOMS = xlsx_bytes(
    ["Title", "Legend", "Breakdown", "Units", 2019, 2020, 2021, 2022, 2023, 2024, 2025, "Landline", "Fixed broadband", "Landline",
     "Sector", "Metric", "Source", "Notes"], [
        ["Summary of UK telecoms revenues: Retail mobile", "Summary of UK telecoms revenues (£bn)", "Retail mobile", "£bn",
         " -   ", " -   ", " -   ", " -   ", " -   ", 14.0, 14.5, None, None, None, "Overview", "Revenue", "Source: Ofcom / operators",
         "Note: CPI adjusted."],
        ["Satisfaction with fixed services", "Satisfaction with fixed services (%)", "Very satisfied", "%",
         None, None, None, None, None, None, None, 35, 39, 12, "Fixed", "Satisfaction", "Source: Ofcom tracker", None],
    ])

FILES = {"tv-industry-revenue-output-spend.csv": TV, "commercial-radio-revenue-spend-stats-calendar.csv": RADIO,
         "psb-hours-spend-for-website.csv": psb_hours_csv(), "psb-spend-by-source.xlsx": PSB_SPEND, "telecoms-data.xlsx": TELECOMS}


def make_ofcom(tmp_path, files: dict | None = None, **kw) -> tuple[OfcomService, FakeS3]:
    fake = FakeS3(FILES if files is None else files)
    settings = OfcomSettings(bucket=BUCKET, cache_dir=str(tmp_path / "ofcom-cache"), **kw)
    return OfcomService(settings, S3Source(settings, fake)), fake


# -- Barb ------------------------------------------------------------------------------------------------------------------
BARB_KEY = "barb/raw/Weekly-Viewing-Summary-Report.csv"


def barb_csv(scale: float = 1.0, title: str = "Total Four Screen Viewing (As Viewed)", universe_k: int = 1000, group: str = "Four Week",
             units: tuple[str, ...] = ("000s", "%", "%", "MM:SS"), skew_share: bool = False) -> bytes:
    """A TEST FIXTURE in the layout of Barb's export, internally consistent (reach % = reach / universe, share = minutes / Total TV minutes).
    The numbers are invented for tests and are not Barb figures."""
    total = 200 * 60
    chans = [("BBC1", 500, 40), ("BBC2", 300, 12), ("BBC Total", 640, 60), ("ITV (inc +1 and HD)", 450, 28), ("ITV Total", 560, 40),
             ("Channel 4 Total", 520, 20), ("Channel 5 Total", 400, 12)]
    out = ['"","%s","","","",' % title, '"","","","Universe: UK TV & Broadband Households",', f'"Channel","{group} Reach","","{group} Share","Average Daily Minutes",',
           '"   ","%s","%s","%s","%s",' % units, f'"Reporting Universe","{universe_k:,}","","",=""']
    secs_total = int(total * scale)
    out.append(f'"Total TV","{int(universe_k * .9):,}","90.00","100.00",="{secs_total // 60}:{secs_total % 60:02d}"')
    for name, reach, minutes in chans:
        reach = int(reach * scale)
        secs = int(minutes * 60 * scale)
        share = (secs / secs_total * 100) * (1.5 if skew_share else 1)
        out.append(f'"{name}","{reach:,}","{reach / universe_k * 100:.2f}","{share:.2f}",="{secs // 60}:{secs % 60:02d}"')
    return ("\r\n".join(out)).encode()
