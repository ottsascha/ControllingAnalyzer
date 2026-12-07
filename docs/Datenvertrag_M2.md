# Datenvertrag M2 – Version 0.4

Stand: 07.12.2026. CSV- und XLSX-Import, noch keine Freigabe für produktive Berichte.

## Beobachteter Referenzexport

UTF-8 (BOM optional), Semikolon, Kopfzeile 1. Pflichtfelder: Kostenstelle,
Kostenart, CO-Belegzeilentext. Ergänzungsfelder: Kostenart_1, Kostenart_2,
CO-Belegnummer. Die Bedeutung der Hierarchieebenen ist noch nicht endgültig
bestätigt. Derzeitiger Export: Jan bis Okt, 82.773 Datenzeilen, 80.215
nichtleere Monatsbeträge, 2.558 Zeilen ohne Beträge.

Der CSV-Import wurde lokal am Referenzexport Jan–Okt 2025 geprüft:
alle 60 Kostenstelle-Monat-Summen und die Gesamtsumme sind identisch.
Der untersuchte XLSX-Export enthält Jan–Nov, 82.773 nichtleere Datenzeilen
mit je einem Betrag. Metadaten sind teilweise numerische Ganzzahlen;
alle Beträge sind numerische Excel-Zellen ohne Bruchteile eines Cents.
Ein weiteres Tabellenblatt enthält keine erkannte Controlling-Kopfzeile.
Der XLSX-Import Jan–Nov 2025 wurde lokal abgeglichen: alle 66
Kostenstelle-Monat-Summen und die Gesamtsumme stimmen exakt überein.

## XLSX-Adapter

Nur lesender Zugriff über openpyxl. Eindeutige Kopfzeile in den ersten
50 Zeilen eines Arbeitsblatts wird anhand der Pflichtspalten gesucht.
Mehrere Kandidaten erfordern eine explizite Blattzuordnung; weitere
Arbeitsblätter werden nicht importiert und als Hinweis gezählt.
Numerische Beträge werden ohne Rundung in den gemeinsamen Geldparser
überführt. Numerische Kennungen müssen ganzzahlig und innerhalb
der verlässlichen Excel-Kennungslänge (bis zu 15 Dezimalstellen) liegen;
sie werden als unformatierte Zeichenketten gespeichert. Textkennungen
behalten führende Nullen. Monatsüberschriften können auch echte
Excel-Datumszellen mit dem ersten Tag eines Monats sein.
Formeln, Excel-Fehler, unbekannte Zelltypen, Daten außerhalb der
Kopfzeile und nicht auf Cent genau darstellbare Beträge werden abgewiesen.
CSV und XLSX verwenden dieselbe tabellarische Validierung.

## Interne Darstellung

Jeder befüllte Monatswert wird zu einer Buchung mit Herkunftsdatensatznummer,
Kostenstelle, sämtlichen verfügbaren Kostenarten, Originalbelegtext,
Materialnummer (Zeichenkette, führende Nullen bleiben erhalten), Beschreibung,
Belegnummer, Jahr, Monat und ganzzahligen Eurocent. Negative Werte bleiben
unverändert; Leerwerte in vorhandenen Monaten sind keine Buchung. Explizite
Nullwerte bleiben als Buchung erhalten. Nicht exportierte Monate erscheinen
nicht in der Periodenliste.

Materialnummer als Gruppierungsschlüssel; mehrere Bezeichnungen möglich.
Alle erfassten Bezeichnungen bleiben in den Buchungen. Ohne Nummer: Schlüssel
aus Kostenart und getrimmtem Text. Das ist eine Kosten-, keine
Verbrauchsmengen- oder Arzneimitteläquivalenzanalyse. Die Stabilität der
Nummern über mehrere Jahre ist noch zu prüfen.

## Zeiträume

Beliebige erkannte deutsche Monatsnamen/-abkürzungen und Reihenfolgen;
vierstellige Jahresangaben vor oder nach Monat, z.B. Jan 2026, 2026-Jan,
01.2026, 2026-01. Ohne Jahr ist ein explizites Berichtsjahr nötig.
Mehrdeutige wiederholte Monate benötigen eine Spalten-Jahreszuordnung
(1-basierte Spaltennummer). Doppelte Perioden sind ein Fehler. Die
Mehrjahresformate sind bisher synthetisch getestet, nicht am Quellsystem.

## Validierung

Kritisch: fehlende Pflichtspalten/Pflichtwerte, ungültige Zeilenbreite,
fehlende oder doppelte Periodenzuordnung, unbekannte Spalten, ungültige
Beträge, nicht auf Cent genau darstellbare Beträge, erkannte Summenzeilen.
Unbekannte Strukturen werden nicht still interpretiert. Deutsche
Dezimaltrennung, optionale Tausenderpunkte; keine automatische Rundung.
Hinweise: negative Beträge, fehlende Materialnummer, mehrere Bezeichnungen,
identische wiederholte Zeilen (bleiben erhalten), mehrere Monatswerte pro
Zeile, vollständig leere Zeilen. Beträge und Artikelbezeichnungen werden
im CLI-Test nicht gezeigt. Die Datei wird nur lesend geöffnet.

## Strukturierter Qualitätsbericht (Ampel)

Die zentrale Funktion `quality.inspect_file()` lädt CSV oder XLSX und
liefert ein ImportAssessment mit ImportResult (oder None bei Importfehler)
und QualityReport. Einzelne Befunde besitzen stabilen Code, Severity,
verständlich formulierte Meldung, optionale Anzahl und lokale Details.
Der Status ist unabhängig von UI und PDF. Der CLI-Prozess liefert bei ROT
Exit-Code 2; ein künftiger Bericht muss vor Ausgabe
`assessment.quality.require_valid()` aufrufen.

| Status | Bedeutung | Beispiele |
|---|---|---|
| ROT | Bericht gesperrt | Strukturfehler, fehlende ausgewählte Station, fehlender explizit erforderlicher Monat, inkonsistente interne Kontrollen |
| GELB | Bericht möglich mit Warnhinweisen | Identische Zeilen, wiederholte Buchungsschlüssel, unbekannte konfigurationsabhängige Kostenart, Monatslücke, unterschiedliche Jahresabdeckung, Station ohne Buchungen |
| GRÜN | Keine Fehler oder Warnungen | Normale Gutschriften, Materialvarianten, optionale Metadaten oder leere Monatswerte bleiben informative Befunde |

Der Importer erfasst unabhängige interne Kontrollgrößen vor Erstellung
der Booking-Objekte: Zahl der Betragsfelder, Summen je Station und Periode
sowie vorhandene Quell-Kostenstellen und Kostenarten. Die Qualitätsprüfung
gleicht diese mit dem Buchungsmodell ab. Die Prüfung deckt interne
Inkonsistenzen auf, ersetzt aber keinen unabhängigen externen
Abgleich mit dem tatsächlichen Quellsystem.

Ausgewählte Kostenstellen müssen in der Quelldatei enthalten sein.
Eine vorhandene Station mit ausschließlich leeren Betragsfeldern gilt
nicht als fehlend; sie erzeugt eine Warnung. Vorhandene Monate ohne
Buchung sind keine fehlenden Monate. Explizit erwartete Monate können
vorgegeben werden, ansonsten wird kein vollständiges Kalenderjahr
vorausgesetzt. Unbekannte Kategorien werden nur relativ zu einer
explizit angegebenen Liste bewertet. Wiederholte Buchungsschlüssel werden
nicht entfernt und können legitime Mehrfachbuchungen darstellen.

## Auswahl der Kostenstellen

Alle in der Quelle erkannten Kostenstellen stehen über
`ImportResult.source_cost_centers` zur Verfügung. Beim Import wird
keine Station herausgefiltert oder umbenannt. Die spätere Oberfläche
zeigt nach dem Laden eine dynamische Mehrfachauswahlliste (Checkboxen)
mit den Originalbezeichnungen, optional „Alle auswählen“ und „Auswahl
aufheben“. Das optionale DHZC-Standardprofil wählt W1i, WD1i und WD2i;
es darf die frei verfügbare Auswahl nicht einschränken.

Die Konfiguration in `station_selection.py` ordnet die sechs
bestätigten DHZC-Kürzel ihren exakten Quellbezeichnungen zu.
Weitere Kostenstellen funktionieren weiterhin unmittelbar unter ihren
Originalnamen; alternative Einrichtungen können eigene Aliase verwenden.
Es gibt keine unscharfe oder Substring-Zuordnung. Bei mehrdeutigem
Kürzel oder fehlender gewählter Station wird der Bericht gesperrt.
Die aufgelösten Originalnamen sind für die Auswertung über
`QualityReport.resolved_cost_centers` verfügbar. Für die spätere
direkte Checkbox-Auswahl die Originalnamen mit
`station_aliases={}` an `assess_quality()` übergeben, ohne erneuten
Import. Keine Auswahl darf keinen Bericht auslösen; explizit leere
Liste führt daher zu ROT. None bedeutet die vollständige Quellauswahl.

## Offene Prüfungen vor Berichtsfreigabe

- Externe Abgleiche für CSV und XLSX erfolgt (siehe oben).
- Originalexport mit Vorjahr prüfen.
- Summenzeilen/-spalten anhand realer Exportvarianten zuverlässig erkennen
  und ggf. separate Summenabgleiche implementieren. Momentan werden bekannte
  Summenmarker bzw. unbekannte Zusatzspalten sicherheitshalber abgewiesen.
- Pflicht-/Optionalfelder, Kostenartenhierarchie, erwartete Stationen,
  Kategorien und weitere Plausibilitätsregeln fachlich finalisieren.
- Keine Freigabe von PDF-Berichten vor abgeschlossener Validierung.

## Lokaler Test

Im Projektordner:

```bash
.venv/bin/python -m unittest discover -s tests -v
```

CLI-Aufruf: `python -m controlling_analyzer DATEI --year 2025` (CSV oder XLSX).
Bei Bedarf: `--column-year 7=2025` (Monatsspalte 7 wird 2025 zugeordnet).
Bei mehreren möglichen Tabellenblättern: `--sheet "Export"`.
Die Prüfung bestimmter Kostenstellen lässt sich mit `--station W1i
--station WD1i --station WD2i` aktivieren. Optional: `--expected-period
2025-01` (wiederholbar) und `--known-cost-type` (wiederholbar).
Mit `--exact-stations` wird die Kürzelkonfiguration deaktiviert.
CSV benötigt keine Drittbibliotheken; XLSX benötigt openpyxl.
