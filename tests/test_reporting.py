import csv
import tempfile
import unittest
from dataclasses import replace
from io import BytesIO
from pathlib import Path

from openpyxl import load_workbook
from pptx import Presentation

from controlling_analyzer.analytics import ReportConfig, build_standard_report
from controlling_analyzer.importers import import_csv
from controlling_analyzer.gui_workflow import create_reports
from controlling_analyzer.report_plan import CustomReportOptions, build_report_pages, _text_pages
from controlling_analyzer.reporting import export_pdf, export_pptx
from controlling_analyzer.validation import ImportValidationError


def synthetic_report(directory):
    path = Path(directory) / "synthetic.csv"
    rows = [
        ["Teststation A", "Material", "001 / Verbrauchsmaterial mit besonders langer Produktbezeichnung zur Layoutprüfung", "1", "35000,12", "12500,10", "21000"],
        ["Teststation A", "Material", "002 / Korrekturposten", "2", "-500,10", "", "-250"],
        ["Teststation A", "Medikamente", "003 / Beispielpräparat", "3", "16000", "19000", "25000"],
        ["Teststation B", "Material", "001 / Variante", "4", "8200", "21000", "14000"],
        ["Teststation B", "Medikamente", "004 / Präparat 2", "5", "7000", "", "8000"],
        ["Nicht im Bericht", "Medikamente", "999 / Nicht auswählen", "6", "9000000", "", ""],
    ]
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, delimiter=";")
        writer.writerow(["Kostenstelle", "Kostenart", "CO-Belegzeilentext", "CO-Belegnummer", "Jan", "Feb", "Apr"])
        writer.writerows(rows)
    result = import_csv(path, year=2025)
    return build_standard_report(result, ReportConfig(("Teststation A", "Teststation B")), station_aliases={})


class ReportingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.directory = Path(cls.tmp.name)
        cls.report = synthetic_report(cls.directory)
        cls.pages = build_report_pages(cls.report)
        cls.pdf = export_pdf(cls.report, cls.directory / "report.pdf")
        cls.pptx = export_pptx(cls.report, cls.directory / "report.pptx")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_fixed_rank_and_missing_months(self):
        series = next(p.chart.series[0] for p in self.pages if p.title == "Gesamtkosten im Monatsverlauf")
        self.assertEqual(series.cents, (6570002, 5250010, None, 6775000))
        top = next(p.chart for p in self.pages if p.title == "Top 10 über alle Kostenarten")
        self.assertEqual(top.series[0].cents, tuple(i.total_cents for i in self.report.group.top(10)))
        self.assertTrue(all("Nicht auswählen" not in str(p) for p in self.pages))

    def test_pdf_output(self):
        self.assertTrue(self.pdf.read_bytes().startswith(b"%PDF-"))
        # ReportLab emits one /Type /Page per page (not /Pages).
        import re
        self.assertEqual(len(re.findall(rb"/Type /Page\b", self.pdf.read_bytes())), len(self.pages))

    def test_powerpoint_native_charts_and_embedded_data(self):
        prs = Presentation(self.pptx)
        self.assertEqual(len(prs.slides), len(self.pages))
        self.assertAlmostEqual(prs.slide_width / prs.slide_height, 16 / 9)
        for slide, page in zip(prs.slides, self.pages):
            charts = [sh.chart for sh in slide.shapes if sh.has_chart]
            self.assertEqual(len(charts), int(page.chart is not None))
            if not charts:
                continue
            chart = charts[0]
            self.assertEqual(tuple(c.label for c in chart.plots[0].categories), page.chart.categories)
            workbook = chart.part.chart_workbook.xlsx_part.blob
            ws = load_workbook(BytesIO(workbook), data_only=True).active
            for col, expected in enumerate(page.chart.series, 2):
                actual = tuple(ws.cell(row + 2, col).value for row in range(len(page.chart.categories)))
                self.assertEqual(actual, tuple(None if v is None else v / 100 for v in expected.cents))
                self.assertEqual(tuple(chart.series[col - 2].values), actual)
            self.assertTrue(ws.cell(len(page.chart.categories) + 3, 1).value.startswith("Quelle:"))
            if page.chart.kind == "line":
                self.assertIn('dispBlanksAs val="gap"', chart._chartSpace.xml)
            if len(page.chart.series) > 1:
                self.assertTrue(chart.has_legend)
                self.assertFalse(chart.legend.include_in_layout)

    def test_prevent_overwrite_and_invalid_report(self):
        existing = self.pdf.read_bytes()
        with self.assertRaises(FileExistsError):
            export_pdf(self.report, self.pdf)
        self.assertEqual(existing, self.pdf.read_bytes())
        bad = replace(self.report, group=replace(self.report.group, monthly_cents=(0, 0, 0)))
        target = self.directory / "invalid.pptx"
        with self.assertRaises(ImportValidationError):
            export_pptx(bad, target)
        self.assertFalse(target.exists())

    def test_exact_period_and_station_titles(self):
        self.assertIn("Teststation A", self.pages[0].lines)
        self.assertIn("Teststation B", self.pages[0].lines)
        self.assertTrue(any("Teststation A | Material" == p.scope for p in self.pages))
        self.assertTrue(any(p.title.startswith("Datenqualität") for p in self.pages))
        self.assertEqual(len([p for p in self.pages if p.title.startswith("Monatsverlauf | Rang")]),
                         sum(len(c.top(10)) for s in self.report.stations for c in s.categories))

    def test_profiles_keep_same_total_and_reduce_detail(self):
        management = build_report_pages(self.report, "management")
        standard = build_report_pages(self.report, "standard")
        detail = build_report_pages(self.report, "detail")
        self.assertLess(len(management), len(standard))
        self.assertLess(len(standard), len(detail))
        self.assertEqual(management[0].metric, standard[0].metric)
        self.assertEqual(standard[0].metric, detail[0].metric)
        self.assertFalse(any(p.title.startswith("Monatsverlauf | Rang") for p in standard))
        self.assertTrue(any(p.title == "Stationskosten im Vergleich" for p in management))
        self.assertTrue(all(any(p.title.startswith("Datenqualität") for p in pages) for pages in (management, standard, detail)))
        with self.assertRaises(ValueError):
            build_report_pages(self.report, "unknown")

    def test_custom_scope_and_section_selection(self):
        for mode, expected in (("group", ("Stationsgruppe (2 Kostenstellen)",)),
                               ("stations", ("Teststation A", "Teststation B")),
                               ("both", ("Stationsgruppe (2 Kostenstellen)", "Teststation A", "Teststation B"))):
            with self.subTest(mode=mode):
                options = CustomReportOptions(scope=mode, overview=False, rankings=False)
                pages = build_report_pages(self.report, "custom", options=options)
                self.assertEqual(tuple(p.scope for p in pages if p.chart), expected)
                self.assertTrue(all(p.chart.kind == "line" for p in pages if p.chart))
                self.assertFalse(any(p.metric for p in pages))
        with self.assertRaises(ValueError):
            CustomReportOptions(overview=False, monthly=False, rankings=False)

    def test_top_20_and_category_filter_in_pdf_and_powerpoint(self):
        import re
        path = self.directory / "custom_source.csv"
        with path.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.writer(stream, delimiter=";")
            writer.writerow(["Kostenstelle", "Kostenart", "CO-Belegzeilentext", "Jan 2025"])
            for idx in range(1, 23):
                writer.writerow(["A", "Material", f"{idx:03d} / Produkt {idx}", idx])
            writer.writerow(["A", "Medikamente", "099 / Abgewählt", 50000])
        result = import_csv(path)
        config = ReportConfig(("A",), cost_types=("Material",))
        options = CustomReportOptions(scope="both", top_n=20, monthly=False)
        report = build_standard_report(result, config, station_aliases={})
        pages = build_report_pages(report, "custom", options=options)
        self.assertIn("Material", pages[0].lines)
        overview = [p for p in pages if p.title == "Kostenübersicht"]
        self.assertEqual(len(overview), 1)
        self.assertEqual(overview[0].metric, "253,00 EUR")
        ranking = [p for p in pages if p.title.startswith("Top 20")]
        self.assertEqual([len(p.chart.categories) for p in ranking], [10, 10])
        self.assertTrue(ranking[1].chart.categories[0].startswith("11. "))
        self.assertEqual(tuple(x for p in ranking for x in p.chart.series[0].cents),
                         tuple(i * 100 for i in range(22, 2, -1)))
        self.assertFalse(any(p.chart.kind == "line" for p in pages if p.chart))
        pdf, pptx = (self.directory / "individuell.pdf", self.directory / "individuell.pptx")
        response = create_reports(result, config, (pdf, pptx), profile="custom", design="dhzc", options=options)
        self.assertEqual(response.errors, ())
        self.assertEqual(response.created, (pdf, pptx))
        slides = Presentation(pptx).slides
        self.assertEqual(len(re.findall(rb"/Type /Page\b", pdf.read_bytes())), len(slides))
        self.assertEqual(len(slides), len(pages) + 1)
        exported = [sh.chart for slide in slides for sh in slide.shapes if sh.has_chart]
        self.assertEqual(tuple(x for chart in exported[-2:] for x in chart.series[0].values),
                         tuple(range(22, 2, -1)))

    def test_dhzc_template_preserved(self):
        path = self.directory / "dhzc.pptx"
        pdf = self.directory / "dhzc.pdf"
        pages = build_report_pages(self.report, "management")
        export_pptx(self.report, path, design="dhzc", profile="management")
        export_pdf(self.report, pdf, design="dhzc", profile="management")
        prs = Presentation(path)
        self.assertEqual(len(prs.slides), len(pages) + 1)
        self.assertEqual(prs.slides[0].slide_layout.name, "Titelfolie_Motiv3")
        for slide, page in zip(list(prs.slides)[1:], pages):
            self.assertEqual(slide.slide_layout.name, "Textfolie 1-spaltig")
            self.assertEqual(slide.shapes.title.text, page.title)
            self.assertGreater(slide.shapes.title.width, 0)
            charts = [sh.chart for sh in slide.shapes if sh.has_chart]
            self.assertEqual(len(charts), int(page.chart is not None))
            if charts:
                self.assertEqual(tuple(charts[0].series[0].values), tuple(None if v is None else v / 100 for v in page.chart.series[0].cents))
        import re
        self.assertEqual(len(re.findall(rb"/Type /Page\b", pdf.read_bytes())), len(prs.slides))

    def test_management_remaining_categories_reconcile(self):
        path = self.directory / "many_categories.csv"
        with path.open("w", encoding="utf-8", newline="") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow(["Kostenstelle", "Kostenart", "CO-Belegzeilentext", "CO-Belegnummer", "Jan"])
            for idx in range(13):
                w.writerow(["A", f"Kategorie {idx}", f"{idx:03d} / Produktname mit einer längeren Bezeichnung", idx, idx + 1])
        report = build_standard_report(import_csv(path, year=2025))
        pages = build_report_pages(report, "management")
        chart = next(p.chart for p in pages if p.title == "Wesentliche Kostenarten")
        self.assertEqual(len(chart.categories), 10)
        self.assertEqual(chart.categories[-1], "Übrige Kostenarten (4)")
        self.assertEqual(sum(chart.series[0].cents), report.group.total_cents)
        top = next(p.chart for p in pages if p.title == "Top 10 über alle Kostenarten")
        self.assertTrue(any("\n" in label for label in top.categories))
        self.assertFalse(any(p.title == "Bezeichnungen zum Diagramm" for p in pages))

    def test_six_station_management_summary_and_compare(self):
        path = self.directory / "six_stations.csv"
        centers = tuple(f"Teststation {i} (Intensivbereich)" for i in range(1, 7))
        with path.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.writer(stream, delimiter=";")
            writer.writerow(["Kostenstelle", "Kostenart", "CO-Belegzeilentext", "Jan 2025", "Feb 2025"])
            for idx, name in enumerate(centers, 1):
                writer.writerow([name, "Material", "001 / Testprodukt", idx, 2 * idx])
        report = build_standard_report(import_csv(path), ReportConfig(centers), station_aliases={})
        pages = build_report_pages(report, "management")
        self.assertTrue(all(center in pages[0].lines for center in centers))
        self.assertEqual(len([p for p in pages if p.title.startswith("Controlling-Managementbericht")]), 1)
        comparison = [p for p in pages if p.title.startswith("Stationskosten im Vergleich")]
        self.assertEqual([len(p.chart.series) for p in comparison], [3, 3])
        self.assertEqual([p.title for p in comparison],
                         ["Stationskosten im Vergleich (1/2)", "Stationskosten im Vergleich (2/2)"])
        series = tuple(s for p in comparison for s in p.chart.series)
        self.assertEqual(tuple(s.label for s in series), centers)
        self.assertEqual(tuple(sum(column) for column in zip(*(s.cents for s in series))),
                         report.group.monthly_cents)
        pdf = export_pdf(report, self.directory / "six-stations.pdf", profile="management", design="dhzc")
        pptx = export_pptx(report, self.directory / "six-stations.pptx", profile="management", design="dhzc")
        prs = Presentation(pptx)
        self.assertEqual(len(prs.slides), len(pages) + 1)
        import re
        self.assertEqual(len(re.findall(rb"/Type /Page\b", pdf.read_bytes())), len(prs.slides))

    def test_pagination_avoids_single_line_continuations(self):
        lines = [f"Zeile {i}" for i in range(14)]
        pages = _text_pages("Test", "Test", lines)
        self.assertEqual(len(pages), 2)
        self.assertGreaterEqual(len(pages[-1].lines), 3)
        self.assertEqual([line for page in pages for line in page.lines], lines)
        metric = _text_pages("Test", "Test", lines, metric="123 EUR")
        self.assertLessEqual(len(metric[0].lines), 10)
        self.assertGreaterEqual(len(metric[-1].lines), 3)
        self.assertEqual([line for page in metric for line in page.lines], lines)

    def test_single_station_comparison_identifies_scope(self):
        result = import_csv(self.directory / "synthetic.csv", year=2025)
        report = build_standard_report(result, ReportConfig(("Teststation A",)), station_aliases={})
        page = next(p for p in build_report_pages(report, "management")
                    if p.title == "Stationskosten im Monatsverlauf")
        self.assertEqual(page.scope, "Teststation A")


if __name__ == "__main__":
    unittest.main()
