import csv
import tempfile
import unittest
from pathlib import Path

from controlling_analyzer.quality import inspect_file
from controlling_analyzer.station_selection import (
    DHZC_STATION_ALIASES, DHZC_DEFAULT_REPORT_STATIONS, resolve_station_selection,
)


class StationSelectionTests(unittest.TestCase):
    def setUp(self):
        self.sources = tuple(DHZC_STATION_ALIASES.values())

    def test_default_profile_and_original_labels(self):
        result = resolve_station_selection(self.sources, DHZC_DEFAULT_REPORT_STATIONS)
        self.assertEqual(result.selected, tuple(DHZC_STATION_ALIASES[x] for x in DHZC_DEFAULT_REPORT_STATIONS))
        self.assertFalse(result.missing)
        self.assertFalse(result.ambiguous)

    def test_all_six(self):
        result = resolve_station_selection(self.sources, DHZC_STATION_ALIASES)
        self.assertEqual(result.selected, self.sources)

    def test_no_fuzzy_match(self):
        r = resolve_station_selection(["Station WD1i Andere Klinik"], ["WD1i"])
        self.assertEqual(r.missing, ("WD1i",))
        self.assertEqual(r.selected, ())

    def test_ambiguous_raw_short_and_full(self):
        r = resolve_station_selection([*self.sources, "W1i"], ["W1i"])
        self.assertEqual(r.ambiguous, ("W1i",))
        self.assertEqual(r.selected, ())

    def test_explicit_raw_selection_without_aliases(self):
        r = resolve_station_selection([*self.sources, "W1i"], ["W1i"], aliases={})
        self.assertEqual(r.selected, ("W1i",))
        self.assertFalse(r.ambiguous)

    def test_alias_and_original_deduplicated(self):
        r = resolve_station_selection(self.sources, ["w1I", self.sources[0]])
        self.assertEqual(r.selected, (self.sources[0],))

    def test_custom_alias(self):
        r = resolve_station_selection(["Station A", "Station B"], ["A"], aliases={"A": "Station A"})
        self.assertEqual(r.selected, ("Station A",))

    def test_generic_cost_centers_any_number(self):
        r = resolve_station_selection(["Station A", "Station B", "Station C"], ["Station A", "Station C"])
        self.assertEqual(r.selected, ("Station A", "Station C"))

    def test_none_means_all_empty_means_none(self):
        self.assertEqual(set(resolve_station_selection(self.sources).selected), set(self.sources))
        self.assertEqual(resolve_station_selection(self.sources, []).selected, ())

    def test_case_insensitive_match_not_fuzzy(self):
        self.assertEqual(resolve_station_selection(self.sources, [" WD1I "]).selected,
                         (DHZC_STATION_ALIASES["WD1i"],))

    def test_quality_resolves_stations_and_blocks_empty_selection(self):
        with tempfile.TemporaryDirectory() as temp:
            file = Path(temp) / "synthetic.csv"
            with file.open("w", encoding="utf-8-sig", newline="") as f:
                w = csv.writer(f, delimiter=";")
                w.writerow(["Kostenstelle", "Kostenart", "CO-Belegzeilentext", "Jan"])
                for source in self.sources:
                    w.writerow([source, "Material", "01 / Produkt", "1,23"])
            selected = inspect_file(file, year=2025, selected_cost_centers=DHZC_DEFAULT_REPORT_STATIONS)
            self.assertEqual(selected.quality.status, "GRÜN")
            self.assertEqual(len(selected.quality.resolved_cost_centers), 3)
            self.assertEqual(len(selected.result.bookings), 6)  # no filtering at import
            none = inspect_file(file, year=2025, selected_cost_centers=[])
            self.assertEqual(none.quality.status, "ROT")
            self.assertIn("no_selected_cost_centers", {f.code for f in none.quality.findings})

    def test_quality_ambiguous_selection_red(self):
        with tempfile.TemporaryDirectory() as temp:
            file = Path(temp) / "synthetic.csv"
            with file.open("w", encoding="utf-8-sig", newline="") as f:
                w = csv.writer(f, delimiter=";")
                w.writerow(["Kostenstelle", "Kostenart", "CO-Belegzeilentext", "Jan"])
                w.writerow(["W1i", "Material", "01 / Produkt", "1"])
                w.writerow([self.sources[0], "Material", "01 / Produkt", "1"])
            result = inspect_file(file, year=2025, selected_cost_centers=["W1i"])
            self.assertEqual(result.quality.status, "ROT")
            self.assertIn("ambiguous_selected_cost_centers", {f.code for f in result.quality.findings})
