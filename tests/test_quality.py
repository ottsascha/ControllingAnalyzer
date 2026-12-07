import csv
import tempfile
import unittest
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

from controlling_analyzer.importers import import_csv
from controlling_analyzer.models import Period
from controlling_analyzer.quality import assess_quality, inspect_file, Severity
from controlling_analyzer.validation import ImportValidationError


META = ["Kostenstelle", "Kostenart_1", "Kostenart_2", "Kostenart",
        "CO-Belegzeilentext", "CO-Belegnummer"]


class QualityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.file = Path(self.tmp.name) / "synthetic.csv"

    def row(self, center="W1i", text="001 / Produkt A", doc="1", category="Material"):
        return [center, "1", "2", category, text, doc]

    def write(self, months, rows, meta=META):
        with self.file.open("w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow(meta + months)
            w.writerows(rows)

    def report(self, **kwargs):
        return inspect_file(self.file, year=2025, **kwargs).quality

    def test_green_with_expected_information(self):
        self.write(["Jan", "Feb"], [
            self.row() + ["1,23", ""],
            self.row(text="001 / Produkt B", doc="2") + ["", "-0,23"],
            self.row(text="Freitext", doc="3") + ["", ""],
        ])
        r = self.report(selected_cost_centers=["W1i"])
        self.assertEqual(r.status, "GRÜN")
        self.assertTrue(r.can_generate_report)
        self.assertEqual({f.severity for f in r.findings}, {Severity.INFO})
        self.assertTrue({"negative_amounts", "material_numbers_with_aliases",
                         "empty_amount_rows", "source_control_passed"}
                        <= {f.code for f in r.findings})

    def test_selected_station_missing_is_red(self):
        self.write(["Jan"], [self.row() + ["2"]])
        r = self.report(selected_cost_centers=["W1i", "WD1i"])
        self.assertEqual(r.status, "ROT")
        self.assertFalse(r.can_generate_report)
        with self.assertRaises(ImportValidationError):
            r.require_valid()
        self.assertIn("missing_selected_cost_centers", {f.code for f in r.findings})

    def test_present_station_without_amounts_is_yellow_not_missing(self):
        self.write(["Jan"], [self.row() + ["2"], self.row(center="WD1i") + [""]])
        r = self.report(selected_cost_centers=["WD1i"])
        self.assertEqual(r.status, "GELB")
        self.assertIn("cost_centers_without_bookings", {f.code for f in r.findings})
        self.assertNotIn("missing_selected_cost_centers", {f.code for f in r.findings})

    def test_no_bookings_yellow(self):
        self.write(["Jan"], [self.row() + [""]])
        r = self.report()
        self.assertEqual(r.status, "GELB")
        self.assertIn("no_bookings", {f.code for f in r.findings})

    def test_missing_expected_period_red(self):
        self.write(["Jan"], [self.row() + ["2"]])
        r = self.report(expected_periods=[Period(2025, 2)])
        self.assertEqual(r.status, "ROT")
        self.assertIn("missing_expected_periods", {f.code for f in r.findings})

    def test_partial_year_green_with_no_expected_months(self):
        self.write(["Jan", "Feb"], [self.row() + ["2", "1"]])
        self.assertEqual(self.report().status, "GRÜN")

    def test_period_gaps_yellow(self):
        self.write(["Jan", "Mrz"], [self.row() + ["2", "1"]])
        r = self.report()
        self.assertEqual(r.status, "GELB")
        self.assertIn("period_gaps", {f.code for f in r.findings})

    def test_differing_year_periods_yellow(self):
        self.write(["Jan 2024", "Feb 2024", "Jan 2025"], [self.row() + ["2", "1", "3"]])
        r = self.report()
        self.assertEqual(r.status, "GELB")
        self.assertIn("different_year_coverage", {f.code for f in r.findings})

    def test_duplicate_rows_kept_and_warned(self):
        row = self.row() + ["1"]
        self.write(["Jan"], [row, row])
        a = inspect_file(self.file, year=2025)
        self.assertEqual(a.quality.status, "GELB")
        self.assertEqual(a.result.total_cents, 200)
        self.assertTrue(a.quality.can_generate_report)
        self.assertIn("repeated_rows", {f.code for f in a.quality.findings})

    def test_duplicate_key_different_amounts_warned(self):
        self.write(["Jan"], [self.row() + ["1"], self.row() + ["2"]])
        a = inspect_file(self.file, year=2025)
        self.assertEqual(a.quality.status, "GELB")
        self.assertEqual(a.result.issues["repeated_booking_keys"], 1)
        self.assertEqual(a.result.issues["repeated_rows"], 0)
        self.assertEqual(a.result.total_cents, 300)

    def test_unknown_cost_type_warns_only_with_configuration(self):
        self.write(["Jan"], [self.row() + ["1"]])
        self.assertEqual(self.report().status, "GRÜN")
        r = self.report(known_cost_types=["Other"])
        self.assertEqual(r.status, "GELB")
        self.assertIn("unknown_cost_types", {f.code for f in r.findings})

    def test_structural_error_has_red_assessment(self):
        self.write(["Jan"], [self.row() + ["not-a-number"]])
        a = inspect_file(self.file, year=2025)
        self.assertIsNone(a.result)
        self.assertEqual(a.quality.status, "ROT")
        self.assertEqual(a.quality.findings[0].code, "import_failed")

    def test_sum_row_with_description_red(self):
        self.write(["Jan"], [self.row(text="Summe Kostenstelle") + ["5"]])
        self.assertEqual(self.report().status, "ROT")

    def test_source_controls_detect_altered_amount(self):
        self.write(["Jan"], [self.row() + ["1"]])
        r = import_csv(self.file, year=2025)
        r.bookings[0] = replace(r.bookings[0], amount_cents=999)
        report = assess_quality(r)
        self.assertEqual(report.status, "ROT")
        self.assertIn("amount_reconciliation_failed", {f.code for f in report.findings})

    def test_source_controls_detect_lost_booking(self):
        self.write(["Jan", "Feb"], [self.row() + ["1", "2"]])
        r = import_csv(self.file, year=2025)
        r.bookings.pop()
        report = assess_quality(r)
        self.assertEqual(report.status, "ROT")
        self.assertIn("amount_reconciliation_failed", {f.code for f in report.findings})

    def test_unavailable_file_red(self):
        report = self.report()
        self.assertEqual(report.status, "ROT")
        self.assertEqual(report.findings[0].code, "file_access_failed")

    def test_cli_exit_codes(self):
        self.write(["Jan"], [self.row() + ["1"]])
        args = [sys.executable, "-m", "controlling_analyzer", str(self.file), "--year", "2025"]
        good = subprocess.run(args + ["--station", "W1i"], capture_output=True, text=True)
        self.assertEqual(good.returncode, 0)
        self.assertIn("Ampel: GRÜN", good.stdout)
        bad = subprocess.run(args + ["--station", "WD1i"], capture_output=True, text=True)
        self.assertEqual(bad.returncode, 2)
        self.assertIn("GESPERRT", bad.stdout)
