# M3a – Analytics-Kern

Stand: 07.12.2026 · Aufbauend auf M2. PDF und PPTX folgen in M3b; noch keine GUI.

## Bedienung im Terminal

Der bisherige Importbefehl funktioniert unverändert. `--report-summary` ergänzt
nach erfolgreichem Import die ausgewählten Stationssummen, Monats- und
Kostenartensummen und die Top 10. Das ist zunächst ein lokaler Test der
Berechnungsgrundlage, noch keine fertige Berichtsausgabe.

- `--station` mehrfach: ausgewählte Kostenstellen/Aliase; ohne Angabe alle.
- `--year`: Jahr für Monatsspalten ohne explizites Jahr (Importparameter).
- `--report-year`: ein Berichtsjahr aus einem mehrjährigen Export.
- `--report-period JJJJ-MM` mehrfach: explizite Auswahl verfügbarer Monate.
- `--exact-stations`: deaktiviert die DHZC-Aliaszuordnung.

## Schnittstelle für PDF, PPTX und spätere GUI

```python
from controlling_analyzer.analytics import ReportConfig, build_standard_report, validate_report

report = build_standard_report(result, ReportConfig(
    cost_centers=("W1i", "WD1i", "WD2i"), year=2025,
))
validate_report(report)
```

Eine spätere GUI übergibt die Originalkostenstellen mit `station_aliases={}`.
Der unveränderliche Bericht enthält die chronologischen `periods`, die
`group`, die `stations` und `quality` (Importprüfung für gesamten Export plus
Berichtsabgleich). `monthly_cents` enthält Werte in der Reihenfolge von
`periods`; `total_cents` ist deren exakte Summe. Kategorie- und Positionssummen
sind zusätzlich auf jeder Stationsebene verfügbar.

| Ausgabe | Datenzugriff |
| --- | --- |
| Gruppenkosten | `report.group.total_cents` |
| Gruppen-Top-10 | `report.group.top(10)` |
| Gruppen-Top-5 je Kostenart | `category.top(5)` für jede `report.group.categories` |
| Einzelstations-Top-10 je Kostenart | `category.top(10)` in `station.categories` |
| Monatstrend einer Position | `item.monthly_cents` |

Ranglisten basieren auf den signierten Nettokosten des gesamten gewählten
Zeitraums (feste Auswahl für Monatsverläufe). Gleichstand: stabil nach
Positionsschlüssel. Materialnummern werden global über Kostenarten hinweg
zusammengeführt, innerhalb einer Kostenart jedoch getrennt aggregiert.
Freitextschlüssel enthalten die Kostenart. Alle Originaltexte und zugehörigen
Kostenarten bleiben am aggregierten Item verfügbar. Anzeigebezeichnung ist
die am häufigsten gebuchte Beschreibung, bei Gleichstand lexikalisch.
Kostenarten und Positionen ohne Buchung im Auswahlzeitraum werden nicht
künstlich erzeugt; eine vorhandene Station ohne Buchungen ist als Nullreihe
enthalten. Vorhandene Monate ohne Buchungen erhalten Null, nicht vorhandene
Monate fehlen. Spätere Diagramme dürfen über fehlende Kalendermonate keine
durchgehende Linie zeichnen.

Ein mehrjähriger Export verlangt eine explizite Auswahl eines einzigen Jahres
oder einzelner Monate eines Jahres. `common_year_periods(result, year,
comparison_year)` liefert zwei getrennte, auf gemeinsame Monate beschränkte
Periodenlisten für spätere Vergleiche. Noch kein Vergleichsdiagramm.

## Prüfung

Quellprüfung erneut ausführen, ROT blockiert. GELB bleibt sichtbar.
Stations-/Monatswerte werden gegen die unabhängig beim Import erfassten
Kontrollsummen abgeglichen. Gruppensummen, Kategorien und Positionen werden
monatsweise gegeneinander abgeglichen. Vor einer späteren Ausgabe muss
`validate_report(report)` erneut aufgerufen werden. Alle 56 M2-Tests plus
15 neue Tests sind lokal mit `python -m unittest discover -s tests -q`
ausführbar. Keine Originalexporte im Update.
