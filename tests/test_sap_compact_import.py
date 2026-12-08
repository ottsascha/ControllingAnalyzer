import csv
import tempfile
import unittest
from io import StringIO
from pathlib import Path

from openpyxl import Workbook

from controlling_analyzer.importers import import_csv, import_xlsx
from controlling_analyzer.models import Period
from controlling_analyzer.validation import ImportValidationError


HEADER = [
    ["", "", "", "", "", "Measures", "Betrag", ""],
    ["", "", "", "", "", "KalJahr/Monat", "12.2025", "01.2026"],
    ["", "", "", "", "", "Kalenderjahr", "2025", "2026"],
    ["", "", "", "", "", "Kalendermonat", "DEC", "JAN"],
    ["Kostenstelle der Charité", "", "Kostenart", "", "CO-Belegzeilentext", "CO-Belegnummer", "EUR", "EUR"],
]

ROWS = [
    ["Station A", "00001", "0101", "Arzneimittel, H", "001 / Produkt A", "00011", "12,34", ""],
    ["", "", "", "", "", "00012", "", "-2,00"],
    ["", "", "", "", "", "Totals", "12,34", "-2,00"],
    ["", "", "", "", "002 / Produkt B", "00013", "", "3,00"],
    ["", "", "", "", "Totals", "", "12,34", "1,00"],
    ["", "", "0102", "Material", "003 / Produkt C", "00014", "", "4,00"],
    ["", "", "Totals", "", "", "", "12,34", "5,00"],
    ["Station B", "00002", "0101", "Arzneimittel, H", "001 / Produkt A", "00015", "", "5,00"],
    ["Totals", "", "", "", "", "", "12,34", "10,00"],
]


class CompactSAPImportTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)

    def write_csv(self, rows, *, wrap_rows=False, header=HEADER):
        path = self.folder / "sap.csv"
        with path.open("w", encoding="utf-8-sig", newline="") as file:
            writer = csv.writer(file)
            writer.writerows(header)
            for row in rows:
                if wrap_rows:
                    inner = StringIO(newline="")
                    csv.writer(inner).writerow(row)
                    writer.writerow([inner.getvalue().removesuffix("\r\n")])
                else:
                    writer.writerow(row)
        return path

    def write_xlsx(self, rows):
        path = self.folder / "sap.xlsx"
        wb = Workbook()
        ws = wb.active
        ws.title = "CO-Einzelposten V2.0"
        ws.append(["Exportinformation"])
        for row in HEADER:
            ws.append([value or None for value in row])
        for row in rows:
            ws.append([value or None for value in row[:6]]
                      + [float(value.replace(",", ".")) if value else None for value in row[6:]])
        wb.create_sheet("Information on Query").append(["Technical Information"])
        wb.save(path)
        wb.close()
        return path

    def test_grouped_xlsx_and_csv_with_or_without_row_wrapping(self):
        xlsx = import_xlsx(self.write_xlsx(ROWS))
        for wrapped in (False, True):
            with self.subTest(wrapped=wrapped):
                result = import_csv(self.write_csv(ROWS, wrap_rows=wrapped))
                self.assertEqual(result.periods, (Period(2025, 12), Period(2026, 1)))
                self.assertEqual(result.source_rows, 5)
                self.assertEqual(result.source_amount_cells, 5)
                self.assertEqual(result.total_cents, 2234)
                self.assertEqual(result.issues["skipped_summary_rows"], 4)
                self.assertEqual(result.source_cost_centers, ("Station A", "Station B"))
                self.assertEqual(result.source_station_period_totals, {
                    ("Station A", Period(2025, 12)): 1234,
                    ("Station A", Period(2026, 1)): 500,
                    ("Station B", Period(2026, 1)): 500,
                })
                self.assertEqual(result.bookings[1].item_key, ("material", "001"))
                self.assertEqual(result.bookings[1].document_number, "00012")
                self.assertEqual([b.cost_type_2 for b in result.bookings], ["0101", "0101", "0101", "0102", "0101"])
                self.assertEqual(result.source_station_period_totals, xlsx.source_station_period_totals)
                self.assertEqual(result.issues["skipped_summary_rows"], xlsx.issues["skipped_summary_rows"])
                self.assertEqual([b.amount_cents for b in result.bookings], [b.amount_cents for b in xlsx.bookings])
                self.assertEqual([b.source_row for b in result.bookings], [6, 7, 9, 11, 13])
        self.assertEqual(xlsx.issues["ignored_worksheets"], 1)

    def test_missing_group_context_is_not_inherited_past_a_subtotal(self):
        rows = [*ROWS[:3], ["", "", "", "", "", "99999", "", "20,00"]]
        with self.assertRaisesRegex(ImportValidationError, "aktuelle SAP-Gruppe"):
            import_csv(self.write_csv(rows))
        rows = [ROWS[0], ["Station B", "00002", "", "", "", "99999", "", "20,00"]]
        with self.assertRaisesRegex(ImportValidationError, "aktuelle SAP-Gruppe"):
            import_xlsx(self.write_xlsx(rows))

    def test_conflicting_period_rows_and_unknown_currency_are_blocked(self):
        for row, value, message in ((2, "2024", "widersprechen sich"), (4, "USD", "Einheit EUR")):
            with self.subTest(row=row):
                header = [line.copy() for line in HEADER]
                header[row][6] = value
                with self.assertRaisesRegex(ImportValidationError, message):
                    import_csv(self.write_csv(ROWS, header=header))
