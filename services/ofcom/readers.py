"""Forward-only table readers. CSV is streamed row by row; Excel workbooks (small) are read in openpyxl's read-only mode."""
import csv
import io
from collections.abc import Iterator
from dataclasses import dataclass

from .schema import dedupe_header


class SchemaError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


@dataclass
class Table:
    header: list[str]
    rows: Iterator[list]
    duplicate_headers: list[str]
    sheet: str | None = None
    extra_sheets: int = 0


def read_csv(stream) -> Table:
    """`stream` is a binary file-like object. Never loads more than the buffer plus one row; a bad encoding raises SchemaError."""
    text = io.TextIOWrapper(stream, encoding="utf-8-sig", newline="")
    reader = csv.reader(text)

    def rows() -> Iterator[list]:
        try:
            yield from reader
        except UnicodeDecodeError:
            raise SchemaError("invalid_encoding", "The file is not valid UTF-8") from None
        except csv.Error as exc:
            raise SchemaError("invalid_csv", f"The file is not valid CSV ({exc})") from None

    it = rows()
    first = next(it, None)
    if first is None:
        raise SchemaError("empty_file", "The file has no header row")
    header, dupes = dedupe_header(first)
    return Table(header, it, dupes)


def read_xlsx(data: bytes, max_rows: int = 200_000) -> Table:
    try:
        from openpyxl import load_workbook
    except ImportError:
        raise SchemaError("openpyxl_missing", "openpyxl is not installed") from None
    try:
        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception:
        raise SchemaError("invalid_workbook", "The file is not a readable .xlsx workbook") from None
    ws = wb.worksheets[0]
    it = ws.iter_rows(values_only=True)
    first = next(it, None)
    if first is None:
        raise SchemaError("empty_file", "The first worksheet is empty")
    header, dupes = dedupe_header(first)

    def rows() -> Iterator[list]:
        for n, row in enumerate(it):
            if n >= max_rows:
                raise SchemaError("too_many_rows", f"The worksheet has more than {max_rows} rows")
            if any(cell is not None and str(cell).strip() for cell in row):
                yield list(row)
        wb.close()

    return Table(header, rows(), dupes, sheet=ws.title, extra_sheets=len(wb.worksheets) - 1)
