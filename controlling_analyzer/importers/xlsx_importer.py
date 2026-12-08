import re
from collections import deque
from datetime import date, datetime, time
from decimal import Decimal
from itertools import chain
from pathlib import Path
from zipfile import BadZipFile
from xml.etree.ElementTree import ParseError

from ..models import ImportResult
from ..validation import ImportValidationError
from .sap_compact import (
    COMPACT_SUM_COLUMNS, compact_header, compact_rows, is_compact_header, sap_summary_column,
)
from .tabular import REQUIRED, METADATA, month_label_parts, read_table


_SAP_METADATA = (
    "Kostenart_1", "Kostenstelle", "Kostenstellen-ID", "Kostenart_2",
    "Kostenart", "CO-Belegzeilentext", "CO-Belegnummer",
)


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


def _is_month_header(cell):
    try:
        parts = month_label_parts(_header_value(cell))
    except ImportValidationError:
        return False
    if parts is None:
        return False
    year, _ = parts
    return year is None or 1900 <= year <= 2199


def _text(cell):
    return cell.value.strip() if isinstance(cell.value, str) and cell.data_type == "s" else ""


def _is_sap_header(cells, previous):
    if len(cells) <= len(_SAP_METADATA) or len(previous) <= len(_SAP_METADATA):
        return False
    labels = tuple(_text(cell) for cell in cells[:len(_SAP_METADATA)])
    return (
        re.fullmatch(r"Hierarchie-Ebene\s+\d+", labels[0]) is not None
        and labels[1] in {"Kostenstelle der Charité", "Kostenstelle"}
        and cells[2].value is None and cells[4].value is None
        and labels[2:] == ("", "Kostenart", "", "CO-Belegzeilentext", "CO-Belegnummer")
        and _text(previous[len(_SAP_METADATA) - 1]) == "KalJahr/Monat"
    )


def _sap_header(cells, period_cells, row):
    header = list(_SAP_METADATA)
    width = max(i + 1 for line in (cells, period_cells)
                for i, cell in enumerate(line) if cell.value is not None)
    for i in range(len(_SAP_METADATA), width):
        period_label = _header_value(period_cells[i]) if i < len(period_cells) else ""
        unit = _text(cells[i]) if i < len(cells) else ""
        parts = month_label_parts(period_label)
        if (unit != "EUR" or parts is None or parts[0] is None
                or not 1900 <= parts[0] <= 2199):
            raise ImportValidationError(
                f"Zeilen {row - 1}–{row}, Spalte {i + 1}: Erwartet werden Monat mit Jahr und Einheit EUR."
            )
        header.append(period_label)
    return header


def _headers(ws):
    # Do not rely on possibly incorrect worksheet dimension metadata.
    ws.reset_dimensions()
    previous = deque(maxlen=3)
    for row_number, cells in enumerate(ws.iter_rows(), 1):
        labels = {c.value.strip() for c in cells
                  if isinstance(c.value, str) and c.data_type != "f"}
        if REQUIRED.issubset(labels) and any(_is_month_header(c) for c in cells):
            yield row_number, cells, None, "standard"
        elif previous and _is_sap_header(cells, previous[-1]):
            yield row_number, cells, previous[-1], "sap"
        elif cells and _text(cells[0]) in {"Kostenstelle der Charité", "Kostenstelle"}:
            column_labels = [_text(c) for c in cells]
            previous_labels = tuple(tuple(_text(c) for c in row) for row in previous)
            if is_compact_header(column_labels, previous_labels):
                yield row_number, cells, tuple(previous), "compact"
        previous.append(cells)


def _rows(ws, header_row, header, *, layout):
    width = len(header)
    for row_number, cells in enumerate(
        ws.iter_rows(min_row=header_row + 1), header_row + 1
    ):
        if any(c.value is not None for c in cells[width:]):
            raise ImportValidationError(f"Zeile {row_number}: Daten außerhalb der Kopfzeile.")
        if layout == "sap" and sap_summary_column(
                [c.value for c in cells[:len(_SAP_METADATA)]], (0, 1, 3, 5, 6)) is not None:
            yield None
            continue
        if layout == "compact" and sap_summary_column(
                [c.value for c in cells[:6]], COMPACT_SUM_COLUMNS) is not None:
            yield [_text(c) for c in cells[:6]] + [""] * (width - 6)
            continue
        values = [
            _cell_value(c, metadata=header[i] in METADATA,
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
            for row, cells, period_cells, layout in _headers(ws):
                candidates.append((ws, row, cells, period_cells, layout))
        if not candidates:
            raise ImportValidationError(
                "Keine XLSX-Kopfzeile gefunden. Erwartet werden Kostenstelle, Kostenart, "
                "CO-Belegzeilentext und mindestens eine gültige Monatsspalte."
            )
        if len(candidates) != 1:
            locations = "\n".join(f"„{ws.title}“, Zeile {row}" for ws, row, *_ in candidates)
            if len({ws.title for ws, *_ in candidates}) > 1:
                hint = "Tabellenblatt eindeutig auswählen."
            else:
                hint = "Das Tabellenblatt muss genau einen Tabellenkopf enthalten."
            raise ImportValidationError(f"Mehrere mögliche XLSX-Kopfzeilen gefunden. {hint}\n{locations}")
        ws, header_row, cells, period_cells, layout = candidates[0]
        if layout == "standard":
            header = [_header_value(c) for c in cells]
            while header and not header[-1]:
                header.pop()
        elif layout == "sap":
            header = _sap_header(cells, period_cells, header_row)
        else:
            periods, years, months = period_cells
            header = compact_header(
                [_header_value(c) for c in cells],
                ([_header_value(c) for c in periods],
                 [_cell_value(c, metadata=True, row=header_row - 2, column=i).strip()
                  for i, c in enumerate(years, 1)],
                 [_cell_value(c, metadata=True, row=header_row - 1, column=i).strip()
                  for i, c in enumerate(months, 1)]),
                header_row,
            )
        rows = _rows(ws, header_row, header, layout=layout)
        result = read_table(
            compact_rows(rows, header, header_row) if layout == "compact" else chain((header,), rows),
            year=year, column_years=column_years, header_row=header_row,
        )
        result.source_sheet = ws.title
        result.issues["ignored_worksheets"] = len(wb.worksheets) - 1
        return result
    except ParseError as exc:
        raise ImportValidationError("XLSX-Struktur ist ungültig.") from exc
    finally:
        wb.close()
