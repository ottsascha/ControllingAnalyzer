import csv
import tempfile
import unittest
from dataclasses import replace
from datetime import date
from pathlib import Path

from openpyxl import Workbook

from controlling_analyzer.importers import import_csv, import_file, import_xlsx
from controlling_analyzer.models import Period
from controlling_analyzer.quality import assess_quality
from controlling_analyzer.validation import ImportValidationError


META = ["Kostenstelle", "Kostenart_1", "Kostenart_2", "Kostenart",
        "CO-Belegzeilentext", "CO-Belegnummer"]


class XLSXImportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.file = Path(self.tmp.name) / "synthetic.xlsx"

    def row(self, text="001 / Produkt A", doc=10, center="W1i"):
        return [center, 1, 2, "Material", text, doc]

    def workbook(self, months, rows, *, preamble=False, extra_sheet=False):
        wb = Workbook()
        ws = wb.active
        ws.title = "Export"
        if preamble:
            ws.append(["Exportübersicht"])
        ws.append(META + months)
        for row in rows:
            ws.append(row)
        if extra_sheet:
            wb.create_sheet("Notizen").append(["Nicht importieren"])
        return wb

    def save(self, wb):
        wb.save(self.file)
        wb.close()

    def test_numeric_amounts_metadata_and_extra_sheet(self):
        self.save(self.workbook(
            ["Jan", "Feb", "Mrz"],
            [self.row() + [1234.56, None, None],
             self.row("001 / Produkt B", 11, "WD1i") + [None, -34.56, None],
             self.row("Freitext", 12) + [None, None, 2],
             self.row(doc=13) + [None, None, None]],
            preamble=True, extra_sheet=True,
        ))
        before = self.file.read_bytes()
        r = import_file(self.file, year=2025)
        self.assertEqual(self.file.read_bytes(), before)
        self.assertEqual(r.source_rows, 4)
        self.assertEqual(r.empty_amount_rows, 1)
        self.assertEqual(r.total_cents, 120200)
        self.assertEqual(r.source_sheet, "Export")
        self.assertEqual(r.issues["ignored_worksheets"], 1)
        self.assertEqual(r.bookings[0].source_row, 3)
        self.assertEqual(r.bookings[0].cost_type_1, "1")
        self.assertEqual(r.bookings[0].document_number, "10")
        self.assertEqual(r.bookings[0].material_number, "001")
        self.assertEqual(r.bookings[0].item_key, r.bookings[1].item_key)
        self.assertEqual(r.issues["negative_amounts"], 1)

    def test_date_headers_and_mixed_years(self):
        self.save(self.workbook(
            [date(2025, 1, 1), "2026-Jan", date(2026, 2, 1)],
            [self.row() + [3.1, 2.2, None]],
        ))
        r = import_xlsx(self.file)
        self.assertEqual(r.periods, (Period(2025, 1), Period(2026, 1), Period(2026, 2)))
        self.assertEqual(r.total_cents, 530)
        self.assertEqual(r.totals_by_period[Period(2026, 2)], 0)
        self.assertEqual(r.issues["multiple_month_rows"], 1)

    def test_csv_and_xlsx_equivalent(self):
        rows = [self.row() + [3.7, None],
                self.row("001 / Produkt B", 11) + [None, -0.25],
                self.row("Freitext", 12) + [None, 0]]
        self.save(self.workbook(["Jan", "Feb"], rows))
        csv_file = self.file.with_suffix(".csv")
        with csv_file.open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.writer(f, delimiter=";")
            writer.writerow(META + ["Jan", "Feb"])
            for row in rows:
                writer.writerow(row[:6] + [
                    "" if v is None else str(v).replace(".", ",") for v in row[6:]
                ])
        x = import_xlsx(self.file, year=2025)
        c = import_csv(csv_file, year=2025)
        self.assertEqual(x.bookings, c.bookings)
        self.assertEqual(x.totals_by_period, c.totals_by_period)

    def test_ambiguous_sheet_requires_selection(self):
        wb = self.workbook(["Jan"], [self.row() + [1]])
        second = wb.create_sheet("Zweiter Export")
        second.append(META + ["Jan"])
        second.append(self.row() + [2])
        self.save(wb)
        with self.assertRaises(ImportValidationError) as error:
            import_xlsx(self.file, year=2025)
        self.assertIn("„Export“, Zeile 1", str(error.exception))
        self.assertIn("„Zweiter Export“, Zeile 1", str(error.exception))
        self.assertEqual(import_xlsx(self.file, year=2025, sheet="Zweiter Export").total_cents, 200)

    def test_raw_export_is_equivalent_to_cleaned_export(self):
        months = ["Jan", date(2025, 2, 1)]
        rows = [self.row(center="Chirurgie Nord") + [1234.56, 0],
                self.row(center="Chirurgie Süd", doc=11) + [None, -34.56]]
        clean_path = self.file.with_name("clean.xlsx")
        clean = self.workbook(months, rows)
        clean.save(clean_path)
        clean.close()
        expected = import_xlsx(clean_path, year=2025)
        for preamble in (12, 18, 60):
            with self.subTest(preamble=preamble):
                raw = self.workbook(months, rows)
                ws = raw.active
                ws.insert_rows(1, preamble)
                ws["A1"] = "Erstellt am"
                ws["B1"] = date(2026, 12, 8)
                for column, value in enumerate(META + ["Parameter"], 1):
                    ws.cell(2, column, value)
                ws["A3"] = "Benutzerangabe"
                ws["J3"] = "Exportparameter außerhalb der späteren Tabelle"
                self.save(raw)
                actual = import_xlsx(self.file, year=2025)
                self.assertEqual(
                    [replace(b, source_row=b.source_row - preamble) for b in actual.bookings],
                    expected.bookings,
                )
                self.assertEqual(actual.source_rows, expected.source_rows)
                self.assertEqual(actual.periods, expected.periods)
                self.assertEqual(actual.source_cost_centers, ("Chirurgie Nord", "Chirurgie Süd"))
                self.assertEqual(actual.source_station_period_totals, expected.source_station_period_totals)
                self.assertEqual(actual.totals_by_period, expected.totals_by_period)
                self.assertEqual(actual.total_cents, expected.total_cents)
                with self.assertRaisesRegex(ImportValidationError, "Jahresangabe fehlt"):
                    import_xlsx(self.file)

    def test_header_without_valid_month_is_not_a_candidate(self):
        self.save(self.workbook(["2025-13"], [self.row() + [4]]))
        with self.assertRaisesRegex(ImportValidationError, "mindestens eine gültige Monatsspalte"):
            import_xlsx(self.file, year=2025)

    def test_sap_raw_export_with_split_month_headers_and_result_rows(self):
        wb = Workbook()
        ws = wb.active
        ws.append(["Exportdatum", date(2026, 12, 8)])
        ws.append([None] * 7 + ["Betrag", "Betrag"])
        ws.append([None] * 6 + ["KalJahr/Monat", "12.2024", "01.2025"])
        ws.append(["Hierarchie-Ebene 5", "Kostenstelle der Charité", None,
                   "Kostenart", None, "CO-Belegzeilentext", "CO-Belegnummer", "EUR", "EUR"])
        ws.merge_cells("B4:C4")
        ws.merge_cells("D4:E4")
        ws.append(["Sachaufwand", "Station A", "001", "660000", "Arzneimittel",
                   "001 / Ergebnis eines Tests", "00001", 123.45, None])
        ws.append(["Sachaufwand", "Station A", "001", "660000", "Arzneimittel",
                   "001 / Ergebnis eines Tests", "Ergebnis", "=SUM(H5)", None])
        ws.append(["Sachaufwand", "Station A", "001", "660010", "Verbrauchsmaterial",
                   "002 / Material", "00002", None, -23.45])
        ws.append(["Sachaufwand", "Station A", "001", "660010", "Verbrauchsmaterial",
                   "Ergebnis", None, None, -23.45])
        ws.merge_cells("F8:G8")
        ws.append(["Sachaufwand", "Station A", "001", "Ergebnis", None, None, None, 123.45, -23.45])
        ws.append(["Sachaufwand", "Ergebnis", None, None, None, None, None, 123.45, -23.45])
        ws.append(["Gesamtergebnis", None, None, None, None, None, None, 123.45, -23.45])
        self.save(wb)

        result = import_xlsx(self.file)
        self.assertEqual(result.periods, (Period(2024, 12), Period(2025, 1)))
        self.assertEqual(result.source_rows, 2)
        self.assertEqual([b.source_row for b in result.bookings], [5, 7])
        self.assertEqual(result.source_cost_centers, ("Station A",))
        self.assertEqual(result.source_cost_types, ("Arzneimittel", "Verbrauchsmaterial"))
        self.assertEqual(result.bookings[0].cost_type_2, "660000")
        self.assertEqual(result.bookings[0].document_number, "00001")
        self.assertEqual(result.total_cents, 10000)
        self.assertEqual(result.source_station_period_totals, {
            ("Station A", Period(2024, 12)): 12345,
            ("Station A", Period(2025, 1)): -2345,
        })
        self.assertEqual(result.issues["skipped_summary_rows"], 5)
        quality = assess_quality(result)
        self.assertTrue(quality.can_generate_report)
        self.assertEqual(next(f.count for f in quality.findings if f.code == "skipped_summary_rows"), 5)

    def test_ambiguous_headers_on_the_same_sheet_report_both_rows(self):
        wb = self.workbook(["Jan"], [self.row() + [1]])
        wb.active.cell(72, 1, "Kostenstelle")
        for column, value in enumerate((META + ["Jan"])[1:], 2):
            wb.active.cell(72, column, value)
        self.save(wb)
        with self.assertRaises(ImportValidationError) as error:
            import_xlsx(self.file, year=2025, sheet="Export")
        self.assertIn("„Export“, Zeile 1", str(error.exception))
        self.assertIn("„Export“, Zeile 72", str(error.exception))

    def test_formula_rejected(self):
        self.save(self.workbook(["Jan"], [self.row() + ["=1+2"]]))
        with self.assertRaises(ImportValidationError):
            import_xlsx(self.file, year=2025)

    def test_error_cell_rejected(self):
        self.save(self.workbook(["Jan"], [self.row() + ["#DIV/0!"]]))
        with self.assertRaises(ImportValidationError):
            import_xlsx(self.file, year=2025)

    def test_fractional_cent_rejected(self):
        self.save(self.workbook(["Jan"], [self.row() + [1.234]]))
        with self.assertRaises(ImportValidationError):
            import_xlsx(self.file, year=2025)

    def test_text_amounts_and_blank_cells(self):
        self.save(self.workbook(["Jan", "Feb"], [self.row() + ["1.234,56"]]))
        r = import_xlsx(self.file, year=2025)
        self.assertEqual(r.total_cents, 123456)
        self.assertEqual(len(r.bookings), 1)

    def test_extra_data_outside_header_rejected(self):
        self.save(self.workbook(["Jan"], [self.row() + [1, 2]]))
        with self.assertRaises(ImportValidationError):
            import_xlsx(self.file, year=2025)

    def test_invalid_numeric_identifier_rejected(self):
        self.save(self.workbook(["Jan"], [self.row(doc=1.5) + [1]]))
        with self.assertRaises(ImportValidationError):
            import_xlsx(self.file, year=2025)

    def test_year_assignment_for_repeated_month(self):
        self.save(self.workbook(["Jan", "Jan"], [self.row() + [1, 2]]))
        with self.assertRaises(ImportValidationError):
            import_xlsx(self.file, year=2025)
        r = import_xlsx(self.file, year=2025, column_years={8: 2026})
        self.assertEqual(r.periods, (Period(2025, 1), Period(2026, 1)))

    def test_explicit_sum_column_rejected(self):
        self.save(self.workbook(["Jan", "Gesamt"], [self.row() + [1, 1]]))
        with self.assertRaises(ImportValidationError):
            import_xlsx(self.file, year=2025)

    def test_missing_sheet_and_unrecognized_format(self):
        self.save(self.workbook(["Jan"], [self.row() + [1]]))
        with self.assertRaises(ImportValidationError):
            import_xlsx(self.file, year=2025, sheet="Fehlt")
        with self.assertRaises(ImportValidationError):
            import_file(self.file.with_suffix(".xls"), year=2025)
