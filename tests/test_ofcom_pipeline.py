"""Schema inspection, validation and processing of the five Ofcom datasets (synthetic files with the real schemas)."""
import tracemalloc

import pytest

from services.ofcom.datasets import BY_ID
from services.ofcom.pipeline import ingest
from services.ofcom.s3 import S3Source
from tests.ofcom_support import BUCKET, FILES, FakeS3, csv_bytes, psb_hours_csv, xlsx_bytes


def run(dataset_id: str, data: bytes | None = None, fake: FakeS3 | None = None) -> dict:
    spec = BY_ID[dataset_id]
    fake = fake or FakeS3({spec.key: data if data is not None else FILES[spec.key]})
    from services.ofcom.config import OfcomSettings
    return ingest(spec, S3Source(OfcomSettings(bucket=BUCKET), fake))


def codes(rec: dict, level: str | None = None) -> set[str]:
    return {i["code"] for i in rec["schema"]["issues"] if level in (None, i["level"])}


@pytest.mark.parametrize("dataset_id", sorted(BY_ID))
def test_every_dataset_validates_and_carries_attribution_period_and_provenance(dataset_id):
    rec = run(dataset_id)
    assert rec["status"] in ("valid", "valid_with_warnings") and not codes(rec, "error")
    assert rec["attribution"]["publisher"] == "Ofcom" and rec["attribution"]["is_audience_measurement"] is False
    assert rec["reporting_period"]["first"] <= rec["reporting_period"]["last"] and rec["reporting_period"]["label"]
    assert rec["source"]["fingerprint"] and rec["ingested_at"] and rec["checked_at"]
    assert [c["name"] for c in rec["schema"]["columns"]][:1] and rec["schema"]["rows"] > 0 and rec["sample"]


def test_missing_required_column_is_an_error_and_yields_no_analytics():
    bad = csv_bytes(["Year", "Segment"], [[2024, "Total commercial"]])
    rec = run("commercial-radio", bad)
    assert rec["status"] == "invalid" and "missing_columns" in codes(rec, "error") and rec["analytics"] is None
    assert "Nominal" in rec["schema"]["issues"][0]["message"]


def test_unexpected_columns_warn_but_load():
    data = csv_bytes(["Year", "Segment", "Nominal", "Extra"], [[2024, "Total commercial", 5, "x"]])
    rec = run("commercial-radio", data)
    assert rec["status"] == "valid_with_warnings" and "unexpected_columns" in codes(rec)


def test_empty_invalid_encoding_and_corrupt_workbook_are_reported_not_raised():
    assert "empty_file" in codes(run("commercial-radio", b""), "error")
    assert "invalid_encoding" in codes(run("commercial-radio", b"Year,Segment,Nominal\n2024,\xff\xfe,1\n"), "error")
    assert "invalid_workbook" in codes(run("telecoms", b"not a zip"), "error")


def test_radio_footnote_rows_are_notes_not_data_and_not_type_warnings():
    rec = run("commercial-radio")
    assert "footnote_rows" in codes(rec) and "column_type_mismatch" not in codes(rec)
    assert codes(rec, "warning") <= {"unexpected_row_count"}                  # the synthetic file is simply shorter than the real one
    assert rec["notes"] and "per capita" in rec["notes"][0]
    total = next(s for s in rec["analytics"]["summary"] if s["segment"] == "Total commercial")
    assert (total["value"], total["previous"], total["change"], total["change_pct"]) == (620, 590, 30, 5.1)
    assert rec["analytics"]["reconciliation"] == {"years_checked": 2, "mismatched_years": []}


def test_radio_flags_segments_that_do_not_add_up():
    data = csv_bytes(["Year", "Segment", "Nominal"], [[2024, "Local commercial", 10], [2024, "Total commercial", 99]])
    assert run("commercial-radio", data)["analytics"]["reconciliation"]["mismatched_years"] == [2024]


def test_tv_parses_thousands_separators_price_base_and_never_sums_kpis():
    rec = run("tv-industry")
    a = rec["analytics"]
    pay = next(k for k in a["kpis"] if k["id"] == "pay-tv-revenue")
    assert (pay["year"], pay["value"], pay["previous"], pay["change_pct"], pay["price_base"]) == (2025, 6.2e9, 6.0e9, 3.3, 2025)
    spend = next(f for f in a["facts"] if f["metric"] == "Spend (£)")
    assert spend["price_base"] == 2024                       # read from that row's own source note, not assumed
    hours = next(f for f in a["facts"] if f["metric"] == "Output (hours)")
    assert hours["value"] == 91506 and hours["nominal"] is None and hours["price_base"] is None
    # News exists as both spend and output under one chart: each KPI is selected by metric, so both resolve unambiguously
    assert {"news-programme-spend-multichannel", "news-output-multichannel-hours"} <= {k["id"] for k in a["kpis"]}


def test_psb_hours_aggregates_and_channel_and_genre_views_reconcile():
    rec = run("psb-hours-spend")
    a = rec["analytics"]
    assert a["reconciliation"]["mismatch_count"] == 0 and a["reconciliation"]["groups_checked"] > 0
    assert rec["reporting_period"]["first"] == 2008                           # earliest year in any chart, not just the headline ones
    assert a["unit_basis"] == "inferred" and a["price_basis"] == "unspecified" and "unresolved_template_text" in codes(rec)
    hours = next(k for k in a["kpis"] if k["id"] == "psb-total-hours-of-output")
    assert (hours["year"], hours["value"], hours["previous"]) == (2024, 110, 100)


def test_psb_reconciliation_detects_a_broken_split():
    rows = [["BBC One", 2024, "Total", "All Day", 10, "Hours", "PSB output and spend, by channel", "s"],
            ["Drama", 2024, "Total", "All Day", 99, "Hours", "PSB output and spend, by genre", "s"]]
    data = csv_bytes(["Legend", "Year", "First-run or total", "Time of day", "Value", "Category", "Chart", "Source"], rows)
    assert run("psb-hours-spend", data)["analytics"]["reconciliation"]["mismatch_count"] == 1


def test_psb_spend_xlsx_reads_first_sheet_and_flags_units_as_inferred():
    rec = run("psb-spend-by-source")
    assert rec["schema"]["sheet"] == "in" and rec["analytics"]["unit_basis"] == "inferred" and rec["analytics"]["price_basis"] == "nominal"
    assert rec["analytics"]["kpis"][0]["value"] == 3_100_000


def test_telecoms_wide_sheet_dashes_are_missing_not_zero_and_duplicate_headers_survive():
    rec = run("telecoms")
    a = rec["analytics"]
    assert {"duplicate_headers", "not_published"} <= codes(rec)
    pts = [f for f in a["facts"] if f["title"].startswith("Summary") and "year" in f]
    assert [(f["year"], f["value"]) for f in pts] == [(2024, 14.0), (2025, 14.5)]     # the '-' years are absent, not 0
    cats = {(f["category"], f["value"]) for f in a["facts"] if "category" in f}
    assert cats == {("Landline", 35.0), ("Fixed broadband", 39.0), ("Landline (2)", 12.0)}
    assert a["kpis"][0]["value"] == 14.5 and a["kpis"][0]["change_pct"] == 3.6
    assert rec["reporting_period"]["label"] == "2024–2025" and next(i for i in rec["schema"]["issues"] if i["code"] == "not_published")["count"] == 5


def test_oversized_workbook_is_refused_without_reading_it():
    spec = BY_ID["telecoms"]
    fake = FakeS3({spec.key: b"x" * 2000})
    from services.ofcom.config import OfcomSettings
    from services.ofcom.s3 import OfcomSourceError
    with pytest.raises(OfcomSourceError) as exc:
        ingest(spec, S3Source(OfcomSettings(bucket=BUCKET), fake), max_workbook_bytes=1000)
    assert exc.value.code == "object_too_large" and fake.count("get") == 0


def test_large_csv_is_streamed_in_bounded_chunks_with_bounded_memory():
    """The real file is 73 MB / 308k rows. A ~25 MB synthetic file must be read in buffer-sized chunks, never held whole."""
    data = psb_hours_csv(extra_rows=250_000)
    assert len(data) > 20_000_000
    spec = BY_ID["psb-hours-spend"]
    fake = FakeS3({spec.key: data})
    from services.ofcom.config import OfcomSettings
    tracemalloc.start()
    rec = ingest(spec, S3Source(OfcomSettings(bucket=BUCKET), fake))
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert rec["schema"]["rows"] > 250_000 and rec["status"] in ("valid", "valid_with_warnings")
    assert max(fake.read_sizes) <= 1024 * 1024 + 1                      # never more than the 1 MiB buffer per read
    assert peak < len(data) / 2, f"peak {peak} bytes for a {len(data)} byte file: the file is being buffered"


def test_pipeline_does_not_swallow_s3_failures_into_an_invalid_record():
    from services.ofcom.s3 import OfcomSourceError
    from tests.ofcom_support import ClientError
    fake = FakeS3({})
    fake.fail = ClientError("AccessDenied")
    with pytest.raises(OfcomSourceError) as exc:
        run("telecoms", fake=fake)
    assert exc.value.code == "access_denied" and "AccessDenied" in str(exc.value) and "arn" not in str(exc.value).lower()


def test_xlsx_helper_roundtrip_header_types():
    # guards the fixture itself: openpyxl keeps int year headers, which the telecoms reader must stringify
    from services.ofcom.readers import read_xlsx
    t = read_xlsx(xlsx_bytes(["Title", 2024], [["a", 1]]))
    assert t.header == ["Title", "2024"]
