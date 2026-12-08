import csv
import subprocess
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from controlling_analyzer.analytics import (
    ReportConfig, build_standard_report, common_year_periods, validate_report,
)
from controlling_analyzer.importers import import_csv
from controlling_analyzer.models import Period
from controlling_analyzer.validation import ImportValidationError


class AnalyticsTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "synthetic.csv"
        self.rows = [
            ["A", "Material", "001 / Alpha", "1", "10,01", "", "20"],
            ["A", "Material", "001 / Alias", "2", "-0,01", "", ""],
            ["B", "Medikamente", "001 / Andere Variante", "3", "5", "", ""],
            ["A", "Material", "002 / Beta", "4", "", "", "30"],
            ["B", "Material", "Freitext", "5", "1", "", ""],
            ["B", "Medikamente", "Freitext", "6", "2", "", ""],
            ["C", "Material", "999 / Nicht ausgewählt", "7", "999", "", ""],
            ["D", "Material", "Keine Buchung", "8", "", "", ""],
        ]
        self.result = self.write(["Jan", "Feb", "Apr"], self.rows)

    def write(self, months, rows):
        with self.path.open("w", encoding="utf-8", newline="") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow(["Kostenstelle", "Kostenart", "CO-Belegzeilentext", "CO-Belegnummer", *months])
            w.writerows(rows)
        return import_csv(self.path, year=2025)

    def report(self, centers=("A", "B"), **kwargs):
        return build_standard_report(self.result, ReportConfig(centers, **kwargs), station_aliases={})

    def test_group_and_station_totals(self):
        r = self.report()
        self.assertEqual(r.group.total_cents, 6800)
        self.assertEqual(r.group.monthly_cents, (1800, 0, 5000))
        self.assertEqual([s.total_cents for s in r.stations], [6000, 800])
        self.assertEqual(r.group.cost_centers, ("A", "B"))
        self.assertEqual(r.quality.status, "GELB")  # missing March
        self.assertIn("report_reconciliation_passed", {f.code for f in r.quality.findings})

    def test_material_merged_globally_but_categories_preserved(self):
        r = self.report()
        item = r.group.top(10)[0]
        self.assertEqual(item.key, ("material", "001"))
        self.assertEqual(item.total_cents, 3500)
        self.assertEqual(len(item.original_texts), 3)
        self.assertEqual(item.cost_types, ("Material", "Medikamente"))
        categories = {c.name: c for c in r.group.categories}
        self.assertEqual(categories["Material"].total_cents, 6100)
        self.assertEqual(categories["Medikamente"].total_cents, 700)
        self.assertEqual(len([i for i in r.group.items if i.key[0] == "text"]), 2)

    def test_top_n_fixed_over_period(self):
        r = self.report()
        self.assertEqual(r.group.top(1)[0].monthly_cents, (1500, 0, 2000))
        material = next(c for c in r.stations[0].categories if c.name == "Material")
        self.assertEqual([i.key for i in material.top(10)], [("material", "001"), ("material", "002")])
        self.assertEqual(material.top(10)[1].monthly_cents, (0, 0, 3000))

    def test_ties_and_alias_are_order_independent(self):
        first = self.report()
        self.result = self.write(["Jan", "Feb", "Apr"], reversed(self.rows))
        second = self.report()
        self.assertEqual(first.group, second.group)
        self.assertEqual(first.stations, second.stations)

    def test_explicit_period_filter(self):
        r = self.report(periods=(Period(2025, 4), Period(2025, 2)))
        self.assertEqual(r.periods, (Period(2025, 2), Period(2025, 4)))
        self.assertEqual(r.group.total_cents, 5000)
        self.assertEqual(r.group.top(1)[0].key, ("material", "002"))

    def test_cost_type_filter_recalculates_entire_report(self):
        r = self.report(cost_types=("Medikamente",))
        self.assertEqual(r.selected_cost_types, ("Medikamente",))
        self.assertEqual(r.group.monthly_cents, (700, 0, 0))
        self.assertEqual([s.total_cents for s in r.stations], [0, 700])
        self.assertEqual([c.name for c in r.group.categories], ["Medikamente"])
        self.assertEqual(r.group.top(1)[0].total_cents, 500)
        self.assertEqual(r.group.top(1)[0].original_texts, ("001 / Andere Variante",))
        self.assertEqual(self.report().group.total_cents, 6800)
        for invalid in ((), ("Fehlt",)):
            with self.subTest(invalid=invalid), self.assertRaises(ImportValidationError):
                self.report(cost_types=invalid)

    def test_nonexported_month_never_zero(self):
        self.assertNotIn(Period(2025, 3), self.report().periods)
        with self.assertRaises(ImportValidationError):
            self.report(periods=(Period(2025, 3),))

    def test_empty_existing_station_is_zero(self):
        r = self.report(centers=("D",))
        self.assertEqual(r.group.monthly_cents, (0, 0, 0))
        self.assertEqual(r.group.items, ())
        self.assertEqual(r.quality.status, "GELB")

    def test_invalid_selection(self):
        for selection in ((), ("Missing",)):
            with self.subTest(selection=selection), self.assertRaises(ImportValidationError):
                self.report(centers=selection)

    def test_multi_year_requires_selection_and_aligns_comparison(self):
        self.result = self.write(["Jan 2024", "Feb 2024", "Jan 2025"], self.rows)
        with self.assertRaises(ImportValidationError):
            self.report()
        self.assertEqual(self.report(year=2025).group.total_cents, 5000)
        self.assertEqual(common_year_periods(self.result, 2025, 2024),
                         ((Period(2025, 1),), (Period(2024, 1),)))
        with self.assertRaises(ImportValidationError):
            self.report(periods=(Period(2025, 1), Period(2024, 1)))

    def test_mutated_source_is_blocked(self):
        self.result.bookings[0] = replace(self.result.bookings[0], amount_cents=42)
        with self.assertRaises(ImportValidationError):
            self.report()

    def test_mutated_report_is_blocked(self):
        r = self.report()
        broken = replace(r, group=replace(r.group, monthly_cents=(0, 0, 6800)))
        with self.assertRaises(ImportValidationError):
            validate_report(broken)

    def test_negative_net_ranking(self):
        self.result = self.write(["Jan"], [
            ["A", "M", "001 / A", "1", "-1"],
            ["A", "M", "002 / B", "2", "-2"],
            ["A", "M", "003 / C", "3", "0"],
        ])
        r = self.report(centers=("A",))
        self.assertEqual([i.total_cents for i in r.group.top(10)], [0, -100, -200])

    def test_exact_top_limits_and_tie_break(self):
        self.result = self.write(["Jan", "Feb"], [
            ["A", "M", f"{i:03d} / P{i}", str(i), "1", "0"]
            for i in reversed(range(12))
        ])
        r = self.report(centers=("A",))
        self.assertEqual([i.key[1] for i in r.group.top(10)], [f"{i:03d}" for i in range(10)])
        self.assertEqual(len(r.group.categories[0].top(5)), 5)
        self.assertEqual(len(r.stations[0].categories[0].top(10)), 10)

    def test_cli_summary(self):
        p = subprocess.run([sys.executable, "-m", "controlling_analyzer", str(self.path),
                            "--year", "2025", "--station", "A", "--station", "B",
                            "--report-summary"], capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("Gesamtkosten: 68,00 EUR", p.stdout)
        self.assertIn("Berichts-Plausibilitätsprüfung: BESTANDEN", p.stdout)
        self.assertNotIn("2025-03:", p.stdout)

    def test_cli_missing_report_period_blocks(self):
        p = subprocess.run([sys.executable, "-m", "controlling_analyzer", str(self.path),
                            "--year", "2025", "--report-summary", "--report-period", "2025-03"],
                           capture_output=True, text=True)
        self.assertEqual(p.returncode, 2)
        self.assertNotIn("Berichts-Plausibilitätsprüfung: BESTANDEN", p.stdout)


if __name__ == "__main__":
    unittest.main()
