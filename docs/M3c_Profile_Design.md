# M3c – Berichtsprofile und DHZC-Vorlage

Stand: 07.12.2026 · Voraussetzung M3. Keine Änderungen am Import- oder Analytics-Kern.

## Bedienung

Zwei voneinander unabhängige Parameter für PDF und PowerPoint:

| Parameter | Optionen |
| --- | --- |
| `--profile` | `management`, `standard`, `detail` |
| `--design` | `neutral`, `dhzc` |

Ohne neue Parameter bleibt der bisherige vollständige Bericht im neutralen
Design erhalten. Beispiel für den kompakten Bericht im DHZC-Design:

```bash
.venv/bin/python -m controlling_analyzer "$DATEI" \
  --year 2025 --station W1i --station WD1i --station WD2i \
  --profile management --design dhzc \
  --pdf output/Managementbericht_DHZC.pdf \
  --pptx output/Managementbericht_DHZC.pptx
```

## Umfang

- Management: Gruppen- und Stationssummen, Gruppen-Monatstrend,
  Stationsvergleich im Monatsverlauf, Top 10 insgesamt, wesentliche
  Kostenarten und Top 5 je Station. Bei mehr als zehn Kostenarten:
  neun höchste Kategorien und exakt summierte verbleibende Kategorien.
- Standard: vollständige Gruppen- und Einzelstations-Ranglisten je
  Kostenart inklusive Gruppen-Top-5-Monatsverläufen. Keine einzelnen
  Top-10-Positionsverlaufsdiagramme pro Station.
- Detail: gesamter bisheriger Umfang einschließlich der einzelnen
  Top-10-Positionsverläufe. Bei allen Profilen Qualitätsbefunde am Ende.

Seitenzahl ist dynamisch (Stationen, Kostenarten, Bezeichnungslängen,
Qualitätsbefunde). Lange Balkenbeschriftungen werden bis zu zwei Zeilen
umgebrochen. Bei noch längeren Bezeichnungen bleiben Ergänzungsseiten
erhalten. Gruppierte Linienverläufe nutzen die Rangfolge des zuvor gezeigten
Balkendiagramms, ohne eine zweite Liste der Bezeichnungen zu erzeugen.

## Design

`neutral`: bisherigen 16:9-Aufbau erhalten.

`dhzc`: verwendet die bereitgestellte PPTX-Vorlage mit den nativen Layouts
`Titelfolie_Motiv3` und `Textfolie 1-spaltig`. Titelfolie und Master bleiben
erhalten; leere Beispiel-Inhaltsfolie wird durch Berichtsfolien ersetzt.
Native Charts, Texte und eingebettete Excel-Daten bleiben editierbar.
PDF: statische, aus der Vorlage abgeleitete Hintergründe, separat erzeugte
Texte und Diagramme; keine weitere Office- oder LibreOffice-Installation
auf dem Nutzer-Mac erforderlich. PDF verwendet eingebettete Standardschrift
und kann daher typografisch leicht von PowerPoint (Calibri) abweichen.

Assets: `controlling_analyzer/assets/dhzc/` (Originalvorlage und daraus
abgeleitete leere Hintergrundbilder). Vor öffentlicher Distribution der
Anwendung oder Weitergabe der Markenassets institutionelle Freigabe prüfen.
Die spätere GUI soll Berichtsprofil und Design getrennt auswählbar machen.

## Tests

M3c erweitert die Tests um Berichtsprofile und Übereinstimmung der
Summen, korrekte Zusammenfassung übriger Kostenarten, Masterlayouts,
native Diagrammdaten und PDF-/PPTX-Seitenzahlen. Synthetische Beispielberichte
wurden für beide Ausgabeformate visuell geprüft. Keine echten Controlling-Daten
im Update. Für Git muss die mitgelieferte Vorlagen-PPTX wegen der allgemeinen
`.gitignore`-Regel für PPTX-Dateien bei Bedarf explizit hinzugefügt werden.
