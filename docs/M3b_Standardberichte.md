# M3b – Standardberichte als PDF und PowerPoint

Stand: 07.12.2026. Erweiterung des M2-Importkerns und M3a-Analytics.

## Installation

Das M3-Update ist kumulativ gegenüber M2; es enthält auch M3a. Im lokalen
Projektordner installieren, nachdem der vorherige Git-Stand gesichert wurde.
Neue Abhängigkeit: `python-pptx` (getestet: 1.0.2); Matplotlib, ReportLab und
openpyxl sind bereits Bestandteil der Entwicklungsumgebung.

```bash
cd ~/Developer/ControllingAnalyzer
.venv/bin/python -m pip install python-pptx==1.0.2
.venv/bin/python -m pytest -q
```

## Berichte erzeugen

```bash
.venv/bin/python -m controlling_analyzer "PFAD/ZUM/EXPORT.xlsx" \
  --year 2025 --station W1i --station WD1i --station WD2i \
  --pdf output/Standardbericht.pdf --pptx output/Standardbericht.pptx
```

Der Zielordner muss bereits existieren. Bestehende Ausgabedateien werden
nicht überschrieben. Beide Parameter sind unabhängig und optional. Ohne
Stationen werden alle vorhandenen Kostenstellen ausgewertet. Für mehrjährige
Exporte `--report-year 2025`; `--year` ist nur die Zuordnung für Monatsspalten
ohne Jahr. `--report-period JJJJ-MM` wählt einzelne verfügbare Monate.
Alle Daten werden lokal verarbeitet. Kein LLM, keine Internetverbindung.

## Aufbau

- Deckblatt mit ausgewählten Stationen, Gesamtkosten, Zeitraum und Ampel.
- Gruppenübersicht: Kosten je Station und Kostenart, Monatsverlauf der
  Gruppenkosten, Top 10 insgesamt, pro Kostenart Top 5 und deren Monatsverlauf.
- Einzelstation: Gesamtkosten, Monatsverlauf, Top 10 je Kostenart und je
  Top-10-Position ein separater Monatsverlauf.
- Vollständige Bezeichnungen auf Zusatzseiten, falls Diagrammlabels gekürzt
  sind; Datenqualität und Plausibilitätsbefunde am Ende.
- 16:9, ein Diagramm pro Seite/Folie; Nettokosten mit signierten Gutschriften.
- Bei nicht exportierten/nicht ausgewählten Monaten innerhalb der dargestellten
  Zeitachse bleiben Linien unterbrochen; echte Nullbuchungsmonate stehen auf 0.
- PPTX enthält native Balken-/Liniendiagramme mit eingebetteten Excel-Werten.
  Kein externer Link zur ursprünglichen Exportdatei. Werte bleiben editierbar.

## Architektur

`analytics.build_standard_report` liefert den unveränderlichen geprüften
Bericht. `report_plan.build_report_pages` erzeugt die gemeinsame Folge aus
Text- und Diagrammseiten mit Beträgen in Cent. `charts` rendert Matplotlib-
Grafiken, `reporting.export_pdf` nutzt ReportLab und `reporting.export_pptx`
native PowerPoint-Diagramme mittels python-pptx. Beide führen vor Ausgabe
die Analytics-Plausibilitätsprüfung erneut durch. In den Renderer-Daten
werden Cent ausschließlich zur Euro-Anzeige umgerechnet.

Die spätere GUI benötigt lediglich `export_pdf(report, path)` bzw.
`export_pptx(report, path)`. Der Aufbau ist unabhängig von GUI und KI.

## Validierung

Automatisierte Regressionstests prüfen Import, Aggregation, Berichtsumfang,
Seiten-/Folienanzahl, die editierbaren Chart-Arbeitsmappen inklusive aller
Werte und expliziter Lücken sowie das Sperren von fehlerhaften Berichten.
Synthetische PDF-/PPTX-Beispiele wurden gerendert und visuell geprüft
(PPTX mit LibreOffice); Abnahme in Microsoft PowerPoint auf dem Nutzer-Mac
und gegen den echten Referenzexport steht noch aus. Keine Originaldaten
im ZIP oder in der Versionsverwaltung.
