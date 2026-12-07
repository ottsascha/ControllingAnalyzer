import argparse
import re
from .models import Period
from .quality import inspect_file
from .validation import ImportValidationError


def period_arg(value):
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}", value):
        raise argparse.ArgumentTypeError("Periode als JJJJ-MM angeben.")
    year, month = map(int, value.split("-"))
    if not 1900 <= year <= 2199 or not 1 <= month <= 12:
        raise argparse.ArgumentTypeError("Ungültige Periode.")
    return Period(year, month)


def main():
    p = argparse.ArgumentParser(description="Lokaler CSV-/XLSX-Import mit Qualitätsprüfung")
    p.add_argument("file")
    p.add_argument("--year", type=int)
    p.add_argument("--column-year", action="append", default=[], metavar="SPALTE=JAHR")
    p.add_argument("--sheet", help="Tabellenblatt bei mehrdeutigen XLSX-Dateien")
    p.add_argument("--station", action="append", help="Erforderliche Kostenstelle oder konfiguriertes Kürzel (wiederholbar)")
    p.add_argument("--exact-stations", action="store_true", help="Stationskürzel-Konfiguration deaktivieren")
    p.add_argument("--expected-period", action="append", type=period_arg, default=[], metavar="JJJJ-MM")
    p.add_argument("--known-cost-type", action="append", help="Bekannte Kostenart (wiederholbar)")
    args = p.parse_args()
    try:
        pairs = {}
        for value in args.column_year:
            col, year = map(int, value.split("="))
            if col in pairs:
                raise ImportValidationError("Spaltenjahr doppelt angegeben.")
            pairs[col] = year
        assessment = inspect_file(
            args.file, year=args.year, column_years=pairs, sheet=args.sheet,
            selected_cost_centers=args.station, expected_periods=args.expected_period,
            known_cost_types=args.known_cost_type,
            station_aliases={} if args.exact_stations else None,
        )
    except (ImportValidationError, OSError, ValueError) as exc:
        p.exit(2, f"Import nicht möglich: {exc}\n")
    r = assessment.result
    if r is not None:
        print("IMPORT ERFOLGREICH")
        print("Perioden:", ", ".join(map(str, r.periods)))
        print("Datenzeilen:", r.source_rows)
        print("Buchungen:", len(r.bookings))
        print("Zeilen ohne Betrag:", r.empty_amount_rows)
        print("Kostenstellen:", len(r.source_cost_centers))
        print("Ausgewählte Kostenstellen:", len(assessment.quality.resolved_cost_centers))
        print("Kostenarten:", len(r.source_cost_types))
    else:
        print("IMPORT NICHT MÖGLICH")
    print("\n=== DATENQUALITÄT ===")
    print("Ampel:", assessment.quality.status)
    for finding in assessment.quality.findings:
        count = f" ({finding.count})" if finding.count is not None else ""
        print(f"[{finding.severity}] {finding.message}{count}")
    print("Bericht aus Validierungssicht:",
          "MÖGLICH" if assessment.quality.can_generate_report else "GESPERRT")
    if not assessment.quality.can_generate_report:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
