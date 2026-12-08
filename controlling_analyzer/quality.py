"""Structured quality findings, independent of UI and reporting."""
from collections import defaultdict
from dataclasses import dataclass
from enum import StrEnum

from .importers import import_file
from .models import ImportResult, Period
from .station_selection import resolve_station_selection
from .validation import ImportValidationError


class Severity(StrEnum):
    ERROR = "FEHLER"
    WARNING = "WARNUNG"
    INFO = "HINWEIS"


@dataclass(frozen=True)
class Finding:
    code: str
    severity: Severity
    message: str
    count: int | None = None
    details: tuple[str, ...] = ()


@dataclass(frozen=True)
class QualityReport:
    findings: tuple[Finding, ...]
    resolved_cost_centers: tuple[str, ...] = ()

    @property
    def status(self) -> str:
        if any(f.severity == Severity.ERROR for f in self.findings):
            return "ROT"
        if any(f.severity == Severity.WARNING for f in self.findings):
            return "GELB"
        return "GRÜN"

    @property
    def can_generate_report(self) -> bool:
        return self.status != "ROT"

    def require_valid(self):
        """Call before analytics/report output."""
        if not self.can_generate_report:
            raise ImportValidationError("Bericht gesperrt: kritische Validierungsfehler.")


@dataclass(frozen=True)
class ImportAssessment:
    result: ImportResult | None
    quality: QualityReport


ISSUE_RULES = {
    "repeated_rows": (Severity.WARNING, "Identische wiederholte Datenzeilen; beibehalten, nicht automatisch löschen."),
    "repeated_booking_keys": (Severity.WARNING, "Mehrfach vorkommende Buchungsschlüssel; mögliche Mehrfachbuchungen prüfen."),
    "negative_amounts": (Severity.INFO, "Negative Beträge (Gutschriften/Korrekturen) wurden berücksichtigt."),
    "rows_without_material_number": (Severity.INFO, "Zeilen ohne Materialnummer: Gruppierung nach Kostenart und Text."),
    "material_numbers_with_aliases": (Severity.INFO, "Materialnummern mit mehreren Originalbezeichnungen; nach Nummer gruppiert."),
    "material_numbers_in_multiple_cost_types": (Severity.INFO, "Materialnummern in mehreren Kostenarten; Kostenarten bleiben erhalten."),
    "multiple_month_rows": (Severity.INFO, "Datenzeilen mit mehreren Monatsbeträgen."),
    "missing_optional_columns": (Severity.INFO, "Nicht vorhandene optionale Metadatenspalten."),
    "rows_with_empty_optional_values": (Severity.INFO, "Datenzeilen mit leeren optionalen Metadaten."),
    "blank_lines": (Severity.INFO, "Vollständig leere Zeilen ohne Buchung."),
    "skipped_summary_rows": (Severity.INFO, "Ergebnis- und Summenzeilen des XLSX-Rohexports übersprungen."),
    "ignored_worksheets": (Severity.INFO, "Andere XLSX-Tabellenblätter nicht importiert."),
}


def assess_quality(
    result: ImportResult, *,
    selected_cost_centers=None,
    expected_periods=(),
    known_cost_types=None,
    station_aliases=None,
) -> QualityReport:
    findings = []

    def add(code, level, message, count=None, details=()):
        findings.append(Finding(code, level, message, count, tuple(details)))

    periods = set(result.periods)
    valid_periods = {p for p in periods if isinstance(p, Period)
                     and 1900 <= p.year <= 2199 and 1 <= p.month <= 12}
    if not periods or len(periods) != len(result.periods) or periods != valid_periods:
        add("invalid_periods", Severity.ERROR, "Ungültige oder mehrdeutige interne Perioden.")
    if (not 0 <= result.empty_amount_rows <= result.source_rows
            or result.source_rows != len({b.source_row for b in result.bookings}) + result.empty_amount_rows):
        add("row_reconciliation_failed", Severity.ERROR, "Anzahl Datenzeilen und Buchungszeilen stimmt nicht überein.")

    booked_centers = {b.cost_center for b in result.bookings}
    booked_cost_types = {b.cost_type for b in result.bookings}
    source_centers = set(result.source_cost_centers)
    source_types = set(result.source_cost_types)
    if not booked_centers <= source_centers or not booked_cost_types <= source_types:
        add("metadata_reconciliation_failed", Severity.ERROR, "Interne Buchungsmetadaten stimmen nicht mit der Quelle überein.")
    if any(type(b.amount_cents) is not int or b.period not in periods
           or not b.cost_center or not b.cost_type or not b.original_text
           or b.source_row < 1 for b in result.bookings):
        add("invalid_bookings", Severity.ERROR, "Interne Buchung enthält ungültige Daten.")

    imported_totals = defaultdict(int)
    for b in result.bookings:
        if type(b.amount_cents) is int:
            imported_totals[(b.cost_center, b.period)] += b.amount_cents
    if result.source_station_period_totals is None or result.source_amount_cells is None:
        add("source_control_missing", Severity.ERROR, "Quell-Kontrollwerte fehlen.")
    elif (result.source_amount_cells != len(result.bookings)
          or dict(imported_totals) != result.source_station_period_totals):
        add("amount_reconciliation_failed", Severity.ERROR, "Interner Buchungsanzahl- oder Summenabgleich fehlgeschlagen.")
    else:
        add("source_control_passed", Severity.INFO, "Interner Abgleich der Betragsfelder und Stations-Monats-Summen bestanden.",
            len(imported_totals))

    requested = None if selected_cost_centers is None else tuple(selected_cost_centers)
    selection = resolve_station_selection(source_centers, requested, aliases=station_aliases)
    selected = set(selection.selected)
    if requested is not None and not requested:
        add("no_selected_cost_centers", Severity.ERROR, "Keine Kostenstelle ausgewählt.")
    if selection.missing:
        add("missing_selected_cost_centers", Severity.ERROR, "Ausgewählte Kostenstellen fehlen im Export.",
            len(selection.missing), selection.missing)
    if selection.ambiguous:
        add("ambiguous_selected_cost_centers", Severity.ERROR, "Mehrdeutige Stationszuordnung; Original-Kostenstelle auswählen.",
            len(selection.ambiguous), selection.ambiguous)
    if requested is not None and selected:
        add("selected_cost_centers_resolved", Severity.INFO, "Ausgewählte Kostenstellen eindeutig zugeordnet.",
            len(selected), selection.selected)
    empty_centers = selected & (source_centers - booked_centers)
    if empty_centers:
        add("cost_centers_without_bookings", Severity.WARNING, "Vorhandene Kostenstellen ohne Buchungen im gesamten Export.",
            len(empty_centers), sorted(empty_centers))
    if not result.bookings:
        add("no_bookings", Severity.WARNING, "Keine befüllten Betragsfelder im Export.")

    missing_periods = set(expected_periods) - valid_periods
    if missing_periods:
        add("missing_expected_periods", Severity.ERROR, "Erforderliche Berichtsmonate fehlen im Export.",
            len(missing_periods), map(str, sorted(missing_periods)))
    by_year = defaultdict(set)
    for p in valid_periods:
        by_year[p.year].add(p.month)
    gaps = [Period(y, m) for y, months in by_year.items()
            for m in set(range(min(months), max(months) + 1)) - months]
    if gaps:
        add("period_gaps", Severity.WARNING, "Lücken zwischen exportierten Monaten; nicht als Null interpretieren.",
            len(gaps), map(str, sorted(gaps)))
    if len(by_year) > 1 and len({frozenset(m) for m in by_year.values()}) > 1:
        add("different_year_coverage", Severity.WARNING, "Jahre mit unterschiedlichen Monaten; nur gemeinsame Zeiträume vergleichen.")

    if known_cost_types is not None:
        unknown = source_types - set(known_cost_types)
        if unknown:
            add("unknown_cost_types", Severity.WARNING, "Kostenarten außerhalb der bekannten Konfiguration.",
                len(unknown), sorted(unknown))

    if result.empty_amount_rows:
        add("empty_amount_rows", Severity.INFO, "Datenzeilen ohne Buchung in den vorhandenen Monatsfeldern.",
            result.empty_amount_rows)
    for code, (level, message) in ISSUE_RULES.items():
        count = result.issues[code]
        if count:
            add(code, level, message, count)
    return QualityReport(tuple(findings), selection.selected)


def inspect_file(path, *, year=None, column_years=None, sheet=None,
                 selected_cost_centers=None, expected_periods=(), known_cost_types=None,
                 station_aliases=None):
    """Return a structured RED assessment even when parsing fails."""
    try:
        result = import_file(path, year=year, column_years=column_years, sheet=sheet)
    except ImportValidationError as exc:
        return ImportAssessment(None, QualityReport((
            Finding("import_failed", Severity.ERROR, str(exc)),
        )))
    except OSError:
        return ImportAssessment(None, QualityReport((
            Finding("file_access_failed", Severity.ERROR, "Datei konnte nicht geöffnet oder gelesen werden."),
        )))
    return ImportAssessment(result, assess_quality(
        result, selected_cost_centers=selected_cost_centers,
        expected_periods=expected_periods, known_cost_types=known_cost_types,
        station_aliases=station_aliases,
    ))
