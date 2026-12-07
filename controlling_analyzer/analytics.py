"""Deterministic, cent-exact standard-report analytics, without UI or charts."""
from collections import Counter, defaultdict
from dataclasses import dataclass

from .models import ImportResult, Period
from .quality import Finding, QualityReport, Severity, assess_quality
from .validation import ImportValidationError


@dataclass(frozen=True)
class ReportConfig:
    cost_centers: tuple[str, ...] | None = None
    year: int | None = None
    periods: tuple[Period, ...] | None = None


@dataclass(frozen=True)
class ItemCosts:
    key: tuple[str, ...]
    label: str
    original_texts: tuple[str, ...]
    cost_types: tuple[str, ...]
    monthly_cents: tuple[int, ...]

    @property
    def total_cents(self):
        return sum(self.monthly_cents)


@dataclass(frozen=True)
class CategoryCosts:
    name: str
    monthly_cents: tuple[int, ...]
    items: tuple[ItemCosts, ...]

    @property
    def total_cents(self):
        return sum(self.monthly_cents)

    def top(self, n: int):
        return self.items[:n]


@dataclass(frozen=True)
class ScopeCosts:
    cost_centers: tuple[str, ...]
    monthly_cents: tuple[int, ...]
    categories: tuple[CategoryCosts, ...]
    items: tuple[ItemCosts, ...]

    @property
    def total_cents(self):
        return sum(self.monthly_cents)

    def top(self, n: int):
        return self.items[:n]


@dataclass(frozen=True)
class StandardReport:
    periods: tuple[Period, ...]
    group: ScopeCosts
    stations: tuple[ScopeCosts, ...]
    quality: QualityReport


def resolve_periods(result: ImportResult, config: ReportConfig) -> tuple[Period, ...]:
    """Single-year reports; require an explicit choice with multi-year input."""
    available = set(result.periods)
    if config.periods is not None:
        selected = tuple(config.periods)
        if not selected or len(set(selected)) != len(selected):
            raise ImportValidationError("Berichtsmonate fehlen oder wurden doppelt ausgewählt.")
        if not set(selected) <= available:
            raise ImportValidationError("Ausgewählte Berichtsmonate fehlen im Export.")
    else:
        selected = tuple(p for p in available if config.year is None or p.year == config.year)
    years = {p.year for p in selected}
    if len(years) != 1 or (config.year is not None and years != {config.year}):
        raise ImportValidationError("Bitte ein einzelnes vorhandenes Berichtsjahr auswählen.")
    return tuple(sorted(selected))


def common_year_periods(result: ImportResult, year: int, comparison_year: int):
    """Return aligned period selections for two separate comparable reports."""
    if year == comparison_year:
        raise ImportValidationError("Für einen Jahresvergleich zwei verschiedene Jahre wählen.")
    months = {p.month for p in result.periods if p.year == year} & {
        p.month for p in result.periods if p.year == comparison_year}
    if not months:
        raise ImportValidationError("Keine gemeinsamen Berichtsmonate im Export.")
    return tuple(tuple(Period(y, m) for m in sorted(months)) for y in (year, comparison_year))


class _ItemAccumulator:
    def __init__(self, size):
        self.monthly = [0] * size
        self.labels = Counter()
        self.texts = set()
        self.categories = set()

    def add(self, booking, index):
        self.monthly[index] += booking.amount_cents
        self.labels[booking.description or booking.original_text] += 1
        self.texts.add(booking.original_text)
        self.categories.add(booking.cost_type)

    def finish(self, key):
        # Most frequent description, lexical tie-break, independent of row order.
        label = min(self.labels, key=lambda s: (-self.labels[s], s))
        if key[0] == "material":
            label = f"{key[1]} / {label}"
        return ItemCosts(key, label, tuple(sorted(self.texts)),
                         tuple(sorted(self.categories)), tuple(self.monthly))


def _rank(items):
    return tuple(sorted((acc.finish(key) for key, acc in items.items()),
                        key=lambda item: (-item.total_cents, item.key)))


class _ScopeAccumulator:
    def __init__(self, size):
        self.monthly = [0] * size
        self.category_monthly = defaultdict(lambda: [0] * size)
        self.items = defaultdict(lambda: _ItemAccumulator(size))
        self.category_items = defaultdict(lambda: defaultdict(lambda: _ItemAccumulator(size)))

    def add(self, booking, index):
        self.monthly[index] += booking.amount_cents
        self.category_monthly[booking.cost_type][index] += booking.amount_cents
        self.items[booking.item_key].add(booking, index)
        self.category_items[booking.cost_type][booking.item_key].add(booking, index)

    def finish(self, centers):
        return ScopeCosts(centers, tuple(self.monthly), tuple(
            CategoryCosts(name, tuple(self.category_monthly[name]),
                          _rank(self.category_items[name]))
            for name in sorted(self.category_monthly)), _rank(self.items))


def _sum_monthly(rows, size):
    rows = tuple(rows)
    if any(len(row) != size for row in rows):
        raise ImportValidationError("Interner Fehler: Monatsreihen haben unterschiedliche Längen.")
    return tuple(sum(row[i] for row in rows) for i in range(size))


def _require_equal(left, right, context):
    if left != right:
        raise ImportValidationError(f"Interner Summenabgleich fehlgeschlagen: {context}.")


def validate_report(report: StandardReport):
    """Recheck all output balances, including monthly amounts and item keys."""
    report.quality.require_valid()
    size = len(report.periods)
    if not size or tuple(sorted(set(report.periods))) != report.periods:
        raise ImportValidationError("Ungültiger Berichtszeitraum.")
    if len({p.year for p in report.periods}) != 1:
        raise ImportValidationError("Berichtsjahre dürfen nicht vermischt werden.")
    _require_equal(report.group.cost_centers, report.quality.resolved_cost_centers, "Stationsauswahl")
    _require_equal(tuple(s.cost_centers for s in report.stations),
                   tuple((c,) for c in report.group.cost_centers), "Einzelstationsauswahl")
    for scope in (report.group, *report.stations):
        if len({c.name for c in scope.categories}) != len(scope.categories):
            raise ImportValidationError("Interner Fehler: doppelte Kostenart.")
        for items in (scope.items, *(c.items for c in scope.categories)):
            if len({i.key for i in items}) != len(items) or tuple(sorted(items, key=lambda i: (-i.total_cents, i.key))) != items:
                raise ImportValidationError("Interner Fehler: ungültige Positionsrangfolge.")
            if any(type(v) is not int for i in items for v in i.monthly_cents):
                raise ImportValidationError("Interner Fehler: Beträge müssen ganzzahlige Cent sein.")
        _require_equal(scope.monthly_cents, _sum_monthly((c.monthly_cents for c in scope.categories), size), "Kostenarten / Gesamt")
        _require_equal(scope.monthly_cents, _sum_monthly((i.monthly_cents for i in scope.items), size), "Positionen / Gesamt")
        by_item = defaultdict(list)
        for category in scope.categories:
            _require_equal(category.monthly_cents, _sum_monthly((i.monthly_cents for i in category.items), size), "Positionen / Kostenart")
            for item in category.items:
                by_item[item.key].append(item.monthly_cents)
        _require_equal({i.key: i.monthly_cents for i in scope.items},
                       {key: _sum_monthly(rows, size) for key, rows in by_item.items()}, "Positionen über Kostenarten")
    _require_equal(report.group.monthly_cents, _sum_monthly((s.monthly_cents for s in report.stations), size), "Stationsgruppe / Einzelstationen")
    # Category and item totals must also reconcile across stations.
    def merge(rows):
        accumulator = defaultdict(list)
        for key, monthly in rows:
            accumulator[key].append(monthly)
        return {key: _sum_monthly(values, size) for key, values in accumulator.items()}
    _require_equal({c.name: c.monthly_cents for c in report.group.categories},
                   merge((c.name, c.monthly_cents) for s in report.stations for c in s.categories), "Kostenarten über Stationen")
    _require_equal({i.key: i.monthly_cents for i in report.group.items},
                   merge((i.key, i.monthly_cents) for s in report.stations for i in s.items), "Positionen über Stationen")
    _require_equal({(c.name, i.key): i.monthly_cents for c in report.group.categories for i in c.items},
                   merge(((c.name, i.key), i.monthly_cents) for s in report.stations for c in s.categories for i in c.items), "Kostenartenpositionen über Stationen")


def build_standard_report(result: ImportResult, config: ReportConfig = ReportConfig(), *, station_aliases=None, known_cost_types=None, expected_periods=()) -> StandardReport:
    """Validate the entire source, aggregate the selection and reconcile with source totals."""
    quality = assess_quality(result, selected_cost_centers=config.cost_centers,
                             station_aliases=station_aliases, known_cost_types=known_cost_types,
                             expected_periods=expected_periods)
    quality.require_valid()
    periods = resolve_periods(result, config)
    centers = quality.resolved_cost_centers
    if not centers:
        raise ImportValidationError("Keine Kostenstellen im Bericht ausgewählt.")
    index = {p: i for i, p in enumerate(periods)}
    group = _ScopeAccumulator(len(periods))
    station_acc = {c: _ScopeAccumulator(len(periods)) for c in centers}
    for b in result.bookings:
        if b.cost_center in station_acc and b.period in index:
            group.add(b, index[b.period])
            station_acc[b.cost_center].add(b, index[b.period])
    scopes = tuple(station_acc[c].finish((c,)) for c in centers)
    for scope in scopes:
        independently_imported = tuple(result.source_station_period_totals.get((scope.cost_centers[0], p), 0) for p in periods)
        _require_equal(scope.monthly_cents, independently_imported, "Stationsmonate / Quelle")
    report = StandardReport(periods, group.finish(centers), scopes, quality)
    validate_report(report)
    quality = QualityReport((*quality.findings, Finding(
        "report_reconciliation_passed", Severity.INFO,
        "Berichtsauswahl, Stations-, Kostenarten- und Positionssummen stimmen centgenau überein.")), centers)
    return StandardReport(periods, report.group, scopes, quality)
