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
        build_article_self_test(folder, config, expected)


def build_article_self_test(folder, config, expected_totals):
    """Exercise the SAP V2 import and the article dialog in the frozen app."""
    import csv

    from openpyxl import Workbook, load_workbook
    from pptx import Presentation
    from PySide6.QtCore import Qt
    from controlling_analyzer.gui import ARTICLE_EXPORT_FORMATS, ArticleAnalysisDialog
    from controlling_analyzer.gui_workflow import load_source

    header = [
        ["", "", "", "", "", "Measures", "Betrag", ""],
        ["", "", "", "", "", "KalJahr/Monat", "01.2025", "02.2025"],
        ["", "", "", "", "", "Kalenderjahr", "2025", "2025"],
        ["", "", "", "", "", "Kalendermonat", "JAN", "FEB"],
        ["Kostenstelle der Charité", "", "Kostenart", "", "CO-Belegzeilentext",
         "CO-Belegnummer", "EUR", "EUR"],
    ]
    rows = [
        ["Station A", "00001", "0101", "Material", "001 / Testprodukt", "00011", "100,25", ""],
        ["", "", "", "", "", "00012", "", "200,75"],
        ["Station B", "00002", "0101", "Material", "001 / Testprodukt", "00013", "50,00", "-1,00"],
        ["Totals", "", "", "", "", "", "150,25", "199,75"],
    ]
    source_csv = folder / "sap-v2.csv"
    with source_csv.open("w", newline="", encoding="utf-8-sig") as stream:
        csv.writer(stream).writerows(header + rows)
    source_xlsx = folder / "sap-v2.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "CO-Einzelposten V2.0"
    sheet.append(["Synthetische Exportinformation"])
    for row in header:
        sheet.append([value or None for value in row])
    for row in rows:
        sheet.append([value or None for value in row[:6]]
                     + [float(value.replace(",", ".")) if value else None for value in row[6:]])
    workbook.save(source_xlsx)
    workbook.close()
    for source in (source_csv, source_xlsx):
        assessment = load_source(source).assessment
        assessment.quality.require_valid()
        if (assessment.result.source_station_period_totals != expected_totals
                or assessment.result.issues.get("skipped_summary_rows") != 1):
            raise RuntimeError(f"SAP-V2-Selbsttest: falsche Buchungssummen in {source.name}.")

    dialog = ArticleAnalysisDialog(assessment.result, config)
    dialog.show()
    dialog.query.setText("001")
    dialog.search_button.click()
    if dialog.hits.count() != 1:
        raise RuntimeError("Artikel-Selbsttest: falsche Trefferzahl.")
    hit = dialog.hits.item(0)
    hit.setCheckState(Qt.CheckState.Checked)
    dialog.calculate_button.click()
    if (dialog.costs is None or dialog.costs.total_cents != 35000
            or [month.amount_cents for month in dialog.costs.months] != [15025, 19975]):
        raise RuntimeError("Artikel-Selbsttest: falsche Monatskosten.")
    labels = {tuple(hit.data(Qt.ItemDataRole.UserRole)): hit.text()}
    for suffix, (_, exporter) in ARTICLE_EXPORT_FORMATS.items():
        exporter(dialog.costs, folder / f"artikel{suffix}", article_labels=labels)
    dialog.back_button.click()
    if dialog.isVisible():
        raise RuntimeError("Artikel-Selbsttest: Zurück schließt den Dialog nicht.")

    workbook = load_workbook(folder / "artikel.xlsx", read_only=True)
    try:
        if workbook["Monatskosten"]["B4"].value != 350:
            raise RuntimeError("Artikel-Selbsttest: falsche Excel-Summe.")
    finally:
        workbook.close()
    if not (folder / "artikel.pdf").read_bytes().startswith(b"%PDF"):
        raise RuntimeError("Artikel-Selbsttest: ungültiges PDF.")
    presentation = Presentation(folder / "artikel.pptx")
    if not any(shape.has_table for slide in presentation.slides for shape in slide.shapes):
        raise RuntimeError("Artikel-Selbsttest: editierbare PowerPoint-Tabelle fehlt.")


def run_self_test():
    # Windows GUI executables have no attached console. Store diagnostics
    # outside the app folder so the build job can print them on failure.
    log_path = os.environ.get("CONTROLLING_ANALYZER_SELFTEST_LOG")
    try:
        build_self_test()
        message = (
            "SELF-TEST OK: GUI, CSV/SAP-Rohexport, SAP V2 (CSV/XLSX), "
            "Artikelauswertung (XLSX/PDF/PPTX), Management und individueller Bericht."
        )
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
