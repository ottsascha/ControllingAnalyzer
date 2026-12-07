# Datenvertrag M2 – Version 0.1

Stand: 07.12.2026. CSV-Import, noch keine Freigabe für produktive Berichte.

## Beobachteter Referenzexport

UTF-8 (BOM optional), Semikolon, Kopfzeile 1. Pflichtfelder: Kostenstelle,
Kostenart, CO-Belegzeilentext. Ergänzungsfelder: Kostenart_1, Kostenart_2,
CO-Belegnummer. Die Bedeutung der Hierarchieebenen ist noch nicht endgültig
bestätigt. Derzeitiger Export: Jan bis Okt, 82.773 Datenzeilen, 80.215
nichtleere Monatsbeträge, 2.558 Zeilen ohne Beträge.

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

## Offene Prüfungen vor Berichtsfreigabe

- Original-CSV lokal mit den bekannten Anzahlen und unabhängigen Summen
  abgleichen.
- Originalexport mit Vorjahr sowie XLSX prüfen und Adapter ergänzen.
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

CLI-Aufruf: `python -m controlling_analyzer DATEI --year 2026`.
Bei Bedarf: `--column-year 7=2025` (Monatsspalte 7 wird 2025 zugeordnet).
Dieses Paket benötigt keine zusätzlichen Abhängigkeiten für CSV.
