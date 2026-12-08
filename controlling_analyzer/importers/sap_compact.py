"""Normalize the grouped SAP CO line-item export used by XLSX and CSV."""
from ..validation import ImportValidationError
from .tabular import month_label_parts


COMPACT_METADATA = (
    "Kostenstelle", "Kostenstellen-ID", "Kostenart_2",
    "Kostenart", "CO-Belegzeilentext", "CO-Belegnummer",
)
COMPACT_SUM_COLUMNS = range(len(COMPACT_METADATA))
_SUBTOTAL_PARENT = (0, 0, 0, 0, 2, 4)
SAP_SUM_MARKERS = {
    "ergebnis", "gesamtergebnis", "summe", "zwischensumme", "gesamtsumme",
    "total", "totals", "grand total",
}


def is_compact_header(columns, period_rows):
    return (
        len(columns) > len(COMPACT_METADATA)
        and columns[0] in {"Kostenstelle der Charité", "Kostenstelle"}
        and tuple(columns[1:6]) == ("", "Kostenart", "", "CO-Belegzeilentext", "CO-Belegnummer")
        and len(period_rows) == 3
        and all(len(row) > len(COMPACT_METADATA) and row[5] == marker
                for row, marker in zip(period_rows, ("KalJahr/Monat", "Kalenderjahr", "Kalendermonat")))
    )


def compact_header(columns, period_rows, header_row):
    """Keep the original column index of each amount for diagnostics."""
    periods, years, months = period_rows
    header = list(COMPACT_METADATA)
    width = max((i + 1 for row in (columns, *period_rows) for i, v in enumerate(row) if v),
                default=len(header))
    for i in range(len(COMPACT_METADATA), width):
        period = periods[i] if i < len(periods) else ""
        unit = columns[i] if i < len(columns) else ""
        parts = month_label_parts(period)
        if unit != "EUR" or parts is None or parts[0] is None or not 1900 <= parts[0] <= 2199:
            raise ImportValidationError(
                f"Zeilen {header_row - 3}–{header_row}, Spalte {i + 1}: "
                "Erwartet werden Monat mit Jahr und Einheit EUR."
            )
        year, month = parts
        year_label = years[i] if i < len(years) else ""
        month_label = months[i] if i < len(months) else ""
        if ((year_label and year_label != str(year))
                or (month_label and month_label_parts(f"{month_label}.{year}") != parts)):
            raise ImportValidationError(
                f"Zeilen {header_row - 3}–{header_row}, Spalte {i + 1}: "
                "KalJahr/Monat, Kalenderjahr und Kalendermonat widersprechen sich."
            )
        header.append(period)
    return header


def sap_summary_column(metadata, positions):
    values = tuple("" if value is None else str(value).strip() for value in metadata)
    for i in positions:
        if i < len(values) and values[i].casefold() in SAP_SUM_MARKERS and not any(values[i + 1:]):
            return i
    return None


def compact_rows(rows, header, header_row):
    yield header
    context = [""] * 5
    for line, values in enumerate(rows, header_row + 1):
        row = [value.strip() for value in values]
        if not any(row):
            yield row
            continue
        if len(row) != len(header):
            raise ImportValidationError(f"Zeile {line}: falsche Spaltenanzahl im SAP-Export.")
        summary = sap_summary_column(row[:6], COMPACT_SUM_COLUMNS)
        if summary is not None:
            # A total closes the group immediately above its label.
            parent = _SUBTOTAL_PARENT[summary]
            context[parent:] = [""] * (len(context) - parent)
            yield None
            continue
        if not row[5] and not row[4] and any(row[6:]):
            raise ImportValidationError(f"Zeile {line}: Beträge ohne Belegnummer oder Belegzeilentext.")
        for start, end in ((0, 2), (2, 4), (4, 5)):
            level = row[start:end]
            if any(level) and level != context[start:end]:
                context[start:] = [""] * (len(context) - start)
                context[start:end] = level
        if any(not context[i] for i in (0, 3, 4)):
            raise ImportValidationError(
                f"Zeile {line}: Kostenstelle, Kostenart oder Belegzeilentext "
                "fehlt für die aktuelle SAP-Gruppe."
            )
        yield [*context, *row[5:]]
