"""Entrypoint used by the standalone desktop application."""
import sys

from controlling_analyzer.gui import main


def build_self_test():
    """Verify that the frozen app can import and export with embedded data."""
    import csv
    import os
    from pathlib import Path
    from tempfile import TemporaryDirectory

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    from controlling_analyzer.gui import MainWindow
    from controlling_analyzer.gui_workflow import load_source, create_reports
    from controlling_analyzer.analytics import ReportConfig
    from controlling_analyzer.models import Period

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
        worksheet.append(["Kostenstelle", "Kostenart", "CO-Belegzeilentext", "2025-01", "2025-02"])
        worksheet.append(["Station A", "Material", "001 / Testprodukt", 100.25, 200.75])
        worksheet.append(["Station B", "Material", "001 / Testprodukt", 50, -1])
        workbook.save(xlsx)
        excel_assessment = load_source(xlsx).assessment
        excel_assessment.quality.require_valid()
        if excel_assessment.result.total_cents != assessment.result.total_cents:
            raise RuntimeError("CSV-/XLSX-Import-Selbsttest: abweichende Summe.")
        config = ReportConfig(("Station A", "Station B"), 2025,
                              (Period(2025, 1), Period(2025, 2)))
        for design in ("neutral", "dhzc"):
            paths = (folder / f"{design}.pdf", folder / f"{design}.pptx")
            response = create_reports(assessment.result, config, paths,
                                      profile="management", design=design)
            if response.errors or response.created != paths:
                raise RuntimeError(f"Export-Selbsttest {design}: {response.errors}")
            if not paths[0].read_bytes().startswith(b"%PDF"):
                raise RuntimeError("PDF-Selbsttest fehlgeschlagen.")
            from zipfile import ZipFile
            with ZipFile(paths[1]) as archive:
                if archive.testzip() is not None or not any(
                        name.startswith("ppt/charts/chart") and name.endswith(".xml")
                        for name in archive.namelist()):
                    raise RuntimeError("PPTX-Selbsttest fehlgeschlagen.")
    if sys.stdout is not None:
        print("SELF-TEST OK: GUI, CSV/XLSX, PDF und PPTX (Neutral und DHZC).")
    return 0


if __name__ == "__main__":
    if "--self-test" in sys.argv:
        sys.exit(build_self_test())
    sys.exit(main())
