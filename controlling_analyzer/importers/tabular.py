import re
from collections import Counter, defaultdict

from ..models import Booking, ImportResult, Period
from ..validation import ImportValidationError, looks_like_sum, parse_cents, split_position

REQUIRED = {"Kostenstelle", "Kostenart", "CO-Belegzeilentext"}
OPTIONAL = {"Kostenart_1", "Kostenart_2", "CO-Belegnummer"}
METADATA = REQUIRED | OPTIONAL | {"Kostenstellen-ID"}
MONTHS = {
    name: month
    for month, names in enumerate((
        "jan januar", "feb februar", "mrz mär märz maerz mar",
        "apr april", "mai may", "jun juni", "jul juli",
        "aug august", "sep sept september", "okt oktober oct",
        "nov november", "dez dezember dec",
    ), 1)
    for name in names.split()
}


def month_label_parts(label: str) -> tuple[int | None, int] | None:
    s = label.strip().casefold()
    parts = [p for p in re.split(r"[\s./_-]+", s) if p]
    year = None
    month = None
    if len(parts) == 1 and parts[0] in MONTHS:
        month = MONTHS[parts[0]]
    elif len(parts) == 2:
        a, b = parts
        if re.fullmatch(r"[0-9]{4}", a):
            year, token = int(a), b
        elif re.fullmatch(r"[0-9]{4}", b):
            year, token = int(b), a
        else:
            return None
        month = MONTHS.get(token)
        if month is None and re.fullmatch(r"[0-9]{1,2}", token):
            month = int(token)
    if month is None or not 1 <= month <= 12:
        return None
    return year, month


def parse_period(label: str, supplied_year: int | None):
    parts = month_label_parts(label)
    if parts is None:
        return None
    year, month = parts
    if year is None:
        year = supplied_year
    if year is None:
        raise ImportValidationError("Jahresangabe fehlt; Berichtsjahr oder Spaltenjahr angeben.")
    if not isinstance(year, int) or not 1900 <= year <= 2199:
        raise ImportValidationError("Ungültiges Berichtsjahr.")
    return Period(year, month)


def read_table(reader, *, year: int | None = None,
               column_years: dict[int, int] | None = None,
               header_row: int = 1) -> ImportResult:
    """Validate normalized rows. An adapter may mark a confirmed subtotal with None."""
    overrides = dict(column_years or {})
    if year is not None and (not isinstance(year, int) or not 1900 <= year <= 2199):
        raise ImportValidationError("Ungültiges Berichtsjahr.")
    if any(not isinstance(i, int) or i < 1 or not isinstance(y, int)
           or not 1900 <= y <= 2199 for i, y in overrides.items()):
        raise ImportValidationError("Ungültige Spalten-Jahreszuordnung.")
    header = [v.strip() for v in next(reader, [])]
    if not REQUIRED.issubset(header):
        raise ImportValidationError("Pflichtspalten fehlen (Kostenstelle, Kostenart oder CO-Belegzeilentext).")
    meta = {}
    periods = {}
    for i, label in enumerate(header):
        if label in METADATA:
            if label in meta or i + 1 in overrides:
                raise ImportValidationError(f"Mehrdeutige Metadatenspalte {i+1}.")
            meta[label] = i
        else:
            period = parse_period(label, overrides.get(i + 1, year))
            if period is None:
                raise ImportValidationError(f"Unbekannte Spalte {i+1}; Summen-/Zusatzspalten müssen geprüft werden.")
            if i + 1 in overrides and period.year != overrides[i + 1]:
                raise ImportValidationError(f"Jahreskonflikt in Spalte {i+1}.")
            if period in periods.values():
                raise ImportValidationError(f"Doppelte Monatszuordnung {period}; Spaltenjahr ausdrücklich zuordnen.")
            periods[i] = period
    if set(overrides) - {i + 1 for i in periods}:
        raise ImportValidationError("Spaltenjahr verweist nicht auf eine Monatsspalte.")
    if not periods:
        raise ImportValidationError("Keine Monatsspalten erkannt.")

    bookings = []
    issues = Counter()
    seen = set()
    aliases = defaultdict(set)
    material_cost_types = defaultdict(set)
    booking_keys = Counter()
    centers = set()
    cost_types = set()
    source_totals = defaultdict(int)
    amount_cells = 0
    issues["missing_optional_columns"] = len(OPTIONAL - meta.keys())
    rows = empty = 0
    for line, row in enumerate(reader, header_row + 1):
        if row is None:
            issues["skipped_summary_rows"] += 1
            continue
        if not any(v.strip() for v in row):
            issues["blank_lines"] += 1
            continue
        rows += 1
        if len(row) != len(header):
            raise ImportValidationError(f"Zeile {line}: falsche Spaltenanzahl.")
        values = {label: row[i].strip() for label, i in meta.items()}
        if any(looks_like_sum(value) for value in values.values()):
            raise ImportValidationError(f"Zeile {line}: mögliche Summenzeile; manuelle Prüfung erforderlich.")
        if any(not values[label] for label in REQUIRED):
            raise ImportValidationError(f"Zeile {line}: Pflichtwert fehlt.")
        centers.add(values["Kostenstelle"])
        cost_types.add(values["Kostenart"])
        if any(not values[label] for label in OPTIONAL & meta.keys()):
            issues["rows_with_empty_optional_values"] += 1
        if values.get("CO-Belegnummer"):
            booking_keys[tuple(values.get(label, "") for label in sorted(METADATA))] += 1
        key = tuple(v.strip() for v in row)
        if key in seen:
            issues["repeated_rows"] += 1
        seen.add(key)
        original = values["CO-Belegzeilentext"]
        number, name = split_position(original)
        if number is None:
            issues["rows_without_material_number"] += 1
        else:
            aliases[number].add(name)
            material_cost_types[number].add(values["Kostenart"])
        count = 0
        for i, period in periods.items():
            value = row[i].strip()
            if not value:
                continue
            try:
                cents = parse_cents(value)
            except ImportValidationError as exc:
                raise ImportValidationError(f"Zeile {line}, Spalte {i+1}: {exc}") from exc
            if cents < 0:
                issues["negative_amounts"] += 1
            amount_cells += 1
            source_totals[(values["Kostenstelle"], period)] += cents
            bookings.append(Booking(
                line, values["Kostenstelle"], values["Kostenart"],
                values.get("Kostenart_1", ""), values.get("Kostenart_2", ""),
                original, number, name, values.get("CO-Belegnummer", ""),
                period, cents,
            ))
            count += 1
        if count == 0:
            empty += 1
        elif count > 1:
            issues["multiple_month_rows"] += 1
    if not rows:
        raise ImportValidationError("Keine Datenzeilen.")
    issues["material_numbers_with_aliases"] = sum(len(v) > 1 for v in aliases.values())
    issues["material_numbers_in_multiple_cost_types"] = sum(
        len(v) > 1 for v in material_cost_types.values()
    )
    issues["repeated_booking_keys"] = sum(n > 1 for n in booking_keys.values())
    return ImportResult(
        tuple(sorted(periods.values())), bookings, rows, empty, issues,
        source_cost_centers=tuple(sorted(centers)),
        source_cost_types=tuple(sorted(cost_types)),
        source_amount_cells=amount_cells,
        source_station_period_totals=dict(source_totals),
    )
