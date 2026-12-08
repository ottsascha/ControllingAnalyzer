"""Desktop GUI for the local Controlling Analyzer (M4a)."""
import sys
from pathlib import Path

from PySide6.QtCore import Qt, QThread, QTimer, Signal, QUrl
from PySide6.QtGui import QDesktopServices, QTextCursor
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QGridLayout,
    QGroupBox, QLabel, QPushButton, QListWidget, QListWidgetItem, QComboBox,
    QCheckBox, QLineEdit, QPlainTextEdit, QFileDialog, QMessageBox,
    QInputDialog, QProgressBar, QSplitter, QScrollArea, QFrame, QLayout,
    QDialog, QAbstractItemView, QHeaderView, QTableWidget, QTableWidgetItem, QMenu,
)

from .analytics import (
    ReportConfig, build_article_catalog, calculate_article_costs, matching_article_texts,
    search_articles,
)
from .gui_workflow import load_source, output_paths, create_reports
from .models import Period
from .report_plan import (
    CustomReportOptions, SCOPE_CHOICES, TOP_COUNTS, article_month_status, article_total_label, money,
)
from .reporting import export_article_pdf, export_article_pptx, export_article_xlsx
from .station_selection import DHZC_DEFAULT_REPORT_STATIONS, resolve_station_selection
from .validation import ImportValidationError

MONTH_NAMES = ("Januar", "Februar", "März", "April", "Mai", "Juni",
               "Juli", "August", "September", "Oktober", "November", "Dezember")
ARTICLE_EXPORT_FORMATS = {
    ".xlsx": ("Excel", export_article_xlsx),
    ".pdf": ("PDF", export_article_pdf),
    ".pptx": ("PowerPoint", export_article_pptx),
}


class Job(QThread):
    progress = Signal(str)

    def __init__(self, action, parent=None):
        super().__init__(parent)
        self.action = action
        self.value = None
        self.error = None

    def run(self):
        try:
            self.value = self.action(self.progress.emit)
        except Exception as exc:
            self.error = str(exc) or type(exc).__name__


def button(text, action):
    widget = QPushButton(text)
    widget.clicked.connect(action)
    return widget


class MonthGrid(QWidget):
    """Keep all available months visible, without a scrolling list."""
    changed = Signal()

    def __init__(self):
        super().__init__()
        self.boxes = {}
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(2, 2, 2, 2)
        self.grid.setHorizontalSpacing(12)
        self.grid.setVerticalSpacing(5)

    def clear(self):
        for checkbox in self.boxes.values():
            self.grid.removeWidget(checkbox)
            checkbox.hide()
            checkbox.deleteLater()
        self.boxes.clear()

    def add(self, label, value):
        checkbox = QCheckBox(label)
        checkbox.setChecked(True)
        checkbox.toggled.connect(lambda _: self.changed.emit())
        index = len(self.boxes)
        self.boxes[value] = checkbox
        self.grid.addWidget(checkbox, index // 4, index % 4)

    def values(self):
        return tuple(self.boxes)

    def checked(self):
        return tuple(value for value, box in self.boxes.items() if box.isChecked())

    def set_checked(self, values):
        previous = self.blockSignals(True)
        try:
            for value, box in self.boxes.items():
                box.setChecked(value in values)
        finally:
            self.blockSignals(previous)


def checked_values(list_widget):
    if isinstance(list_widget, MonthGrid):
        return list_widget.checked()
    return tuple(list_widget.item(i).data(Qt.ItemDataRole.UserRole)
                 for i in range(list_widget.count())
                 if list_widget.item(i).checkState() == Qt.CheckState.Checked)


def set_checks(list_widget, values):
    if isinstance(list_widget, MonthGrid):
        list_widget.set_checked(values)
        return
    previous = list_widget.blockSignals(True)
    try:
        for i in range(list_widget.count()):
            item = list_widget.item(i)
            item.setCheckState(Qt.CheckState.Checked if item.data(Qt.ItemDataRole.UserRole) in values
                               else Qt.CheckState.Unchecked)
    finally:
        list_widget.blockSignals(previous)


def add_checked(list_widget, label, value, *, checked=True):
    if isinstance(list_widget, MonthGrid):
        list_widget.add(label, value)
        return
    item = QListWidgetItem(label)
    item.setData(Qt.ItemDataRole.UserRole, value)
    item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
    item.setCheckState(Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked)
    list_widget.addItem(item)
    return item


class ArticleAnalysisDialog(QDialog):
    def __init__(self, result, config: ReportConfig, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Artikelauswertung")
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.resize(650, 740)
        self.result = result
        self.config = config
        self.catalog = build_article_catalog(result)
        self.costs = None
        layout = QVBoxLayout(self)

        centers = ", ".join(config.cost_centers)
        scope_text = centers if len(config.cost_centers) <= 3 else f"{len(config.cost_centers)} Kostenstellen"
        scope = QLabel(f"{config.year} · {scope_text}")
        scope.setTextFormat(Qt.TextFormat.PlainText)
        scope.setWordWrap(True)
        scope.setToolTip(centers)
        layout.addWidget(scope)

        self.months = MonthGrid()
        available = set(result.periods)
        first, last = min(config.periods), max(config.periods)
        selected = set(config.periods)
        for month, name in enumerate(MONTH_NAMES, 1):
            period = Period(config.year, month)
            missing = period not in available
            self.months.add(f"{name} *" if missing else name, period)
            if missing and first <= period <= last:
                selected.add(period)
        self.months.set_checked(selected)
        layout.addWidget(self.months)
        if any(period not in available for period in self.months.values()):
            layout.addWidget(QLabel("* Monat fehlt im Export"))

        search_row = QHBoxLayout()
        self.query = QLineEdit()
        self.query.setPlaceholderText("Artikelnummer oder Bezeichnung")
        self.query.setAccessibleName("Artikelnummer oder Bezeichnung")
        search_row.addWidget(self.query, 1)
        self.search_button = button("Suchen", self.run_search)
        self.search_button.setEnabled(False)
        search_row.addWidget(self.search_button)
        layout.addLayout(search_row)
        self.hits = QListWidget()
        self.hits.setWordWrap(True)
        layout.addWidget(self.hits, 1)
        self.search_status = QLabel("Suche nach einem Artikel und markiere die gewünschten Treffer.")
        self.search_status.setWordWrap(True)
        layout.addWidget(self.search_status)

        self.calculate_button = button("Monatskosten berechnen", self.calculate)
        self.calculate_button.setEnabled(False)
        layout.addWidget(self.calculate_button, alignment=Qt.AlignmentFlag.AlignRight)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(("Monat", "Nettokosten", "Datenlage"))
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        layout.addWidget(self.table, 2)
        self.total = QLabel()
        self.total.setWordWrap(True)
        total_font = self.total.font()
        total_font.setBold(True)
        self.total.setFont(total_font)
        layout.addWidget(self.total)

        self.export_status = QLabel()
        self.export_status.setTextFormat(Qt.TextFormat.PlainText)
        self.export_status.setWordWrap(True)
        self.export_status.hide()
        layout.addWidget(self.export_status)
        footer = QHBoxLayout()
        self.back_button = button("Zurück", self.reject)
        footer.addWidget(self.back_button)
        footer.addStretch(1)
        self.export_button = QPushButton("Exportieren")
        export_menu = QMenu(self.export_button)
        for suffix, (name, _) in ARTICLE_EXPORT_FORMATS.items():
            action = export_menu.addAction(f"{name} …")
            action.triggered.connect(lambda checked=False, fmt=suffix: self.export_result(fmt))
        self.export_button.setMenu(export_menu)
        self.export_button.setEnabled(False)
        footer.addWidget(self.export_button)
        layout.addLayout(footer)

        self.query.textChanged.connect(self.clear_search)
        self.query.returnPressed.connect(self.run_search)
        self.hits.itemChanged.connect(self.clear_result)
        self.months.changed.connect(self.clear_result)
        for action in (self.search_button, self.calculate_button, self.back_button, self.export_button):
            action.setAutoDefault(False)
        self.query.setFocus()

    def clear_search(self):
        self.hits.clear()
        self.search_status.setText("Suche nach einem Artikel und markiere die gewünschten Treffer.")
        self.search_button.setEnabled(bool(self.query.text().strip()))
        self.clear_result()

    def run_search(self):
        query = self.query.text().strip()
        if not query:
            return
        self.hits.clear()
        self.hits.blockSignals(True)
        for article in search_articles(self.catalog, query):
            original = matching_article_texts(article, query)[0]
            label = original if article.material_number else f"{original} · {article.key[1]}"
            hit = add_checked(self.hits, label, article.key, checked=False)
            hit.setToolTip("\n".join(article.original_texts))
        self.hits.blockSignals(False)
        self.search_status.setText(f"{self.hits.count()} Treffer. Markiere einen oder mehrere Artikel."
                                   if self.hits.count() else "Keine passenden Artikel gefunden.")
        self.clear_result()

    def clear_result(self):
        self.costs = None
        self.table.setRowCount(0)
        self.total.clear()
        self.export_button.setEnabled(False)
        self.export_status.hide()
        self.calculate_button.setEnabled(bool(checked_values(self.hits) and self.months.checked()))

    def calculate(self):
        self.clear_result()
        try:
            costs = calculate_article_costs(self.result, checked_values(self.hits),
                cost_centers=self.config.cost_centers, year=self.config.year,
                periods=self.months.checked(), station_aliases={})
        except ImportValidationError as exc:
            QMessageBox.warning(self, "Auswahl prüfen", str(exc))
            return
        self.costs = costs
        self.table.setRowCount(len(costs.months))
        for i, month in enumerate(costs.months):
            amount = "–" if month.amount_cents is None else money(month.amount_cents)
            self.table.setItem(i, 0, QTableWidgetItem(MONTH_NAMES[month.period.month - 1]))
            value = QTableWidgetItem(amount)
            value.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.table.setItem(i, 1, value)
            self.table.setItem(i, 2, QTableWidgetItem(article_month_status(month)))
        total = costs.total_cents
        if total is None:
            self.total.setText("Keine Summe verfügbar. Die ausgewählten Monate fehlen im Export.")
        else:
            self.total.setText(f"{article_total_label(costs)} · {money(total)}")
        self.export_button.setEnabled(True)

    def export_result(self, suffix):
        if self.costs is None:
            return
        name, exporter = ARTICLE_EXPORT_FORMATS[suffix]
        filename, _ = QFileDialog.getSaveFileName(self, "Artikelauswertung speichern",
            f"Artikelauswertung_{self.config.year}{suffix}", f"{name} (*{suffix})",
            options=QFileDialog.Option.DontConfirmOverwrite)
        if not filename:
            return
        path = Path(filename)
        if not path.suffix:
            path = path.with_suffix(suffix)
        labels = {}
        for index in range(self.hits.count()):
            hit = self.hits.item(index)
            if hit.checkState() == Qt.CheckState.Checked:
                labels[tuple(hit.data(Qt.ItemDataRole.UserRole))] = hit.text()
        try:
            saved = exporter(self.costs, path, article_labels=labels)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, f"{name}-Export fehlgeschlagen", str(exc))
            return
        self.export_status.setText(f"Gespeichert: {saved.name}")
        self.export_status.show()


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Controlling Analyzer")
        self.resize(1100, 800)
        self.setMinimumSize(720, 600)
        self.setAcceptDrops(True)
        self.assessment = None
        self.source = None
        self.job = None
        self.created = ()
        root = QWidget()
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        title = QLabel("Controlling Analyzer")
        title.setStyleSheet("font-size: 24px; font-weight: bold;")
        outer.addWidget(title)
        outer.addWidget(QLabel("Lokale Auswertung von Controlling-Exporten · CSV / XLSX"))

        self.controls = QWidget()
        controls_layout = QVBoxLayout(self.controls)
        controls_layout.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(self.controls, 1)

        self.import_box = QGroupBox("1   Datenimport")
        row = QHBoxLayout(self.import_box)
        self.source_label = QLabel("Datei hierher ziehen oder auswählen")
        self.source_label.setWordWrap(True)
        self.source_label.setTextFormat(Qt.TextFormat.PlainText)
        row.addWidget(self.source_label, 1)
        row.addWidget(button("Datei auswählen …", self.choose_file))
        controls_layout.addWidget(self.import_box)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        controls_layout.addWidget(splitter, 1)
        self.quality_box = QGroupBox("2   Datenqualität")
        qlayout = QVBoxLayout(self.quality_box)
        self.quality_badge = QLabel("Noch keine Datei")
        qlayout.addWidget(self.quality_badge, alignment=Qt.AlignmentFlag.AlignLeft)
        self.quality_explanation = QLabel()
        self.quality_explanation.setWordWrap(True)
        self.quality_explanation.setTextFormat(Qt.TextFormat.PlainText)
        self.quality_explanation.hide()
        qlayout.addWidget(self.quality_explanation)
        self.summary = QLabel("Importiere einen Export, um die Daten zu prüfen.")
        self.summary.setWordWrap(True)
        self.summary.setTextFormat(Qt.TextFormat.PlainText)
        qlayout.addWidget(self.summary)
        self.findings = QPlainTextEdit()
        self.findings.setReadOnly(True)
        self.findings.setPlaceholderText("Importbefunde erscheinen hier.")
        qlayout.addWidget(self.findings, 1)
        splitter.addWidget(self.quality_box)

        self.config_box = QGroupBox("3   Auswertung konfigurieren")
        c = QVBoxLayout(self.config_box)
        # The macOS native layout may compress scrollable lists below their
        # minimum height. Reserve explicit spacing and allow panel scrolling.
        c.setSpacing(5)
        c.setContentsMargins(8, 8, 8, 8)
        c.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        self.centers = QListWidget()
        self.centers.setFixedHeight(64)
        center_buttons = QHBoxLayout()
        center_buttons.setSpacing(8)
        center_buttons.addWidget(QLabel("Kostenstellen"))
        center_buttons.addStretch(1)
        self.center_all = button("Alle", lambda: self.check_all(self.centers, True))
        self.center_none = button("Keine", lambda: self.check_all(self.centers, False))
        center_buttons.addWidget(self.center_all)
        center_buttons.addWidget(self.center_none)
        dhzc_group = button("WDINTO", self.select_dhzc)
        dhzc_group.setToolTip("W1i / WD1i / WD2i auswählen")
        center_buttons.addWidget(dhzc_group)
        c.addLayout(center_buttons)
        c.addWidget(self.centers)
        years = QHBoxLayout()
        years.setSpacing(8)
        years.addWidget(QLabel("Berichtsjahr"))
        self.year = QComboBox()
        years.addWidget(self.year, 1)
        c.addLayout(years)
        self.months = MonthGrid()
        month_buttons = QHBoxLayout()
        month_buttons.setSpacing(8)
        month_label = QLabel("Berichtsmonate")
        month_label.setToolTip("Nur im Export vorhandene Monate")
        month_buttons.addWidget(month_label)
        month_buttons.addStretch(1)
        self.month_all = button("Alle Monate", lambda: self.check_all(self.months, True))
        self.month_none = button("Keine", lambda: self.check_all(self.months, False))
        month_buttons.addWidget(self.month_all)
        month_buttons.addWidget(self.month_none)
        c.addLayout(month_buttons)
        c.addWidget(self.months)
        self.article_button = button("Artikelauswertung …", self.open_article_analysis)
        self.article_button.setAutoDefault(False)
        c.addWidget(self.article_button, alignment=Qt.AlignmentFlag.AlignLeft)
        self.profile = QComboBox()
        for label, value in (("Management", "management"), ("Standard", "standard"),
                             ("Detail", "detail"), ("Benutzerdefiniert", "custom")):
            self.profile.addItem(label, value)
        self.custom_box = QGroupBox("Individuelle Auswertung")
        custom = QVBoxLayout(self.custom_box)
        choices = QGridLayout()
        self.scope = QComboBox()
        for label, value in SCOPE_CHOICES:
            self.scope.addItem(label, value)
        self.top_n = QComboBox()
        for count in TOP_COUNTS:
            self.top_n.addItem(f"Top {count}", count)
        self.top_n.setCurrentIndex(self.top_n.findData(10))
        choices.addWidget(QLabel("Stationen darstellen"), 0, 0)
        choices.addWidget(self.scope, 0, 1)
        choices.addWidget(QLabel("Rangliste"), 1, 0)
        choices.addWidget(self.top_n, 1, 1)
        choices.setColumnStretch(1, 1)
        custom.addLayout(choices)

        self.overview = QCheckBox("Kostenübersicht")
        self.monthly = QCheckBox("Monatsverlauf")
        self.rankings = QCheckBox("Top-Positionen")
        sections = QGridLayout()
        for i, check in enumerate((self.overview, self.monthly, self.rankings)):
            check.setChecked(True)
            sections.addWidget(check, i // 2, i % 2, alignment=Qt.AlignmentFlag.AlignLeft)
            check.toggled.connect(self.update_enabled)
        custom.addLayout(sections)

        cost_buttons = QHBoxLayout()
        cost_buttons.addWidget(QLabel("Kostenarten"))
        cost_buttons.addStretch(1)
        self.cost_types = QListWidget()
        self.cost_types.setFixedHeight(120)
        cost_buttons.addWidget(button("Alle", lambda: self.check_all(self.cost_types, True)))
        cost_buttons.addWidget(button("Keine", lambda: self.check_all(self.cost_types, False)))
        custom.addLayout(cost_buttons)
        custom.addWidget(self.cost_types)
        self.custom_hint = QLabel()
        self.custom_hint.setWordWrap(True)
        custom.addWidget(self.custom_hint)
        c.addWidget(self.custom_box)
        self.design = QComboBox()
        for label, value in (("Neutral", "neutral"), ("DHZC", "dhzc")):
            self.design.addItem(label, value)
        c.addStretch(1)
        self.config_scroll = QScrollArea()
        self.config_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.config_scroll.setWidgetResizable(True)
        self.config_scroll.setWidget(self.config_box)
        splitter.addWidget(self.config_scroll)
        splitter.setSizes([460, 620])

        self.export_box = QGroupBox("4   Ausgabe konfigurieren und Bericht erstellen")
        e = QGridLayout(self.export_box)
        self.pdf = QCheckBox("PDF")
        self.pptx = QCheckBox("PowerPoint (editierbar)")
        self.pdf.setChecked(True)
        self.pptx.setChecked(True)
        formats = QHBoxLayout()
        formats.addWidget(self.pdf)
        formats.addWidget(self.pptx)
        formats.addStretch()
        formats.addWidget(QLabel("Profil"))
        formats.addWidget(self.profile, 1)
        formats.addWidget(QLabel("Design"))
        formats.addWidget(self.design, 1)
        e.addLayout(formats, 0, 0, 1, 3)
        e.addWidget(QLabel("Ausgabeordner"), 1, 0)
        self.folder = QLineEdit()
        self.folder.setPlaceholderText("Vorhandenen Ordner wählen")
        e.addWidget(self.folder, 1, 1)
        e.addWidget(button("Auswählen …", self.choose_folder), 1, 2)
        e.addWidget(QLabel("Dateiname"), 2, 0)
        self.name = QLineEdit("Controlling_Bericht")
        e.addWidget(self.name, 2, 1)
        self.export_button = button("Bericht erstellen", self.start_export)
        self.export_button.setDefault(True)
        e.addWidget(self.export_button, 2, 2)
        controls_layout.addWidget(self.export_box)

        self.status = QLabel("Bereit")
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        outer.addWidget(self.status)
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.hide()
        outer.addWidget(self.progress)
        results = QHBoxLayout()
        self.open_pdf = button("PDF öffnen", lambda: self.open_result(".pdf"))
        self.open_pptx = button("PowerPoint öffnen", lambda: self.open_result(".pptx"))
        results.addWidget(self.open_pdf)
        results.addWidget(self.open_pptx)
        results.addStretch()
        outer.addLayout(results)
        self.centers.itemChanged.connect(self.update_enabled)
        self.cost_types.itemChanged.connect(self.update_enabled)
        self.months.changed.connect(self.update_enabled)
        self.year.currentIndexChanged.connect(self.update_months)
        self.profile.currentIndexChanged.connect(self.update_hint)
        self.pdf.toggled.connect(self.update_enabled)
        self.pptx.toggled.connect(self.update_enabled)
        self.folder.textChanged.connect(self.update_enabled)
        self.name.textChanged.connect(self.update_enabled)
        self.update_hint()
        self.update_enabled()

    def update_hint(self):
        profile = self.profile.currentData()
        self.profile.setToolTip({
            "management": "Kompakter Überblick: wesentliche Kosten und Top-Positionen.",
            "standard": "Ausführlicher Bericht nach Kostenarten und Stationen.",
            "detail": "Alle Einzeltrends; kann mehrere hundert Seiten umfassen.",
            "custom": "Stationsdarstellung, Kostenarten, Rangliste und Auswertungen auswählen.",
        }[profile])
        self.custom_box.setVisible(profile == "custom")
        if profile == "custom" and self.isVisible():
            QTimer.singleShot(0, self.show_custom_options)
        self.update_enabled()

    def show_custom_options(self):
        if self.profile.currentData() == "custom":
            self.config_scroll.ensureWidgetVisible(self.custom_box, 0, 8)

    def update_enabled(self, *args):
        ready = bool(self.assessment and self.assessment.result is not None
                     and self.assessment.quality.can_generate_report)
        busy = self.job is not None
        is_custom = self.profile.currentData() == "custom"
        issue = ""
        if ready and is_custom:
            if not checked_values(self.cost_types):
                issue = "Bitte mindestens eine Kostenart auswählen."
            elif not any(box.isChecked() for box in (self.overview, self.monthly, self.rankings)):
                issue = "Bitte mindestens eine Auswertung auswählen."
        self.custom_hint.setText(issue)
        self.custom_hint.setVisible(bool(issue))
        self.top_n.setEnabled(self.rankings.isChecked())
        self.controls.setEnabled(not busy)
        self.config_box.setEnabled(ready and not busy)
        self.export_box.setEnabled(ready and not busy)
        scope_ready = (ready and not busy and bool(checked_values(self.centers))
                       and bool(checked_values(self.months)) and self.year.currentData() is not None)
        self.article_button.setEnabled(scope_ready)
        self.export_button.setEnabled(scope_ready and not issue
            and (self.pdf.isChecked() or self.pptx.isChecked())
            and bool(self.folder.text().strip()) and bool(self.name.text().strip()))
        self.open_pdf.setEnabled(not busy and any(p.suffix == ".pdf" for p in self.created))
        self.open_pptx.setEnabled(not busy and any(p.suffix == ".pptx" for p in self.created))

    def check_all(self, widget, check):
        values = set(widget.values()) if isinstance(widget, MonthGrid) else {
            widget.item(i).data(Qt.ItemDataRole.UserRole) for i in range(widget.count())}
        set_checks(widget, values if check else set())
        self.update_enabled()

    def choose_file(self):
        filename, _ = QFileDialog.getOpenFileName(self, "Controlling-Export wählen", "",
                                                 "Controlling-Export (*.csv *.xlsx)")
        if filename:
            self.start_import(Path(filename))

    def dragEnterEvent(self, event):
        if self.job is None and event.mimeData().hasUrls():
            urls = event.mimeData().urls()
            if len(urls) == 1 and urls[0].isLocalFile() and Path(urls[0].toLocalFile()).suffix.lower() in {".csv", ".xlsx"}:
                event.acceptProposedAction()

    def dropEvent(self, event):
        if self.job is None and event.mimeData().hasUrls():
            urls = event.mimeData().urls()
            if len(urls) == 1 and urls[0].isLocalFile():
                self.start_import(Path(urls[0].toLocalFile()))
                event.acceptProposedAction()

    def run_job(self, action, on_done, status):
        self.job = Job(action, self)
        self.job.progress.connect(self.status.setText)
        self.job.finished.connect(self.job_finished)
        self.on_done = on_done
        self.status.setText(status)
        self.progress.show()
        self.update_enabled()
        self.job.start()

    def job_finished(self):
        job = self.job
        self.job = None
        self.progress.hide()
        self.update_enabled()
        job.deleteLater()
        if job.error:
            self.status.setText("Vorgang fehlgeschlagen: " + job.error)
            QMessageBox.warning(self, "Vorgang fehlgeschlagen", job.error)
        else:
            self.on_done(job.value)

    def start_import(self, path, *, year=None, sheet=None):
        if self.job is not None:
            return
        self.source = Path(path)
        self.source_label.setText(self.source.name)
        self.source_label.setToolTip(str(self.source))
        self.assessment = None
        self.created = ()
        self.centers.clear()
        self.cost_types.clear()
        self.resize_station_list()
        self.year.clear()
        self.months.clear()
        self.quality_badge.setText("Import läuft …")
        self.quality_badge.setStyleSheet("")
        self.quality_explanation.clear()
        self.quality_explanation.hide()
        self.summary.clear()
        self.findings.clear()
        self.run_job(lambda progress: load_source(path, year=year, sheet=sheet),
                     lambda response: self.import_done(response, year, sheet), "Datei wird eingelesen und geprüft …")

    def import_done(self, response, year, sheet):
        self.assessment = response.assessment
        quality = self.assessment.quality
        colors = {"GRÜN": ("#125631", "#C9F0D8"), "GELB": ("#704A00", "#FFE6A3"),
                  "ROT": ("#8B1E26", "#FFD2D6")}
        foreground, background = colors[quality.status]
        self.quality_badge.setText("●  " + quality.status)
        self.quality_badge.setStyleSheet(
            f"font-size: 20px; font-weight: bold; color: {foreground}; "
            f"background-color: {background}; border-radius: 6px; padding: 4px 10px;")
        explanation = ""
        if quality.status == "GELB":
            explanation = ("Ein Bericht kann erstellt werden. Die Ampel bewertet die gesamte Datei, "
                           "auch bei Auswahl eines einzelnen Berichtsjahres.")
            if any(f.code == "different_year_coverage" for f in quality.findings):
                explanation += ("\nDie Jahre decken unterschiedliche Monate ab. Wähle für einen "
                                "Jahresvergleich dieselben Monate in beiden Jahren.")
        self.quality_explanation.setText(explanation)
        self.quality_explanation.setVisible(bool(explanation))
        self.findings.setPlainText("\n\n".join(
            f"[{f.severity}] {f.message}" + (f" ({f.count})" if f.count is not None else "")
            + ("\n" + "\n".join(f.details) if f.details else "") for f in quality.findings))
        result = self.assessment.result
        if result is None:
            self.summary.setText("Import nicht möglich. Die Befunde zeigen den Grund.")
            self.status.setText("Import gesperrt.")
            self.update_enabled()
            if response.sheets and sheet is None:
                choice, ok = QInputDialog.getItem(self, "Tabellenblatt auswählen",
                    "Welches Tabellenblatt enthält die Controlling-Daten?", list(response.sheets), 0, False)
                if ok:
                    self.start_import(self.source, year=year, sheet=choice)
            elif year is None and any("Jahresangabe fehlt" in f.message for f in quality.findings):
                from datetime import date
                chosen, ok = QInputDialog.getInt(self, "Importjahr fehlt",
                    "Zu welchem Jahr gehören die Monatsspalten ohne Jahresangabe?",
                    date.today().year, 1900, 2199)
                if ok:
                    self.start_import(self.source, year=chosen, sheet=sheet)
            return
        row_count = f"{result.source_rows:,}".replace(",", ".")
        self.summary.setText(f"{row_count} Datenzeilen  ·  {len(result.source_cost_centers)} Kostenstellen\n"
            f"{len(result.source_cost_types)} Kostenarten  ·  {len(result.periods)} Monate"
            + (f"\nZeitraum: {result.periods[0]} bis {result.periods[-1]}" if result.periods else "")
            + (f"\nTabellenblatt: {result.source_sheet}" if result.source_sheet else ""))
        self.findings.appendPlainText("\nErkannte Kostenarten:\n" + "\n".join(result.source_cost_types))
        self.findings.moveCursor(QTextCursor.MoveOperation.Start)
        self.centers.blockSignals(True)
        for label in result.source_cost_centers:
            add_checked(self.centers, label, label)
        self.centers.blockSignals(False)
        self.cost_types.blockSignals(True)
        for label in result.source_cost_types:
            add_checked(self.cost_types, label, label)
        self.cost_types.blockSignals(False)
        self.resize_station_list()
        years = sorted({p.year for p in result.periods}, reverse=True)
        self.year.blockSignals(True)
        if len(years) > 1:
            self.year.addItem("Jahr auswählen …", None)
        for y in years:
            self.year.addItem(str(y), y)
        self.year.setCurrentIndex(0)
        self.year.blockSignals(False)
        self.update_months()
        if not self.folder.text():
            self.folder.setText(str(self.source.parent))
        self.status.setText({"GRÜN": "Import abgeschlossen. Auswertung konfigurieren.",
                             "GELB": "Import mit Warnungen. Bitte Befunde prüfen; Export möglich.",
                             "ROT": "Kritische Datenfehler. Export gesperrt."}[quality.status])
        self.update_enabled()

    def resize_station_list(self):
        # Fit up to six complete station rows; larger sets remain scrollable.
        rows = min(self.centers.count(), 6)
        if rows:
            row_height = max(self.centers.sizeHintForRow(i) for i in range(rows))
            height = rows * row_height + 2 * self.centers.frameWidth() + 8
        else:
            height = 64
        self.centers.setFixedHeight(max(64, height))

    def update_months(self, *args):
        self.months.blockSignals(True)
        self.months.clear()
        if self.assessment and self.assessment.result:
            for period in self.assessment.result.periods:
                if period.year == self.year.currentData():
                    add_checked(self.months, MONTH_NAMES[period.month - 1], period)
        self.months.blockSignals(False)
        self.update_enabled()

    def select_dhzc(self):
        if not self.assessment or not self.assessment.result:
            return
        selection = resolve_station_selection(self.assessment.result.source_cost_centers, DHZC_DEFAULT_REPORT_STATIONS)
        if selection.missing or selection.ambiguous:
            QMessageBox.warning(self, "DHZC-Auswahl nicht eindeutig",
                "Auswahl unverändert.\nFehlend: " + (", ".join(selection.missing) or "–")
                + "\nMehrdeutig: " + (", ".join(selection.ambiguous) or "–"))
            return
        set_checks(self.centers, set(selection.selected))
        self.update_enabled()

    def choose_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Ausgabeordner wählen", self.folder.text())
        if folder:
            self.folder.setText(folder)

    def selected_report_scope(self, *, cost_types=None):
        return ReportConfig(checked_values(self.centers), self.year.currentData(),
                            checked_values(self.months), cost_types=cost_types)

    def open_article_analysis(self):
        if self.article_button.isEnabled():
            dialog = ArticleAnalysisDialog(self.assessment.result, self.selected_report_scope(), self)
            dialog.open()

    def start_export(self):
        if not self.export_button.isEnabled() or self.job is not None:
            return
        formats = tuple(fmt for fmt, box in (("pdf", self.pdf), ("pptx", self.pptx)) if box.isChecked())
        try:
            paths = output_paths(self.folder.text(), self.name.text(), formats)
        except (ValueError, OSError) as exc:
            QMessageBox.warning(self, "Ausgabepfad prüfen", str(exc))
            return
        profile, design = self.profile.currentData(), self.design.currentData()
        options = None
        cost_types = None
        if profile == "custom":
            selected = checked_values(self.cost_types)
            if len(selected) != self.cost_types.count():
                cost_types = selected
            options = CustomReportOptions(self.scope.currentData(), self.top_n.currentData(),
                self.overview.isChecked(), self.monthly.isChecked(), self.rankings.isChecked())
        config = self.selected_report_scope(cost_types=cost_types)
        result = self.assessment.result
        self.created = ()
        self.run_job(lambda progress: create_reports(result, config, paths, profile=profile,
            design=design, options=options, progress=progress), self.export_done, "Bericht wird vorbereitet …")

    def export_done(self, response):
        self.created = response.created
        self.status.setText(f"{len(response.created)} Datei(en) erstellt."
            + (" Fehler: " + "; ".join(response.errors) if response.errors else ""))
        self.update_enabled()
        if response.errors:
            QMessageBox.warning(self, "Export nicht vollständig", "\n".join(response.errors)
                + ("\nErfolgreich erstellte Dateien können geöffnet werden." if response.created else ""))

    def open_result(self, suffix):
        for path in self.created:
            if path.suffix == suffix:
                if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.resolve()))):
                    QMessageBox.warning(self, "Datei öffnen", f"Bitte Datei manuell öffnen: {path}")
                return

    def closeEvent(self, event):
        if self.job is not None:
            QMessageBox.information(self, "Vorgang läuft", "Bitte warte, bis der laufende Import oder Export beendet ist.")
            event.ignore()
        else:
            event.accept()


def main():
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
