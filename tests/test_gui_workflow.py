import csv
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from controlling_analyzer.analytics import ReportConfig
from controlling_analyzer.gui_workflow import load_source, output_paths, create_reports
from controlling_analyzer.models import Period


def write_source(path, months=("Jan 2025", "Mrz 2025"), centers=("A", "B")):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, delimiter=";")
        writer.writerow(["Kostenstelle", "Kostenart", "CO-Belegzeilentext", *months])
        for i, center in enumerate(centers):
            writer.writerow([center, "Medikamente", f"{i+1} / Produkt {i+1}", *["12,34"] * len(months)])


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name)
        self.source = self.folder / "source.csv"
        write_source(self.source)

    def test_import_passes_warnings_and_actual_metadata(self):
        response = load_source(self.source)
        self.assertEqual(response.assessment.quality.status, "GELB")
        self.assertEqual(response.assessment.result.source_cost_centers, ("A", "B"))
        self.assertEqual(response.assessment.result.periods, (Period(2025, 1), Period(2025, 3)))

    def test_bad_output_name(self):
        for name in ("", "..", "sub/report", "a\\b", "report.pdf"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                output_paths(self.folder, name, ("pdf",))

    def test_existing_file_never_overwritten(self):
        path = self.folder / "report.pdf"
        path.write_bytes(b"existing")
        with self.assertRaises(FileExistsError):
            output_paths(self.folder, "report", ("pdf", "pptx"))
        self.assertEqual(path.read_bytes(), b"existing")

    def test_actual_dual_export(self):
        from openpyxl import Workbook
        path = self.folder / "raw.xlsx"
        workbook = Workbook()
        ws = workbook.active
        ws.append(["Exportdatum", "08.12.2026"])
        ws.cell(18, 1, "Kostenstelle")
        ws.cell(18, 2, "Kostenart")
        ws.cell(18, 3, "CO-Belegzeilentext")
        ws.cell(18, 4, "Jan 2025")
        ws.append(["Chirurgie A", "Material", "1 / Produkt", 12.34])
        ws.append(["Chirurgie B", "Material", "1 / Produkt", 23.45])
        workbook.save(path)
        workbook.close()
        assessment = load_source(path).assessment
        self.assertEqual(assessment.quality.status, "GRÜN")
        result = assessment.result
        self.assertEqual(result.source_cost_centers, ("Chirurgie A", "Chirurgie B"))
        paths = output_paths(self.folder, "report", ("pdf", "pptx"))
        response = create_reports(result, ReportConfig(("Chirurgie A",), 2025, (Period(2025, 1),)),
                                  paths, profile="management", design="neutral")
        self.assertEqual(response.created, paths)
        self.assertFalse(response.errors)
        self.assertTrue(paths[0].read_bytes().startswith(b"%PDF"))
        self.assertTrue(paths[1].read_bytes().startswith(b"PK"))

    def test_partial_success(self):
        result = load_source(self.source).assessment.result
        paths = output_paths(self.folder, "report", ("pdf", "pptx"))
        with patch("controlling_analyzer.gui_workflow.export_pptx", side_effect=OSError("test failure")):
            response = create_reports(result, ReportConfig(("A",), 2025), paths,
                                      profile="management", design="neutral")
        self.assertEqual(response.created, paths[:1])
        self.assertIn("test failure", response.errors[0])
        self.assertTrue(paths[0].exists())
        self.assertFalse(paths[1].exists())

    def test_multiple_sheets_return_options(self):
        from openpyxl import Workbook
        path = self.folder / "multi.xlsx"
        workbook = Workbook()
        for ws in (workbook.active, workbook.create_sheet("Alternative")):
            ws.append(["Kostenstelle", "Kostenart", "CO-Belegzeilentext", "Jan 2025"])
            ws.append(["A", "M", "1 / Produkt", 12])
        workbook.save(path)
        response = load_source(path)
        self.assertEqual(response.assessment.quality.status, "ROT")
        self.assertEqual(response.sheets, ("Sheet", "Alternative"))
        self.assertIsNotNone(load_source(path, sheet="Alternative").assessment.result)
