"""Entrypoint used by the standalone desktop application."""
import os
from pathlib import Path
import sys
import traceback


def build_self_test():
    """Verify that the frozen app can import and export with embedded data."""
    import csv
    from tempfile import TemporaryDirectory
    from zipfile import ZipFile

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    from controlling_analyzer.gui import MainWindow
    from controlling_analyzer.gui_workflow import load_source, create_reports
    from controlling_analyzer.analytics import ReportConfig
    from controlling_analyzer.models import Period
    from controlling_analyzer.report_plan import CustomReportOptions

    app = QApplication.instance() or QApplication([])
    window = MainWindow()
    app.processEvents()
    window.close()
    with TemporaryDirectory(prefix="controlling-analyzer-selftest-") as directory:
        folder = Path(directory)
        source = folder / "synthetic.csv"
        with source.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.writer(stream, delimiter=";")
            writer.writerow(["Kostenstelle", "Kostenart", "CO-Belegzeilentext",
                             "2025-01", "2025-02"])
            writer.writerow(["Station A", "Material", "001 / Testprodukt", "100,25", "200,75"])
            writer.writerow(["Station B", "Material", "001 / Testprodukt", "50,00", "-1,00"])
        assessment = load_source(source).assessment
        assessment.quality.require_valid()
        if assessment.result.total_cents != 35000:
            raise RuntimeError("Import-Selbsttest: falsche Summe.")
        from openpyxl import Workbook
        xlsx = folder / "synthetic.xlsx"
        workbook = Workbook()
        worksheet = workbook.active
        worksheet.append(["Exportdatum", "08.12.2026"])
        worksheet.append([None] * 6 + ["KalJahr/Monat", "01.2025", "02.2025"])
        worksheet.append(["Hierarchie-Ebene 5", "Kostenstelle der Charité", None,
                          "Kostenart", None, "CO-Belegzeilentext", "CO-Belegnummer", "EUR", "EUR"])
        worksheet.merge_cells("B3:C3")
        worksheet.merge_cells("D3:E3")
        worksheet.append(["Sachaufwand", "Station A", "001", "660000", "Material",
                          "001 / Testprodukt", "00001", 100.25, 200.75])
        worksheet.append(["Sachaufwand", "Station B", "002", "660000", "Material",
                          "001 / Testprodukt", "00002", 50, -1])
        worksheet.append(["Gesamtergebnis", None, None, None, None, None, None, 150.25, 199.75])
        workbook.save(xlsx)
        excel_assessment = load_source(xlsx).assessment
        excel_assessment.quality.require_valid()
        expected = assessment.result.source_station_period_totals
        if (excel_assessment.result.source_station_period_totals != expected
                or excel_assessment.result.issues.get("skipped_summary_rows") != 1):
            raise RuntimeError("SAP-Rohexport-Selbsttest: abweichende Stations-/Monatssummen.")
        config = ReportConfig(("Station A", "Station B"), 2025,
                              (Period(2025, 1), Period(2025, 2)))
        custom = CustomReportOptions(scope="group", top_n=3)
        for profile, design, options in (("management", "neutral", None),
                                         ("custom", "dhzc", custom)):
            paths = (folder / f"{design}.pdf", folder / f"{design}.pptx")
            response = create_reports(excel_assessment.result, config, paths,
                                      profile=profile, design=design, options=options)
            if response.errors or response.created != paths:
                raise RuntimeError(f"Export-Selbsttest {design}: {response.errors}")
            if not paths[0].read_bytes().startswith(b"%PDF"):
                raise RuntimeError("PDF-Selbsttest fehlgeschlagen.")
            with ZipFile(paths[1]) as archive:
                if archive.testzip() is not None or not any(
                        name.startswith("ppt/charts/chart") and name.endswith(".xml")
                        for name in archive.namelist()):
                    raise RuntimeError("PPTX-Selbsttest fehlgeschlagen.")


def run_self_test():
    # Windows GUI executables have no attached console. Store diagnostics
    # outside the app folder so the build job can print them on failure.
    log_path = os.environ.get("CONTROLLING_ANALYZER_SELFTEST_LOG")
    try:
        build_self_test()
        message = "SELF-TEST OK: GUI, CSV/SAP-Rohexport, PDF und PPTX (Management und individuell)."
        status = 0
    except Exception:
        message = traceback.format_exc()
        status = 1
    if log_path:
        Path(log_path).write_text(message + "\n", encoding="utf-8")
    elif sys.stdout is not None:
        print(message)
    return status


if __name__ == "__main__":
    if "--self-test" in sys.argv:
        sys.exit(run_self_test())
    from controlling_analyzer.gui import main
    sys.exit(main())
