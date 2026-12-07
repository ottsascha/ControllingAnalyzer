# M4a – Controlling Analyzer Desktop

## Installation auf dem vorhandenen Mac-Projekt

Das Update enthält ausschließlich neue Dateien. Im Projektordner entpacken; der
M3-Stand und die privaten Daten bleiben unverändert.

```bash
cd ~/Developer/ControllingAnalyzer
.venv/bin/python -m pip install PySide6-Essentials
.venv/bin/python -m pytest -q
.venv/bin/python -m controlling_analyzer.gui
```

Die bisherige CLI funktioniert weiterhin. Das Fenster ist eine erste native Qt-
Oberfläche; die eigenständig startbare macOS-App folgt nach der lokalen Abnahme.

## Bedienung

1. CSV oder XLSX auswählen (oder hineinziehen). Bei Monatsüberschriften ohne
   Jahresangabe wird das Importjahr erfragt, bei mehreren Datentabellen das Blatt.
2. Qualitätsampel und Importbefunde prüfen. ROT blockiert, GELB warnt.
3. Original-Kostenstellen und nur tatsächlich exportierte Monate ankreuzen.
   Die Auswahlknöpfe stehen oberhalb der Stationsliste; die Monate sind als
   kompaktes Raster sichtbar. Bei kleinen Fenstern ist die Konfiguration scrollbar.
   Mehrjährige Quellen benötigen explizit ein Berichtsjahr.
   Die optionale DHZC-Auswahl nutzt exakte Aliase; bei fehlender oder
   mehrdeutiger Zuordnung bleibt die Auswahl unverändert.
4. Profil (Management/Standard/Detail), Design und Formate wählen.
5. Ausgabeordner und Basisnamen ohne Endung angeben und klicken.
   Erfolgreiche Dateien lassen sich direkt öffnen.

Die Anwendung arbeitet lokal. Sie ändert keine Eingabedateien, überschreibt
keine vorhandenen Berichte und erstellt beide Formate unabhängig voneinander.
Import und Export laufen in einem Hintergrundthread; der Berichtskern prüft
die konkrete Auswahl beim Export erneut. Die Ampel zeigt die Qualität des
gesamten Importes. Es gibt keine automatische Zuordnung wiederholter Monats-
spalten ohne eindeutiges Jahr; diese Sonderfälle erfordern weiterhin eine
explizite Spaltenzuordnung über die CLI.

## Abnahme auf echtem Export

- Stationsliste und Zeitraum mit Originaldatei vergleichen.
- W1i/WD1i/WD2i auswählen, Management + DHZC + PDF/PPTX, neuer Dateiname.
- Summen mit dem bereits geprüften M3-Bericht abgleichen.
- Wiederholungsversuch mit unverändertem Dateinamen muss blockieren.
- Detailprofil erst mit separatem Dateinamen testen; Export kann dauern.

Keine echten Exporte oder Ergebnisberichte in Git aufnehmen.
