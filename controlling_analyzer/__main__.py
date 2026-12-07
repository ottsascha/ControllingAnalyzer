import argparse
from .importers import import_csv
from .validation import ImportValidationError


def main():
    p = argparse.ArgumentParser(description="Lokaler CSV-Importtest")
    p.add_argument("file")
    p.add_argument("--year", type=int)
    p.add_argument("--column-year", action="append", default=[], metavar="SPALTE=JAHR")
    args = p.parse_args()
    try:
        pairs = {}
        for value in args.column_year:
            col, year = map(int, value.split("="))
            if col in pairs:
                raise ImportValidationError("Spaltenjahr doppelt angegeben.")
            pairs[col] = year
        r = import_csv(args.file, year=args.year, column_years=pairs)
    except (ImportValidationError, OSError, ValueError) as exc:
        p.exit(2, f"Import nicht möglich: {exc}\n")
    print("IMPORT ERFOLGREICH")
    print("Perioden:", ", ".join(map(str, r.periods)))
    print("Datenzeilen:", r.source_rows)
    print("Buchungen:", len(r.bookings))
    print("Zeilen ohne Betrag:", r.empty_amount_rows)
    print("Kostenstellen:", len({b.cost_center for b in r.bookings}))
    print("Negative Buchungen:", r.issues["negative_amounts"])
    print("Zeilen ohne Materialnummer:", r.issues["rows_without_material_number"])
    print("Materialnummern mit mehreren Bezeichnungen:", r.issues["material_numbers_with_aliases"])
    print("Identische wiederholte Zeilen (beibehalten):", r.issues["repeated_rows"])
    print("Zeilen mit mehreren Monatsbeträgen:", r.issues["multiple_month_rows"])


if __name__ == "__main__":
    main()
