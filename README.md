# D.I.S Product Render Add-on

Blender-Erweiterung, die Marketing-Produktrenderings der D.I.S Germany GmbH automatisiert:
.STEP-Datei → Studio-Vorlage → automatische Rahmung und Materialien → Bilddateien mit verschiedenen (vorgegebenen) Hintergründen & Kamerawinkeln sowie festem Namensschema.

Stand: **v0.3** – Projekt anlegen (mit Produktkatalog), STEP-Import, Rahmung aller Kameras, Materialien mit Prüfliste, Kontaktabzug, Rendern aller Hintergründe im zweiten Blender, Stapel-Rendering, Bildformat 16:9/1:1, Sidecar pro Projekt (neue Revision übernimmt Drehung, Format, Materialwahl), Meldungen auf Deutsch, Schnittansichten (Halb-/Viertelschnitt pro Projekt), Transparent mit Bodenschatten, Turntables mit Vorschau, Fortsetzen und Stapel (Bildsequenz + zwei MP4s). Hintergründe und Entscheidungen: [docs/DESIGN.md](docs/DESIGN.md).

## Voraussetzungen
- Blender **5.2 LTS** (andere Versionen werden aktuell nicht unterstützt)
- Erweiterung **STEP Importer** (Clonephaze): Blender → Bearbeiten → Einstellungen → Erweiterungen → „STEP Importer“ suchen und installieren

## Installation (Entwicklung)
Zip bauen und in Blender per Drag & Drop oder „Von Datenträger installieren“ einspielen:

```
blender --factory-startup --command extension build --source-dir dis_render --output-dir dist
```

Danach erscheint im 3D-Viewport in der Seitenleiste (Taste N) der Reiter **D.I.S Render**.

## Tests
```
blender -b --factory-startup --python-exit-code 1 --python tests/run_tests.py
```
Tests mit lokalen Daten (Vorlage, STEP-Beispiele unter `D:\Marketing`) werden übersprungen, wenn die Dateien fehlen.

## Konfiguration
Firmenweite Werte: `dis_render/config/defaults.toml`. Rechnerspezifisches (z. B. Pfad zum Produktkatalog)
gehört in eine eigene `config.toml` (siehe `dis_render/core/config.py`), nicht in die Defaults.
