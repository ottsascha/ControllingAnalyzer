"""UI-independent orchestration of the tested import and export modules."""
from dataclasses import dataclass
from pathlib import Path

from .analytics import ReportConfig, build_standard_report
from .models import ImportResult
from .quality import ImportAssessment, inspect_file
from .reporting import export_pdf, export_pptx


@dataclass(frozen=True)
class ImportResponse:
    assessment: ImportAssessment
    sheets: tuple[str, ...] = ()


def load_source(path, *, year=None, sheet=None):
    assessment = inspect_file(path, year=year, sheet=sheet, station_aliases={})
    sheets = ()
    if Path(path).suffix.lower() == ".xlsx" and assessment.result is None:
        if any("Tabellenblatt eindeutig auswählen" in f.message
               for f in assessment.quality.findings):
            from openpyxl import load_workbook
            wb = load_workbook(path, read_only=True, keep_links=False)
            try:
                sheets = tuple(wb.sheetnames)
            finally:
                wb.close()
    return ImportResponse(assessment, sheets)


def output_paths(folder, name, formats):
    folder = Path(folder).expanduser()
    name = name.strip()
    if not folder.is_dir():
        raise ValueError("Bitte einen vorhandenen Ausgabeordner wählen.")
    if (not name or name in {".", ".."} or name.endswith((".", " "))
            or any(c in name for c in '<>:"/\\|?*')
            or any(ord(c) < 32 for c in name)
            or name.lower().endswith((".pdf", ".pptx"))):
        raise ValueError("Bitte einen gültigen Dateinamen ohne Dateiendung eingeben.")
    if not formats or len(set(formats)) != len(formats) or not set(formats) <= {"pdf", "pptx"}:
        raise ValueError("Bitte mindestens ein gültiges Ausgabeformat wählen.")
    paths = tuple(folder / f"{name}.{fmt}" for fmt in formats)
    if any(p.exists() or p.is_symlink() for p in paths):
        raise FileExistsError("Mindestens eine Ausgabedatei existiert bereits. Bitte einen anderen Namen wählen.")
    return paths


@dataclass(frozen=True)
class ExportResponse:
    created: tuple[Path, ...]
    errors: tuple[str, ...]


def create_reports(result: ImportResult, config: ReportConfig, paths, *,
                   profile, design, options=None, progress=lambda message: None):
    progress("Berichtsdaten werden geprüft und berechnet …")
    report = build_standard_report(result, config, station_aliases={})
    created, errors = [], []
    for path in paths:
        path = Path(path)
        fmt = path.suffix.lower()
        progress(f"{fmt[1:].upper()} wird erstellt …")
        try:
            exporter = {".pdf": export_pdf, ".pptx": export_pptx}[fmt]
            created.append(exporter(report, path, profile=profile, design=design, options=options))
        except Exception as exc:
            errors.append(f"{path.name}: {exc}")
    return ExportResponse(tuple(created), tuple(errors))
