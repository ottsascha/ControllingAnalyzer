"""Headless end-to-end Qt smoke tests; no user data required."""
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from openpyxl import load_workbook
from pptx import Presentation

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication
    from controlling_analyzer.gui import ArticleAnalysisDialog, MainWindow, checked_values
except ImportError:
    QApplication = None

from controlling_analyzer.models import Period
from test_gui_workflow import write_source


@unittest.skipIf(QApplication is None, "PySide6-Essentials nicht installiert")
class GuiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.source = Path(self.tmp.name) / "input.csv"
        self.window = MainWindow()
        self.window.show()
        self.addCleanup(self.window.close)
        warnings = patch("controlling_analyzer.gui.QMessageBox.warning")
        self.warnings = warnings.start()
        self.addCleanup(warnings.stop)

    def wait(self):
        for _ in range(1500):
            self.app.processEvents()
            if self.window.job is None:
                return
            time.sleep(0.01)
        self.fail("GUI-Auftrag nicht beendet")

    def test_import_selection_and_pdf(self):
        write_source(self.source, ("Jan 2025", "Mrz 2025"), ("A", "B"))
        self.window.start_import(self.source)
        self.wait()
        self.assertIn("GELB", self.window.quality_badge.text())
        self.assertEqual(checked_values(self.window.centers), ("A", "B"))
        self.assertEqual(checked_values(self.window.months), (Period(2025, 1), Period(2025, 3)))
        self.assertTrue(self.window.export_button.isEnabled())
        self.window.check_all(self.window.centers, False)
        self.assertFalse(self.window.export_button.isEnabled())
        self.window.check_all(self.window.centers, True)
        self.window.pptx.setChecked(False)
        self.window.start_export()
        self.wait()
        self.assertTrue(self.window.open_pdf.isEnabled(), self.window.status.text())
        self.assertFalse(self.window.open_pptx.isEnabled())
        self.assertTrue((self.source.parent / "Controlling_Bericht.pdf").is_file())

    def test_red_blocks_and_clears_previous_result(self):
        write_source(self.source, ("Jan 2025", "Mrz 2025"))
        self.window.start_import(self.source)
        self.wait()
        self.assertTrue(self.window.export_button.isEnabled())
        self.assertTrue(self.window.quality_explanation.isVisible())
        self.assertNotIn("Jahresvergleich", self.window.quality_explanation.text())
        self.source.write_text("invalid data", encoding="utf-8")
        self.window.start_import(self.source)
        self.wait()
        self.assertIn("ROT", self.window.quality_badge.text())
        self.assertFalse(self.window.quality_explanation.isVisible())
        self.assertFalse(self.window.export_button.isEnabled())
        self.assertFalse(self.window.article_button.isEnabled())
        self.assertEqual(self.window.centers.count(), 0)

    def test_article_analysis_reuses_scope_and_requires_confirmed_hits(self):
        self.source.write_text(
            "Kostenstelle;Kostenart;CO-Belegzeilentext;Jan 2025;Mrz 2025;Jan 2026\n"
            "WD1i;Medikamente;001 / Albumin 20 %;10,01;0;200\n"
            "WD1i;Medikamente;001 / Humanalbumin;-0,01;;\n"
            "WD1i;Medikamente;002 / Albumin 5 %;20;;\n"
            "WD2i;Medikamente;001 / Albumin 20 %;40;;\n",
            encoding="utf-8",
        )
        self.window.start_import(self.source)
        self.wait()
        self.assertFalse(self.window.article_button.isEnabled())
        self.window.year.setCurrentIndex(self.window.year.findData(2025))
        self.window.centers.item(1).setCheckState(Qt.CheckState.Unchecked)
        self.window.folder.clear()
        self.assertFalse(self.window.export_button.isEnabled())
        self.assertTrue(self.window.article_button.isEnabled())
        self.window.article_button.click()
        dialog = self.window.findChild(ArticleAnalysisDialog)
        self.addCleanup(dialog.close)
        self.assertTrue(dialog.isVisible())
        self.assertFalse(dialog.export_button.isEnabled())
        self.assertEqual(dialog.months.checked(), tuple(Period(2025, m) for m in (1, 2, 3)))
        dialog.query.setText("Albumin")
        dialog.search_button.click()
        self.assertEqual(dialog.hits.count(), 2)
        self.assertIn("001 / Albumin 20 %", dialog.hits.item(0).text())
        self.assertFalse(dialog.calculate_button.isEnabled())
        dialog.hits.item(0).setCheckState(Qt.CheckState.Checked)
        dialog.calculate_button.click()
        self.assertEqual([dialog.table.item(i, 1).text() for i in range(3)], ["10,00 EUR", "–", "0,00 EUR"])
        self.assertEqual(dialog.table.item(1, 2).text(), "Fehlt im Export")
        self.assertEqual(dialog.total.text(), "Summe der verfügbaren Monate · 10,00 EUR")
        self.assertTrue(dialog.export_button.isEnabled())
        dialog.hits.item(1).setCheckState(Qt.CheckState.Checked)
        self.assertEqual(dialog.table.rowCount(), 0)
        self.assertFalse(dialog.export_button.isEnabled())
        dialog.calculate_button.click()
        self.assertTrue(dialog.total.text().endswith("30,00 EUR"))

        excel, pdf, powerpoint = dialog.export_button.menu().actions()
        self.assertEqual([action.text() for action in (excel, pdf, powerpoint)],
                         ["Excel …", "PDF …", "PowerPoint …"])
        export_path = self.source.parent / "Albumin.xlsx"
        with patch("controlling_analyzer.gui.QFileDialog.getSaveFileName",
                   return_value=(str(export_path.with_suffix("")), "")):
            excel.trigger()
            self.assertIn("Albumin.xlsx", dialog.export_status.text())
            original_bytes = export_path.read_bytes()
            excel.trigger()
        self.warnings.assert_called_once()
        self.assertEqual(export_path.read_bytes(), original_bytes)
        workbook = load_workbook(export_path)
        self.addCleanup(workbook.close)
        self.assertEqual(list(workbook["Monatskosten"].values), [
            ("Monat", "Nettokosten (EUR)", "Datenlage"),
            ("2025-01", 30, None), ("2025-02", None, "Fehlt im Export"), ("2025-03", 0, None),
            ("Summe der verfügbaren Monate", 30, None),
        ])
        self.assertEqual(list(workbook["Auswahl"].values)[1:], [
            ("WD1i", None, "001", "001 / Albumin 20 %"),
            (None, None, "002", "002 / Albumin 5 %"),
        ])

        for action, suffix in ((pdf, ".pdf"), (powerpoint, ".pptx")):
            with patch("controlling_analyzer.gui.QFileDialog.getSaveFileName",
                       return_value=(str(export_path.with_suffix("")), "")) as save:
                action.trigger()
            self.assertTrue(save.call_args.args[2].endswith(suffix))
            self.assertIn(f"Albumin{suffix}", dialog.export_status.text())
        self.assertTrue(export_path.with_suffix(".pdf").read_bytes().startswith(b"%PDF-"))
        slides = Presentation(export_path.with_suffix(".pptx")).slides
        self.assertEqual(len(slides), 2)
        table = next(shape.table for shape in slides[0].shapes if shape.has_table)
        self.assertEqual([[cell.text for cell in row.cells] for row in table.rows], [
            ["Monat", "Nettokosten", "Datenlage"],
            ["2025-01", "30,00 EUR", ""], ["2025-02", "–", "Fehlt im Export"],
            ["2025-03", "0,00 EUR", ""], ["Summe der verfügbaren Monate", "30,00 EUR", ""],
        ])
        selection_text = [shape.text for shape in slides[1].shapes if shape.has_text_frame]
        self.assertTrue({"WD1i", "001 / Albumin 20 %", "002 / Albumin 5 %"} <= set(selection_text))
        self.warnings.assert_called_once()
        dialog.query.setText("002")
        self.assertEqual(dialog.table.rowCount(), 0)
        self.assertFalse(dialog.calculate_button.isEnabled())
        self.assertFalse(dialog.export_button.isEnabled())
        self.assertFalse(dialog.export_status.isVisible())
        dialog.back_button.click()
        self.assertFalse(dialog.isVisible())
        self.assertTrue(self.window.isVisible())
        self.assertEqual(checked_values(self.window.centers), ("WD1i",))

    def test_multiple_years_require_choice(self):
        write_source(self.source, ("Jan 2025", "Feb 2026"))
        self.window.start_import(self.source)
        self.wait()
        self.assertTrue(self.window.quality_explanation.isVisible())
        self.assertIn("gesamte Datei", self.window.quality_explanation.text())
        self.assertIn("dieselben Monate", self.window.quality_explanation.text())
        self.assertIsNone(self.window.year.currentData())
        self.assertFalse(self.window.export_button.isEnabled())
        self.window.year.setCurrentIndex(self.window.year.findData(2025))
        self.assertEqual(checked_values(self.window.months), (Period(2025, 1),))
        self.assertTrue(self.window.export_button.isEnabled())
        self.assertTrue(self.window.quality_explanation.isVisible())

    def test_custom_profile_controls_and_export(self):
        from zipfile import ZipFile

        self.source.write_text(
            "Kostenstelle;Kostenart;CO-Belegzeilentext;Jan 2025\n"
            "A;Material;001 / Produkt;10\nA;Medikamente;002 / Präparat;30\n",
            encoding="utf-8",
        )
        self.window.start_import(self.source)
        self.wait()
        self.assertFalse(self.window.custom_box.isVisible())
        self.window.profile.setCurrentIndex(self.window.profile.findData("custom"))
        self.assertTrue(self.window.custom_box.isVisible())
        self.assertEqual(set(checked_values(self.window.cost_types)), {"Material", "Medikamente"})
        self.window.check_all(self.window.cost_types, False)
        self.assertFalse(self.window.export_button.isEnabled())
        self.window.profile.setCurrentIndex(self.window.profile.findData("standard"))
        self.assertTrue(self.window.export_button.isEnabled())
        self.window.profile.setCurrentIndex(self.window.profile.findData("custom"))
        for i in range(self.window.cost_types.count()):
            item = self.window.cost_types.item(i)
            if item.text() == "Material":
                item.setCheckState(Qt.CheckState.Checked)
        self.window.overview.setChecked(False)
        self.window.monthly.setChecked(False)
        self.window.rankings.setChecked(False)
        self.assertFalse(self.window.export_button.isEnabled())
        self.window.rankings.setChecked(True)
        self.window.top_n.setCurrentIndex(self.window.top_n.findData(3))
        self.window.pdf.setChecked(False)
        self.window.start_export()
        self.wait()
        self.assertTrue(self.window.open_pptx.isEnabled(), self.window.status.text())
        with ZipFile(self.source.parent / "Controlling_Bericht.pptx") as archive:
            slides = b"".join(archive.read(p) for p in archive.namelist()
                              if p.startswith("ppt/slides/slide") and p.endswith(".xml"))
        self.assertIn(b"Top 3 Positionen", slides)

    def test_year_prompt(self):
        write_source(self.source, ("Jan",))
        with patch("controlling_analyzer.gui.QInputDialog.getInt", return_value=(2024, True)):
            self.window.start_import(self.source)
            self.wait()
        self.assertEqual(self.window.year.currentData(), 2024)

    def test_missing_dhzc_selection_is_unchanged(self):
        write_source(self.source, ("Jan 2025",))
        self.window.start_import(self.source)
        self.wait()
        with patch("controlling_analyzer.gui.QMessageBox.warning") as warn:
            self.window.select_dhzc()
        self.assertEqual(checked_values(self.window.centers), ("A", "B"))
        warn.assert_called_once()

    def test_selectors_have_separate_geometry_and_all_months(self):
        source_months = tuple(f"2025-{month:02}" for month in range(1, 13))
        write_source(self.source, source_months, tuple(f"Station {i}" for i in range(6)))
        self.window.start_import(self.source)
        self.wait()
        self.assertEqual(len(self.window.months.boxes), 12)
        self.assertEqual(len(checked_values(self.window.months)), 12)
        self.window.check_all(self.window.months, False)
        self.assertFalse(self.window.export_button.isEnabled())
        self.window.check_all(self.window.months, True)
        self.assertTrue(self.window.export_button.isEnabled())
        for width, height in ((1100, 800), (900, 600)):
            self.window.resize(width, height)
            self.app.processEvents()
            for above, below in ((self.window.center_all, self.window.centers),
                                 (self.window.month_all, self.window.months)):
                self.assertLess(above.geometry().bottom(), below.geometry().top())
            six_rows = sum(self.window.centers.sizeHintForRow(i) for i in range(6))
            self.assertGreaterEqual(self.window.centers.height(), six_rows)
