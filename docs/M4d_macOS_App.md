# M4d – Eigenständige macOS-App

## Einmaliger Build auf dem Mac

Die App muss auf dem Zielbetriebssystem gebaut werden. Die Apple-Silicon-
Version entsteht auf dem M3-Mac mit dem vorhandenen Python 3.12.

```bash
cd ~/Developer/ControllingAnalyzer
.venv/bin/python -m pip install "pyinstaller==6.22.3"
.venv/bin/python -m pytest -q
.venv/bin/python desktop_build/build_desktop.py
```

Der Build enthält Python, Qt, den Import-/Analyse-/Report-Kern, die
Berichtsabhängigkeiten und die optionalen DHZC-Designassets. Er enthält keine
Originalexporte oder erzeugten Berichte. Das App-Icon wird reproduzierbar
generiert. Der anschließende Selbsttest im fertigen Paket öffnet die GUI
und testet mit rein synthetischen Daten beide Formate in beiden Designs.

Bei Erfolg liegt das App-Bundle unter:

```
dist/macos-arm64/Controlling Analyzer.app
```

Es kann mit dem Finder geöffnet und in „Programme“ gezogen werden.
Die Originaldateien bleiben unverändert. Kein Terminal und kein separates
Python sind zur täglichen Nutzung erforderlich.

Der Build erfolgt lokal mit der vorhandenen Python-Architektur. Ein späterer
Build für Intel-Macs oder Windows benötigt einen separaten Zielbuild.
Das lokale Mac-App-Bundle ist noch nicht mit einem Apple Developer-ID-
Zertifikat signiert/notarisiert. Eine extern weitergegebene App kann daher
von Gatekeeper blockiert werden; externe Distribution und Markenfreigabe
sind eigenständige spätere Aufgaben. Keine Umgehung von Gatekeeper nötig
für die geplante lokale Abnahme.

## Wiederholung

Bei einem erneuten Build einen neuen Zusatz wählen, damit der vorige
Build nicht überschrieben wird:

```bash
.venv/bin/python desktop_build/build_desktop.py --tag v2
```

Ausgabeordner: `dist/macos-arm64-v2/`.

## Abnahme auf dem Mac

1. Erfolgreichen Paket-Selbsttest abwarten.
2. App aus dem Finder öffnen.
3. Echten Export einlesen und WDINTO/Management/DHZC auswählen.
4. PDF und PPTX in einen neuen Zielordner bzw. unter neuem Namen exportieren.
5. Summen mit dem bereits geprüften Bericht vergleichen.

Nur Quellcode, Tests und Dokumentation versionieren. `build/` und `dist/`
bleiben Git-ignoriert.
