from pathlib import Path
from .csv_importer import import_csv
from .xlsx_importer import import_xlsx
from ..validation import ImportValidationError


def import_file(path, *, year=None, column_years=None, sheet=None):
    suffix = Path(path).suffix.lower()
    if suffix == ".xlsx":
        return import_xlsx(path, year=year, column_years=column_years, sheet=sheet)
    if suffix == ".csv":
        if sheet is not None:
            raise ImportValidationError("CSV-Dateien besitzen keine Tabellenblätter.")
        return import_csv(path, year=year, column_years=column_years)
    raise ImportValidationError("Dateiformat nicht unterstützt; CSV oder XLSX auswählen.")


__all__ = ["import_csv", "import_xlsx", "import_file"]
