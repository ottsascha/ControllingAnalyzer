import csv
from io import StringIO
from itertools import islice
from pathlib import Path

from ..models import ImportResult
from ..validation import ImportValidationError
from .sap_compact import compact_header, compact_rows, is_compact_header
from .tabular import read_table


def _unpack_compact_rows(reader):
    for row in reader:
        if len(row) != 1 or not row[0].strip():
            yield row
            continue
        inner = list(csv.reader(StringIO(row[0], newline=""), strict=True))
        if len(inner) != 1:
            raise ImportValidationError("Ein SAP-CSV-Feld enthält mehrere Datensätze.")
        yield inner[0]


def import_csv(path: str | Path, *, year: int | None = None,
               column_years: dict[int, int] | None = None) -> ImportResult:
    """Import prepared semicolon CSV or the comma-delimited SAP export."""
    try:
        with Path(path).open(encoding="utf-8-sig", newline="") as file:
            sap_reader = csv.reader(file, delimiter=",", strict=True)
            try:
                prefix = [[value.strip() for value in row] for row in islice(sap_reader, 5)]
            except csv.Error:
                prefix = []  # A quoted semicolon CSV can be invalid with comma as separator.
            if len(prefix) == 5 and is_compact_header(prefix[4], prefix[1:4]):
                header = compact_header(prefix[4], prefix[1:4], 5)
                return read_table(
                    compact_rows(_unpack_compact_rows(sap_reader), header, 5),
                    year=year, column_years=column_years, header_row=5,
                )
            file.seek(0)
            return read_table(
                csv.reader(file, delimiter=";", strict=True),
                year=year, column_years=column_years,
            )
    except UnicodeDecodeError as exc:
        raise ImportValidationError("Datei ist nicht als UTF-8 lesbar.") from exc
    except csv.Error as exc:
        raise ImportValidationError("CSV-Struktur ist ungültig.") from exc
