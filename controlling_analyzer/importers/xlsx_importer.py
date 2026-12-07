from datetime import date, datetime, time
from decimal import Decimal
from pathlib import Path
from zipfile import BadZipFile
from xml.etree.ElementTree import ParseError

from ..models import ImportResult
from ..validation import ImportValidationError
from .tabular import REQUIRED, OPTIONAL, read_table


def _header_value(cell):
    value = cell.value
    if value is None:
        return ""
    if cell.data_type in {"f", "e"}:
        raise ImportValidationError("Formel oder Excel-Fehler in der Kopfzeile.")
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, date) and value.day == 1:
        if not isinstance(value, datetime) or value.time() == time():
            return f"{value.year:04d}-{value.month:02d}"
    raise ImportValidationError("Nicht unterstütztes Format in der Kopfzeile.")


def _cell_value(cell, *, metadata: bool, row: int, column: int):
    value = cell.value
    if value is None:
        return ""
    location = f"Zeile {row}, Spalte {column}"
    if cell.data_type in {"f", "e"}:
        raise ImportValidationError(f"{location}: Formel oder Excel-Fehler; Werteexport erforderlich.")
    if isinstance(value, str):
        return value
    if type(value) not in {int, float}:
        raise ImportValidationError(f"{location}: Nicht unterstützter Excel-Zelltyp.")
    d = Decimal(str(value))
    if not d.is_finite():
        raise ImportValidationError(f"{location}: Ungültiger Zahlenwert.")
    if metadata:
        if d != d.to_integral_value() or abs(d) >= 10**15:
            raise ImportValidationError(f"{location}: Numerische Kennung nicht eindeutig; Textformat erforderlich.")
        return str(int(d))
    return format(d, "f").replace(".", ",")


def _headers(ws):
    # Do not rely on possibly incorrect worksheet dimension metadata.
    ws.reset_dimensions()
    for row_number, cells in enumerate(ws.iter_rows(max_row=50), 1):
        labels = {c.value.strip() for c in cells
                  if isinstance(c.value, str) and c.data_type != "f"}
        if REQUIRED.issubset(labels):
            header = [_header_value(c) for c in cells]
            while header and not header[-1]:
                header.pop()
            yield row_number, header


def _rows(ws, header_row, header):
    yield header
    width = len(header)
    for row_number, cells in enumerate(
        ws.iter_rows(min_row=header_row + 1), header_row + 1
    ):
        if any(c.value is not None for c in cells[width:]):
            raise ImportValidationError(f"Zeile {row_number}: Daten außerhalb der Kopfzeile.")
        values = [
            _cell_value(c, metadata=header[i] in REQUIRED | OPTIONAL,
                        row=row_number, column=i + 1)
            for i, c in enumerate(cells[:width])
        ]
        values.extend([""] * (width - len(values)))
        yield values


def import_xlsx(path: str | Path, *, year: int | None = None,
                column_years: dict[int, int] | None = None,
                sheet: str | None = None) -> ImportResult:
    """Read an XLSX workbook without saving or executing its contents."""
    from openpyxl import load_workbook
    from openpyxl.utils.exceptions import InvalidFileException

    try:
        wb = load_workbook(path, read_only=True, data_only=False, keep_links=False)
    except (InvalidFileException, BadZipFile, ParseError) as exc:
        raise ImportValidationError("Datei ist kein lesbarer XLSX-Export.") from exc
    try:
        candidates = []
        sheets = wb.worksheets
        if sheet is not None:
            sheets = [ws for ws in sheets if ws.title == sheet]
            if not sheets:
                raise ImportValidationError("Gewähltes Tabellenblatt fehlt.")
        for ws in sheets:
            for row, header in _headers(ws):
                candidates.append((ws, row, header))
        if not candidates:
            raise ImportValidationError("Keine XLSX-Kopfzeile mit Pflichtspalten gefunden.")
        if len(candidates) != 1:
            raise ImportValidationError("Mehrere mögliche Datentabellen; Tabellenblatt eindeutig auswählen.")
        ws, header_row, header = candidates[0]
        result = read_table(
            _rows(ws, header_row, header),
            year=year, column_years=column_years, header_row=header_row,
        )
        result.source_sheet = ws.title
        result.issues["ignored_worksheets"] = len(wb.worksheets) - 1
        return result
    except ParseError as exc:
        raise ImportValidationError("XLSX-Struktur ist ungültig.") from exc
    finally:
        wb.close()
