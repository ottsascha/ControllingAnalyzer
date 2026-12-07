import csv
from pathlib import Path

from ..models import ImportResult
from ..validation import ImportValidationError
from .tabular import read_table


def import_csv(path: str | Path, *, year: int | None = None,
               column_years: dict[int, int] | None = None) -> ImportResult:
    """Import semicolon/UTF-8 CSV with 1-based column-year overrides."""
    try:
        with Path(path).open(encoding="utf-8-sig", newline="") as file:
            return read_table(
                csv.reader(file, delimiter=";", strict=True),
                year=year, column_years=column_years,
            )
    except UnicodeDecodeError as exc:
        raise ImportValidationError("Datei ist nicht als UTF-8 lesbar.") from exc
    except csv.Error as exc:
        raise ImportValidationError("CSV-Struktur ist ungültig.") from exc
