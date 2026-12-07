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
    p.add_argument("--report-summary", action="store_true", help="Geprüfte Standardberichts-Kennzahlen anzeigen")
    p.add_argument("--pdf", metavar="PFAD", help="Standardbericht als PDF speichern")
    p.add_argument("--pptx", metavar="PFAD", help="Standardbericht als editierbare PowerPoint-Datei speichern")
    p.add_argument("--profile", choices=("management", "standard", "detail"), default="detail", help="Berichtsumfang (Standard: detail)")
    p.add_argument("--design", choices=("neutral", "dhzc"), default="neutral", help="Gestaltung für PDF und PowerPoint")
    p.add_argument("--report-year", type=int, help="Berichtsjahr bei mehrjährigem Export")
    p.add_argument("--report-period", action="append", type=period_arg, metavar="JJJJ-MM", help="Berichtsmonat (wiederholbar)")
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
    if args.report_summary or args.pdf or args.pptx:
        from .analytics import ReportConfig, build_standard_report

        def money(cents):
            sign = "-" if cents < 0 else ""
            euros, cent = divmod(abs(cents), 100)
            return f"{sign}{euros:,}".replace(",", ".") + f",{cent:02d} EUR"

        try:
            report = build_standard_report(r, ReportConfig(
                cost_centers=assessment.quality.resolved_cost_centers,
                year=args.report_year,
                periods=tuple(args.report_period) if args.report_period is not None else None,
            ), station_aliases={}, known_cost_types=args.known_cost_type,
                expected_periods=args.expected_period)
        except ImportValidationError as exc:
            p.exit(2, f"Bericht gesperrt: {exc}\n")
        print("\n=== STANDARDBERICHT (KENNZAHLEN) ===")
        print("Stationen:", ", ".join(report.group.cost_centers))
        print("Berichtsmonate:", ", ".join(map(str, report.periods)))
        print("Gesamtkosten:", money(report.group.total_cents))
        print("Einzelstationen:")
        for scope in report.stations:
            print(f"  {scope.cost_centers[0]}: {money(scope.total_cents)}")
        print("Monatskosten:")
        for period, amount in zip(report.periods, report.group.monthly_cents):
            print(f"  {period}: {money(amount)}")
        print("Kostenarten:")
        for category in report.group.categories:
            print(f"  {category.name}: {money(category.total_cents)}")
        print("Top 10 über alle Kostenarten:")
        for rank, item in enumerate(report.group.top(10), 1):
            print(f"  {rank}. {item.label}: {money(item.total_cents)}")
        print("Berichts-Plausibilitätsprüfung: BESTANDEN")
        if args.pdf or args.pptx:
            from .reporting import export_pdf, export_pptx
            try:
                if args.pdf:
                    print("PDF:", export_pdf(report, args.pdf, profile=args.profile, design=args.design))
                if args.pptx:
                    print("PPTX:", export_pptx(report, args.pptx, profile=args.profile, design=args.design))
            except (ImportValidationError, OSError, ValueError, ImportError) as exc:
                p.exit(2, f"Export fehlgeschlagen: {exc}\n")


if __name__ == "__main__":
    main()
