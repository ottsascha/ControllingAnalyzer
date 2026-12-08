"""Shared, renderer-independent pages for PDF and PowerPoint reports."""
from dataclasses import dataclass
from textwrap import wrap

from .analytics import StandardReport, validate_report
from .models import Period

COLORS = ("#135B86", "#E29036", "#258D82", "#8B5AA6", "#AD5461")
NAVY = "#12324C"
MUTED = "#52697A"
SOURCE = "Quelle: lokaler Controlling-Export | Nettokosten in EUR"
PROFILES = ("management", "standard", "detail", "custom")
PROFILE_NAMES = {"management": "Managementbericht", "standard": "Standardbericht",
                 "detail": "Detailbericht", "custom": "Individueller Bericht"}
SCOPE_CHOICES = (("Als Gruppe", "group"), ("Einzeln", "stations"), ("Gruppe und einzeln", "both"))
TOP_COUNTS = (3, 5, 10, 20)


@dataclass(frozen=True)
class CustomReportOptions:
    scope: str = "group"
    top_n: int = 10
    overview: bool = True
    monthly: bool = True
    rankings: bool = True

    def __post_init__(self):
        if self.scope not in {value for _, value in SCOPE_CHOICES}:
            raise ValueError("Bitte eine gültige Stationsdarstellung wählen.")
        if self.top_n not in TOP_COUNTS:
            raise ValueError("Bitte Top 3, 5, 10 oder 20 wählen.")
        if not (self.overview or self.monthly or self.rankings):
            raise ValueError("Bitte mindestens eine Auswertung auswählen.")


def money(cents):
    sign = "-" if cents < 0 else ""
    euros, cent = divmod(abs(cents), 100)
    return f"{sign}{euros:,}".replace(",", ".") + f",{cent:02d} EUR"


def article_month_status(month):
    if month.amount_cents is None:
        return "Fehlt im Export"
    return "" if month.booking_count else "Keine Buchung"


def article_total_label(costs):
    if costs.total_cents is None:
        return "Keine Summe verfügbar"
    if any(month.amount_cents is None for month in costs.months):
        return "Summe der verfügbaren Monate"
    return "Gesamtsumme"


@dataclass(frozen=True)
class Series:
    label: str
    cents: tuple[int | None, ...]


@dataclass(frozen=True)
class ChartSpec:
    kind: str  # bar or line
    categories: tuple[str, ...]
    series: tuple[Series, ...]


@dataclass(frozen=True)
class Page:
    title: str
    scope: str
    chart: ChartSpec | None = None
    lines: tuple[str, ...] = ()
    metric: str = ""
    note: str = ""
    cost_table: tuple[tuple[str, str, str], ...] = ()


def compact(text, max_chars=43):
    text = " ".join(text.split())
    return text if len(text) <= max_chars else text[:max_chars - 3] + "..."


def period_label(periods):
    months = ", ".join(f"{p.month:02d}" for p in periods)
    return f"{periods[0].year} | Monate: {months}"


def _chunks(lines, size):
    return [lines[i:i + size] for i in range(0, len(lines), size)]


def _balanced_chunks(values, max_size):
    """Partition a comparison without leaving a one-series remainder."""
    if not values:
        return []
    count = (len(values) + max_size - 1) // max_size
    small, extra = divmod(len(values), count)
    batches, offset = [], 0
    for i in range(count):
        size = small + int(i < extra)
        batches.append(values[offset:offset + size])
        offset += size
    return batches


def _text_pages(title, scope, lines, *, metric="", note=""):
    # Both renderers have 25 pt line spacing. Ten metric lines or thirteen
    # normal lines fit above the footer/note in the neutral and branded designs.
    # Preserve complete wrapped statements and avoid nearly empty last pages.
    capacity = 10 if metric else 13
    groups = [tuple(wrap(line, 88) or [""]) for line in lines]
    pages, current, used = [], [], 0
    for group in groups:
        if used and used + len(group) > capacity:
            pages.append(current)
            current, used, capacity = [], 0, 13
        # Exceptional very long source labels can span more than one page.
        while len(group) > capacity:
            pages.append([group[:capacity]])
            group, capacity = group[capacity:], 13
        current.append(group)
        used += len(group)
    if current or not pages:
        pages.append(current)
    if len(pages) > 1:
        previous, last = pages[-2], pages[-1]
        while sum(map(len, last)) < 3 and previous:
            moved = previous[-1]
            remaining = sum(map(len, previous)) - len(moved)
            if remaining < 4 or sum(map(len, last)) + len(moved) > 13:
                break
            last.insert(0, previous.pop())
    chunks = [tuple(part for group in page for part in group) for page in pages]
    return [Page(title if idx == 0 else title + " (Fortsetzung)", scope,
                 lines=chunk, metric=metric if idx == 0 else "", note=note)
            for idx, chunk in enumerate(chunks)]


def build_article_pages(costs, article_labels):
    periods = tuple(month.period for month in costs.months)
    scope = (costs.cost_centers[0] if len(costs.cost_centers) == 1
             else f"{len(costs.cost_centers)} ausgewählte Kostenstellen")
    rows = [("Monat", "Nettokosten", "Datenlage")]
    for month in costs.months:
        value = "–" if month.amount_cents is None else money(month.amount_cents)
        rows.append((str(month.period), value, article_month_status(month)))
    total = costs.total_cents
    rows.append((article_total_label(costs), "–" if total is None else money(total), ""))
    summary = Page("Artikelauswertung", scope, cost_table=tuple(rows))
    selection = _text_pages("Ausgewählte Kostenstellen und Artikel", period_label(periods),
                            ("Kostenstellen", *costs.cost_centers, "Artikel",
                             *(article_labels[key] for key in costs.article_keys)))
    return (summary, *selection)


def _custom_pages(pages, report, options, bar, line):
    group = report.group
    centers = group.cost_centers
    period = period_label(report.periods)
    categories = report.selected_cost_types
    category_lines = ["Kostenarten: Alle"] if categories is None else ["Ausgewählte Kostenarten:", *categories]
    pages.extend(_text_pages(PROFILE_NAMES["custom"], "Berichtsauswahl",
        [f"Berichtszeitraum: {period}", f"Datenqualität: {report.quality.status}",
         "Ausgewählte Kostenstellen:", *centers, *category_lines]))

    if len(centers) == 1 or options.scope == "stations":
        scopes = [(s, s.cost_centers[0]) for s in report.stations]
    else:
        scopes = [(group, f"Stationsgruppe ({len(centers)} Kostenstellen)")]
        if options.scope == "both":
            scopes.extend((s, s.cost_centers[0]) for s in report.stations)

    def ranking(items, context):
        batches = _chunks(items, 10)
        for i, batch in enumerate(batches):
            title = f"Top {options.top_n} Positionen"
            if len(batches) > 1:
                title += f" ({i + 1}/{len(batches)})"
            bar(title, context, [item.label for item in batch],
                [item.total_cents for item in batch], ranks=True, rank_offset=i * 10)

    for scope, context in scopes:
        if options.overview:
            pages.extend(_text_pages("Kostenübersicht", context, [f"Berichtszeitraum: {period}"],
                                     metric=money(scope.total_cents)))
            by_cost = sorted(scope.categories, key=lambda cat: (-cat.total_cents, cat.name))
            for batch in _chunks(by_cost, 10):
                bar("Kosten nach Kostenart", context, [cat.name for cat in batch],
                    [cat.total_cents for cat in batch])
        if options.monthly:
            line("Nettokosten im Monatsverlauf", context, ("Nettokosten (EUR)",), (scope.monthly_cents,))
        if options.rankings:
            if not scope.items:
                pages.extend(_text_pages("Top-Positionen", context,
                                         ["Keine Buchungen in der Berichtsauswahl."]))
            ranking(scope.top(options.top_n), context)
            if len(scope.categories) > 1:
                for category in scope.categories:
                    ranking(category.top(options.top_n), f"{context} | {category.name}")


def build_report_pages(report: StandardReport, profile="detail", *, options=None):
    validate_report(report)
    if profile not in PROFILES:
        raise ValueError(f"Unbekanntes Berichtsprofil: {profile}")
    pages = []
    group = report.group
    scope = f"Stationsgruppe ({len(group.cost_centers)} Kostenstellen)"
    periods = report.periods
    all_months = tuple(Period(periods[0].year, m) for m in range(periods[0].month, periods[-1].month + 1))
    missing = set(all_months) - set(periods)
    month_labels = tuple(f"{p.month:02d}/{str(p.year)[2:]}" for p in all_months)
    date_note = "Lücken = nicht im Bericht enthaltene Monate; keine Nullwerte." if missing else "Monatswerte der ausgewählten Berichtsmonate."

    def line(title, context, labels, amounts, note=""):
        series = tuple(Series(label, tuple(dict(zip(periods, values)).get(p) for p in all_months))
                       for label, values in zip(labels, amounts))
        pages.append(Page(title, context, ChartSpec("line", month_labels, series),
                          note=" ".join(filter(None, (note, date_note)))))

    def bar(title, context, labels, amounts, note="", *, ranks=False, rank_offset=0):
        if not labels:
            return
        prefix = tuple(f"{i + rank_offset + 1}. " for i in range(len(labels))) if ranks else ("",) * len(labels)
        full = tuple(p + s for p, s in zip(prefix, labels))
        # Two-line category labels avoid most separate label pages.
        wrapped = [wrap(s, 43) or [""] for s in full]
        short = tuple("\n".join(parts if len(parts) <= 2 else [parts[0], compact(" ".join(parts[1:]), 43)])
                      for parts in wrapped)
        clipped = any(len(parts) > 2 for parts in wrapped)
        pages.append(Page(title, context, ChartSpec("bar", short, (Series("Nettokosten (EUR)", tuple(amounts)),)),
                          note=note + (" Vollständige Bezeichnungen auf der Folgeseite." if clipped else "")))
        if clipped:
            pages.extend(_text_pages("Bezeichnungen zum Diagramm", context, full))

    if profile == "custom":
        _custom_pages(pages, report, options or CustomReportOptions(), bar, line)
        return tuple(pages + _quality_pages(report))

    pages.extend(_text_pages("Controlling-" + PROFILE_NAMES[profile], scope + " | Gesamtkosten",
        [f"Datenqualität: {report.quality.status}", f"Berichtszeitraum: {period_label(periods)}",
         "Ausgewählte Kostenstellen:", *group.cost_centers], metric=money(group.total_cents),
        note="Nettokosten einschließlich Gutschriften und Korrekturen; keine Hochrechnung."))
    for batch in _chunks(report.stations, 10):
        bar("Kosten je Station", scope, [s.cost_centers[0] for s in batch], [s.total_cents for s in batch])
    line("Gesamtkosten im Monatsverlauf", scope, ("Nettokosten (EUR)",), (group.monthly_cents,))
    categories = sorted(group.categories, key=lambda c: (-c.total_cents, c.name))
    if profile == "management" and len(categories) > 10:
        first, rest = categories[:9], categories[9:]
        bar("Wesentliche Kostenarten", scope, [c.name for c in first] + [f"Übrige Kostenarten ({len(rest)})"],
            [c.total_cents for c in first] + [sum(c.total_cents for c in rest)])
    else:
        for batch in _chunks(categories, 10):
            bar("Kosten nach Kostenart", scope, [c.name for c in batch], [c.total_cents for c in batch])
    items = group.top(10)
    bar("Top 10 über alle Kostenarten", scope, [i.label for i in items], [i.total_cents for i in items], ranks=True)
    if profile == "management":
        batches = _balanced_chunks(report.stations, 5)
        for idx, batch in enumerate(batches, 1):
            names = tuple(s.cost_centers[0] for s in batch)
            if len(batch) == 1:
                # With no legend the full station identity must be on the page.
                title, context = "Stationskosten im Monatsverlauf", names[0]
            else:
                title = "Stationskosten im Vergleich"
                context = scope
                if len(batches) > 1:
                    title += f" ({idx}/{len(batches)})"
                    context += f" | Teil {idx} von {len(batches)}"
            clipped = any(len(name) > 38 for name in names) and len(batch) > 1
            labels = tuple(f"{i + 1}. {compact(name, 34)}" if clipped else compact(name, 38)
                           for i, name in enumerate(names))
            line(title, context, labels, [s.monthly_cents for s in batch],
                 "Vollständige Stationsbezeichnungen auf der Folgeseite." if clipped else "")
            if clipped:
                pages.extend(_text_pages("Stationsbezeichnungen zum Diagramm", context,
                                         [f"{i + 1}. {name}" for i, name in enumerate(names)]))
        for station in report.stations:
            items = station.top(5)
            bar("Top 5 Kostentreiber je Station", station.cost_centers[0], [i.label for i in items],
                [i.total_cents for i in items], ranks=True)
    for category in (() if profile == "management" else group.categories):
        context = f"{scope} | {category.name}"
        items = category.top(5)
        bar("Top 5 Positionen", context, [i.label for i in items], [i.total_cents for i in items], ranks=True)
        full = tuple(f"{n + 1}. {i.label}" for n, i in enumerate(items))
        short = tuple(compact(s, 36) for s in full)
        line("Monatsverlauf der Top 5", context, short, [i.monthly_cents for i in items],
             "Feste Rangfolge des Berichtszeitraums. Bezeichnungen wie im vorherigen Balkendiagramm.")
    for station in (() if profile == "management" else report.stations):
        context = station.cost_centers[0]
        pages.extend(_text_pages("Einzelstation", context + " | Gesamtkosten", [
            f"Berichtszeitraum: {period_label(periods)}",
            f"Kostenarten mit Buchungen: {len(station.categories)}",
            *( ["Keine Buchungen im ausgewählten Zeitraum."] if not station.items else [])],
            metric=money(station.total_cents)))
        line("Stationskosten im Monatsverlauf", context, ("Nettokosten (EUR)",), (station.monthly_cents,))
        for category in station.categories:
            context = f"{station.cost_centers[0]} | {category.name}"
            items = category.top(10)
            bar("Top 10 Positionen", context, [i.label for i in items], [i.total_cents for i in items], ranks=True)
            for idx, item in enumerate(items if profile == "detail" else (), 1):
                # Full item identity on the chart page, not just in a legend.
                line(f"Monatsverlauf | Rang {idx}", context,
                     (compact(item.label, 36),), (item.monthly_cents,),
                     f"Periodensumme: {money(item.total_cents)}.")
                pages[-1] = Page(pages[-1].title, context, pages[-1].chart,
                            lines=tuple(wrap(item.label, 88))[:2], note=pages[-1].note + (" Vollständige Bezeichnung auf der Folgeseite." if len(wrap(item.label, 88)) > 2 else ""))
                if len(wrap(item.label, 88)) > 2:
                    pages.extend(_text_pages("Vollständige Positionsbezeichnung", context, [item.label]))
    return tuple(pages + _quality_pages(report))


def _quality_pages(report):
    findings = []
    for f in report.quality.findings:
        count = f" ({f.count})" if f.count is not None else ""
        findings.append(f"[{f.severity}] {f.message}{count}")
        findings.extend(f"    {detail}" for detail in f.details)
    return _text_pages("Datenqualität und Plausibilität", "Gesamter Quellexport / Berichtsauswahl",
        [f"Ampel: {report.quality.status}", "Importbefunde beziehen sich auf den gesamten Export. Berichtszahlen beziehen sich auf die Auswahl.",
         "Die Ampel bestätigt die definierten Prüfungen, nicht die Vollständigkeit des Quellsystems.",
         "Rankings nach Nettokosten des gesamten Berichtszeitraums; keine Mengenanalyse.",
         "Materialnummern gruppiert; innerhalb der Kostenarten bleiben Zuordnungen getrennt.", *findings])
