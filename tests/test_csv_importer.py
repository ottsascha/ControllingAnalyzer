import csv
import tempfile
import unittest
from pathlib import Path

from controlling_analyzer.importers import import_csv
from controlling_analyzer.models import Period
from controlling_analyzer.validation import ImportValidationError, parse_cents


META = ["Kostenstelle", "Kostenart_1", "Kostenart_2", "Kostenart",
        "CO-Belegzeilentext", "CO-Belegnummer"]


class CSVImportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.file = Path(self.tmp.name) / "synthetic.csv"

    def write(self, months, rows, meta=META):
        with self.file.open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.writer(f, delimiter=";")
            writer.writerow(meta + months)
            writer.writerows(rows)

    def row(self, text="001 / Produkt A", doc="1", center="W1i"):
        return [center, "Sachkosten", "Material", "100", text, doc]

    def test_reference_structure_and_material_aliases(self):
        self.write(["Jan", "Feb", "Mrz"], [
            self.row() + ["1.234,56", "", ""],
            self.row("001 / Produkt A; Typ B", "2", "WD1i") + ["", "-34,56", ""],
            self.row("Andere Position", "3") + ["", "", "2"],
            self.row(doc="4") + ["", "", ""],
        ])
        r = import_csv(self.file, year=2026)
        self.assertEqual(r.source_rows, 4)
        self.assertEqual(r.empty_amount_rows, 1)
        self.assertEqual(len(r.bookings), 3)
        self.assertEqual(r.total_cents, 120200)
        self.assertEqual(r.bookings[0].item_key, r.bookings[1].item_key)
        self.assertEqual(r.bookings[2].item_key, ("text", "100", "Andere Position"))
        self.assertEqual(r.issues["material_numbers_with_aliases"], 1)
        self.assertEqual(r.issues["negative_amounts"], 1)
        self.assertEqual(r.issues["rows_without_material_number"], 1)

    def test_multiple_years_and_blank_month(self):
        self.write(["Jan 2025", "2026-Jan", "02.2026", "2026-03"],
                   [self.row() + ["4,00", "6,00", "", "0"]])
        r = import_csv(self.file)
        self.assertEqual(r.periods, (Period(2025, 1), Period(2026, 1),
                                     Period(2026, 2), Period(2026, 3)))
        self.assertEqual(r.totals_by_period[Period(2026, 2)], 0)
        self.assertEqual(len(r.bookings), 3)
        self.assertEqual(r.issues["multiple_month_rows"], 1)
        self.assertNotIn(Period(2026, 4), r.totals_by_period)

    def test_repeated_bare_months_need_explicit_years(self):
        self.write(["Jan", "Jan"], [self.row() + ["1", "2"]])
        with self.assertRaises(ImportValidationError):
            import_csv(self.file, year=2026)
        r = import_csv(self.file, year=2026, column_years={7: 2025})
        self.assertEqual(r.total_cents, 300)
        self.assertEqual(r.periods, (Period(2025, 1), Period(2026, 1)))

    def test_year_required(self):
        self.write(["Jan"], [self.row() + ["1"]])
        with self.assertRaises(ImportValidationError):
            import_csv(self.file)

    def test_year_override_conflict(self):
        self.write(["Jan 2025"], [self.row() + ["1"]])
        with self.assertRaises(ImportValidationError):
            import_csv(self.file, column_years={7: 2026})

    def test_missing_columns(self):
        self.write(["Jan"], [["W1i", "1"]], meta=["Kostenstelle"])
        with self.assertRaises(ImportValidationError):
            import_csv(self.file, year=2026)

    def test_wrong_width(self):
        self.write(["Jan"], [self.row()])
        with self.assertRaises(ImportValidationError):
            import_csv(self.file, year=2026)

    def test_sum_column_rejected(self):
        self.write(["Jan", "Gesamt"], [self.row() + ["1", "1"]])
        with self.assertRaises(ImportValidationError):
            import_csv(self.file, year=2026)

    def test_sum_row_rejected(self):
        self.write(["Jan"], [self.row("Summe") + ["20"]])
        with self.assertRaises(ImportValidationError):
            import_csv(self.file, year=2026)

    def test_duplicates_kept_and_flagged(self):
        row = self.row() + ["1,23"]
        self.write(["Jan"], [row, row])
        r = import_csv(self.file, year=2026)
        self.assertEqual(r.issues["repeated_rows"], 1)
        self.assertEqual(r.total_cents, 246)

    def test_missing_required_value(self):
        self.write(["Jan"], [self.row(center="") + ["1"]])
        with self.assertRaises(ImportValidationError):
            import_csv(self.file, year=2026)

    def test_invalid_amount(self):
        self.write(["Jan"], [self.row() + ["unbekannt"]])
        with self.assertRaises(ImportValidationError):
            import_csv(self.file, year=2026)

    def test_optional_metadata_absent(self):
        self.write(["Sept 2026"], [["W1i", "100", "2 / Produkt", "5,01"]],
                   meta=["Kostenstelle", "Kostenart", "CO-Belegzeilentext"])
        self.assertEqual(import_csv(self.file).total_cents, 501)

    def test_money(self):
        for value, expected in [("0", 0), ("-1.234,56", -123456),
                                ("+2", 200), ("0,5", 50), ("1,2300", 123)]:
            self.assertEqual(parse_cents(value), expected)
        for value in ["1,234", "1.25", "1,2,3", "NaN", "1 EUR"]:
            with self.assertRaises(ImportValidationError):
                parse_cents(value)
