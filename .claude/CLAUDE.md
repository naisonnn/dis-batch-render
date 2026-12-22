# CLAUDE.md – DIS Render Tool

Blender-Add-on, das Marketing-Produktrenderings bei D.I.S Germany GmbH automatisiert:
STEP-Datei (SolidWorks) → Import in die Studio-Vorlage → automatische Rahmung → Materialzuordnung → 39 PNGs (8 Kameras × 5 Hintergründe, Draufsicht ohne Schatten) mit festem Namensschema.
Auftraggeber/Nutzer: Nathan Richter (Marketing). Muss auch für Kollegen **ohne Blender-Erfahrung** bedienbar sein.

**Ausführliche Begründungen, Messdaten und Analyse: `docs/DESIGN.md` – vor größeren Entscheidungen lesen.**

## Status (22.12.2026)
- Anforderungen geklärt, Vorlage und zwei Beispielprojekte analysiert, Regeln abgeleitet.
- Repo-Gerüst steht: Extension `dis_render/` (Manifest validiert, baut), `core/config.py`, `core/importer.py` (STEP-Import, getestet), Status-Panel, `defaults.toml`, `tests/` (389 Tests, Laufzeit ~4 min am Stück, ~1 min in sechs parallelen Blendern, dann je Blender ein eigener `TEMP`-Ordner – sonst sehen die Tests den Stapel des anderen – rendern winzige Bilder, starten einen zweiten Blender).
- Stand 04.12.2026: `core/pipeline.py` (`prepare_product`, `reframe`, `product_root`, `turn_product`); Panel mit „Neues Projekt …“ (Dialog, in Blender mit Oberfläche erprobt) und Dreh-Knöpfen. Importer setzt scharfe Kanten ab 30° (`importer.sharp_edge_angle`; sonst verbeulte Flächen, DESIGN §15). Nathans Blender lädt `dis_render` per Junction direkt aus dem Repo (`…\extensions\user_default\dis_render` → `D:\Marketing\dis-batch-render\dis_render`); nach Code-Änderungen Blender neu starten.
- Stand 27.11.2026: `core/placement.py` fertig (Normieren + Rahmung aller Kameras, geschlossene Formel, DESIGN §6); Kontaktabzug per `tools/contact_sheet.py` – Rahmung stimmt mit Nathans 922-/931-Renderings überein.
- `core/materials.py` fertig (Regeln aus `[[materials.rules]]`, `propose`/`apply`, identisch mit Prototyp).
- Materialbibliothek: Entscheidung **A** (Look 1:1). `tools/build_material_library.py` baut sie (388 KiB, keine Texturen, Render-Vergleich identisch); liegt in `dis_render/assets/DIS_Materialbibliothek.blend` (wird mit ausgeliefert); `materials.load_library` + `config.package_path` fertig (79 Tests grün).
- **Nachbelichtung** (ersetzt Nathans Photoshop-Schritt, DESIGN §10) → muss in den Render-Job:
  Grey +1,70 EV / Blue +1,65 EV als lineare Verstärkung auf das fertige Bild (gemessen, exakt), Bright 0;
  Lichter darüber **weich abrunden statt hart abschneiden** (`highlight_knee = 0,62`, wie Photoshop; sonst brennt z. B. die Oberseite in Front_Top aus; 04.12.2026);
  Transparent (bisher nach Augenmaß) **automatisch**: Blender-Belichtung vor AgX so, dass die mittlere Produkthelligkeit (sRGB) ≈ 0,54 erreicht (Nathan, 27.11.2026).
- STEP Importer untersucht → `docs/DESIGN.md` §15.
- Privates GitHub-Repo `origin` (naisonnn/dis-batch-render). **`main` ist geschützt – Änderungen nur per PR.** Gearbeitet wird auf **`dev`**.

## Zusammenarbeit (seit 20.11.2026)
- **Nathan schreibt den Code in `dis_render/` selbst.** Claude schlägt ihn Funktion für Funktion vor, erklärt (bpy ausführlich, Python-Grundlagen bekannt), Nathan tippt, Claude prüft und testet. Fehler als Korrekturvorschlag melden, Dateien in `dis_render/` nicht selbst bearbeiten.
- Claude darf: Code prüfen, Tests/Blender ausführen, Tests in `tests/` schreiben, Doku pflegen, Analyse-/Probeskripte in `tools/`.
- Commits und Pushes macht Nathan (Deny-Regeln in `.claude/settings.json`).

## Umgebung
- Windows-PC mit RTX (Cycles/OptiX). **Blender 5.2.3 LTS** (Python 3.13) – nur diese Version unterstützen.
- STEP Importer Extension (Clonephaze, nutzt Cascadio → glTF): https://extensions.blender.org/add-ons/step-importer/
- Daten (lokal): `D:\Marketing\`
  - Vorlage: `D:\Marketing\Vorlage Produktrendering\STUDIO_DIS.blend`
  - Kategorieordner z. B. `D:\Marketing\931_Faraday_Cups\`, darin Projektordner
  - Material-Presets (Quelle): `D:\Marketing\931_Faraday_Cups\931-S7-09-00026_B-01_FaradayCup_30mm\931-S7-09-00026_B-01-new.blend`
  - Testfälle: `931-S7-09-00026_B-01_FaradayCup_30mm` (klein, 28 Teile, echte Farben) und `D:\Marketing\922_Electrostatic_Deflectors\922-S7-09-00003_B-01_Deflector_ISO-F100` (148 Teile, alle Teile gleiche SolidWorks-Standardfarbe)
- Produktkatalog-Excel (DESIGN §9): Original `Y:\Projects\Default\S7 POC\20-Update Product Catalog for website\Project Management\Checklist Product Catalog.xlsx` (Leserecht beantragt, 11.12.2026), Fallback-Kopie `D:\Marketing\Checklist Product Catalog Copy.xlsx`. Pfade nur in die Nutzer-Konfig, Excel nicht ins Repo.
- Blender 5.2.3 (portabel): `D:\blender-5.2.3-windows-x64\blender-5.2.3-windows-x64\blender.exe` (unter `C:\Program Files` liegt nur 4.5!). Kein separates Python installiert → alles mit Blenders Python.

## Kommandos
```bash
# Datei headless inspizieren
blender -b "D:/Marketing/Vorlage Produktrendering/STUDIO_DIS.blend" --python tools/inspect_blend.py
# Skript gegen Datei mit Exit-Code für Tests
blender -b <datei.blend> --python-exit-code 1 --python <skript.py> -- <args>
# Ränder in transparenten Renderings messen (normales Python mit Pillow + numpy)
python tools/measure_margins.py "<Ordner>/Medien-Output"
# Alle Tests (unittest in Blender; Tests mit fehlenden lokalen Daten werden übersprungen)
blender -b --factory-startup --python-exit-code 1 --python tests/run_tests.py [-- -k <muster>]
# Extension prüfen / bauen (Zip nicht ins Repo)
blender --factory-startup --command extension validate dis_render
blender --factory-startup --command extension build --source-dir dis_render --output-dir <ordner>
# STEP-Import untersuchen / Import-Ausrichtung eines fertigen Projekts bestimmen
blender -b --factory-startup --python tools/probe_step_import.py -- "<datei.step>"
blender -b --factory-startup --python tools/detect_up_axis.py -- "<projekt.blend>"
# Praxistest: echte Pipeline über alle STEP-Dateien unter D:\Marketing (je ein Blender, vier gleichzeitig (`--jobs`), Ergebnisse nur im Ausgabeordner, ~3 min für 28); danach mit Blender die Übersichtsbilder
blender/5.2/python/bin/python.exe tools/field_test.py <ausgabeordner> [--only <text>]
blender -b --factory-startup --python tools/field_test.py -- <ausgabeordner>
# Kontaktabzug: importieren, normieren, rahmen, alle Kameras klein rendern, neben bestehende Renderings legen + Ränder messen (~20 s mit OptiX)
blender -b --factory-startup --python tools/contact_sheet.py -- "<datei.step>" <ausgabeordner> [--percent 10] [--background Transparent]
# Materialbibliothek bauen (Entscheidung A: Bildtexturen → Konstanten; Quelle = 931-...-new.blend)
blender -b --factory-startup --python tools/build_material_library.py -- "<quelle.blend>" "<bibliothek.blend>"
```
Schnelle Tests ohne GUI auch möglich mit `pip install bpy==5.2.3` in einem Python-3.13-venv (nur CPU).
`--factory-startup` lädt keine Extensions → `core.importer.ensure_enabled()` aktiviert den STEP Importer (`default_set=True` nötig).

## Harte Fakten zur Vorlage (nicht vergessen!)
- **Light Linking:** Objektlichter beleuchten nur die Collection **`OBJEKT`** → importierte Teile MÜSSEN dort landen. Platzhalter `Test Monkey` im neuen Projekt **löschen** (Objekt + Mesh + Material, nicht nur ausblenden); in der Vorlage bleibt er (Nathan, 27.11.2026). Neue Projektdatei zuerst unter ihrem Namen speichern, dann ändern – die Vorlage nie überschreiben.
- Cyclorama-Objekt heißt **`Cylorama`** (sic). Boden bei Z = −0,3125 (dynamisch aus Mesh lesen).
- Hintergrund: Geometry-Nodes-Modifier `GeometryNodes`, Eingang `Socket_2`. **Blender 5.2: `mod.properties.inputs.Socket_2.value`** (nicht `mod["Socket_2"]`).
  Index → Name: **0 Grey · 2 Bright · 3 Blue · 4 Transparent** (1 ungenutzt). `Transparent_Shadow` (22.12.2026, DESIGN §10): Index 0 mit Cyclorama als Shadow Catcher, nur für die Kamera sichtbar. Film Transparent ist immer an.
- Hintergrund-Spot zielt per Track-To auf das Empty **`Target Background Spot`** (0; 4,75; 0). Für Frontansicht links/rechts (`spot_follows`) X = **±2,2531** (Sichtlinie Kamera → `Target Cameras` bis y = 4,75), sonst Wert aus der Datei; `render_all` setzt ihn pro Bild und stellt ihn zurück (Nathan, 04.12.2026).
- Kameras (außer Draufsicht) zielen per Track-To auf `Target Cameras`. Rahmung **nur über Zoom (lens/ortho_scale) und shift_x/shift_y** – Positionen, Constraints, Zielpunkt nicht ändern.
- Compositor über `scene.compositing_node_group`; `use_nodes` ist deprecated.
- **Persistent Data sieht kein Umschalten von Modifiern:** `show_render` an einem vorhandenen Modifier ändert das Bild nicht – Modifier hinzufügen/entfernen schon. Deshalb existiert der Schnitt (`core/cut.py`) nur während Anzeige/Rendern; gespeichert wird nur die Einstellung (DESIGN §11, §16).

## Harte Fakten zum STEP Importer 1.2.1 (Details: DESIGN §15)
- Modul `bl_ext.blender_org.step_importer`, Operator `bpy.ops.import_scene.step("EXEC_DEFAULT", filepath=…, up_axis="Z", …)`; läuft headless.
- **Tesselierung, Materialimport, Smooth Shading sind Add-on-Einstellungen**, keine Operator-Optionen → nur temporär setzen und zurücksetzen (macht `core/importer.py`).
- **`up_axis = "Z"` + `rotation_deg = "90"`**, nicht die Importer-Defaults `Y` / `"0"` (reproduziert Nathans 931-Projekt exakt; beim 922 zeigt so die breite Seite zur Frontkamera).
- Objekte landen in der aktiven Collection → `OBJEKT` aktiv setzen. Ein Root-Empty, Teile flach darunter. `skip_*`-Namensfilter alle aus.
- Pro Mesh `step_node_path` (Name ohne `.001`) als stabiler Teile-Schlüssel. Materialien `mat_N`, keine UVs, kein `.gltf` mehr im Projektordner.

## Konventionen
- Kamera → Suffix: Frontansicht `Front` · Frontansicht links `Front_Left` · Frontansicht rechts `Front_Right` · Hauptkamera `Front_Top` · ISO-Ansicht links `ISO_Left` · ISO-Ansicht rechts `ISO_Right` · Orthografische Draufsicht `Top` · Seitenkamera `Side` · Rückkamera `Back` (**standardmäßig aus**).
- Renderdatei: `<Artikelnummer>_<Revision>_<Farbe>_<Kamera>.png`, z. B. `922-S7-09-00003_B-01_Blue_Front.png` (**ohne** Kurzname). Bildformat 1:1 → Zusatz `_1x1` am Ende, 16:9 ohne (`{format}` in `naming.render_file`, DESIGN §5).
- Projektordner: `<Artikelnummer>_<Revision>_<Kurzname>`, z. B. `931-S7-09-00026_B-01_FaradayCup_30mm`; darin `<Artikelnummer>_<Revision>.blend`, `Medien-Output/`, `Objekt-Files/` (STEP, PDF), `Render/`.
- Artikelnummer `^\d{3}-S7-\d{2}-\d{5}$` (S7-09 und S7-10 kommen vor); Revision `^[A-Z]-\d{2}$`.
- Code, Bezeichner, Commits: Englisch. UI-Texte: Deutsch. Mit Nathan auf Deutsch kommunizieren.
- Alle firmenspezifischen Werte in `dis_render/config/defaults.toml` (via `tomllib`), nichts hart codieren.

## Architektur (beschlossen)
Blender-Extension `dis_render/` mit
- `core/` – reines bpy ohne UI: config, catalog (Excel lesen, openpyxl als Wheel), project (Ordner/Namen), importer (STEP Importer, austauschbar), placement, materials, render (GPU-Setup, Warteschlange), sidecar (JSON pro Produkt).
- `ui/` – Assistent im N-Panel: Projekt → Import → Materialien → Kontrolle (Kontaktabzug aller Kameras) → Rendern.
- Rendern im separaten `blender -b`-Prozess (Blender bleibt bedienbar); derselbe Weg für Stapel.
- **Neues Projekt aus jeder Blender-Datei** (auch „Neu“): Tool lädt die Vorlage selbst → sofort als Projektdatei speichern → dann ändern. Vorlage wird mit der Extension ausgeliefert (`dis_render/assets/STUDIO_DIS.blend`, `paths.template` relativ zum Add-on-Ordner; DESIGN D17, Nathan 27.11.2026).

## Kernregeln
**Rahmung:** Produkt auf größte Abmessung ≈ 0,4 m normieren, XY zentrieren, Unterkante auf den Boden. Pro Kamera (außer Draufsicht): tiefster Punkt bei **9 %** der Bildhöhe, Produkthöhe **50 %**, bei schmalen hohen Produkten bis **80 %** (Schlankheit Höhe/Breite der Frontansicht ≤ 1,5 → 50 %, ≥ 3,0 → 80 %, linear dazwischen), Breite ≤ 60 %, horizontal zentriert. Draufsicht zentriert. Schwellen kalibrierbar.
**Materialien** (pro Teil, erste passende Regel gewinnt):
1. Name `Cu|Copper|Kupfer|OFHC` → `Copper`
2. Farbe kupferrot → `Copper`; dunkles Kupfer → `Copper Dark`
3. Normteile/Zukaufteile (`ISO|DIN|EN <Nr>`, `M4x10`, KerbKonus, Screw, Washer, Name Plate, Feedthrough …; kurze Wörter Contact/Pin/Nut/SMA/SHV nur mit Buchstaben-Grenzen, sonst trifft „SMA“ auf „small“) → `Stainless Steel`
4. Eigene Teile `\d{3}-S7-\d{2}-\d{5}` oder Name enthält `Insulat|Isolat|Isolier` → `Stainless Steel.001` (**Isolatoren immer Stahl**, auch wenn cremefarben)
5. SolidWorks-Standard-Blaugrau (0,591/0,638/0,855) → `Stainless Steel.001`; Weiß/Creme (HSV V ≥ 0,9, S ≤ 0,3) → „unsicher“ markieren, Original behalten; Grau (S < 0,25) → `Stainless Steel.001`; andere Farben → Original behalten.
Referenzimplementierung + Validierung: `tools/rule_prototype.py` (122 von 128 ersetzten Slots wie Nathan).
**Materialbibliothek:** zentrale `.blend` mit Stainless Steel, Stainless Steel.001, Copper, Copper Dark; beim Append vorhandene Datenblöcke wiederverwenden. Importierte Teile haben **keine UVs** → Poliigon-Texturen wirken nur als Konstanten; **Entscheidung A**: Texturen durch genau diese Konstanten ersetzt (`docs/DESIGN.md` §8).

## Roadmap
- **v0.1** Bilder: Projekt anlegen, Katalog, Import, Rahmung, Materialien, Hintergrund- und Stapel-Rendering, Kontaktabzug. **v0.1.1** (21.12.2026): Bildformat 16:9/1:1, Sidecar, deutsche Meldungen.
- **v0.2** (22.12.2026) Schnittansichten („Cut“) – DESIGN §16, D18.
- **v0.3** (22.12.2026) Turntables (300 Bilder @ 60 fps, Sequenz → `Render/`, zwei MP4s → `Medien-Output/`) mit Vorschau, Fortsetzen und Stapel – DESIGN §17, D19; Transparent mit Bodenschatten – DESIGN §10.
- **v1.0** (in Arbeit) reif für Kollegen: Einrichtung im Panel, Rendering-Ordner pro PC, Onboarding in Blender, GitHub-Releases – DESIGN §2.

## Nächste Schritte
1. ~~Repo-Gerüst + Extension-Manifest + `defaults.toml` mit obigen Konventionen.~~ (20.11.2026)
2. ~~STEP Importer untersuchen: Operator-ID, Optionen, Hintergrundmodus, Modulname.~~ (20.11.2026, DESIGN §15)
3. ~~Prototyp Import + Rahmung, Kontaktabzug aller 8 Kameras, Vergleich mit Nathans Renderings.~~ (20.11.2026, `core/placement.py`, `tools/contact_sheet.py`) – Unterkante überall 9 %, auch Front_Top (Nathan); Draufsicht-Maßstab bei Bedarf über `top_view_scale` (DESIGN §6).
4. ~~Materialregeln implementieren und gegen beide Beispielprojekte testen.~~ (20.11.2026, `core/materials.py`, Regeln in `defaults.toml`)
5. ~~Materialbibliothek bauen (nach Nathans Entscheidung A/B).~~ (27.11.2026, Entscheidung A, `dis_render/assets/`)
6. Render-Job (DESIGN §10): `core/render.py` mit GPU-Setup, Hintergrund, Nachbelichtung (`post_expose`, `auto_exposure` einmal pro Produkt an der Frontansicht), `render_view`, `render_all` und `project.render_file_name` fertig (27.11.2026). Vorhandene Bilder werden **standardmäßig überschrieben** (Nathan, 27.11.2026). Hintergrundprozess `core/job.py` (`start` → zweiter `blender -b`, `main` → Log-Datei mit `[i/n]`-Zeilen) fertig (27.11.2026).
7. `project.py`: Projekt anlegen nach D17 (Vorlage laden → sofort als `<Artikelnummer>_<Revision>.blend` speichern → Platzhalter löschen, Import …), Ordner/Namen, Katalog. **Bestehende Projektdatei standardmäßig geschützt** (`FileExistsError`, ersetzen nur mit `overwrite=True`; Nathan, 27.11.2026) – anders als Renderings.
8. Assistent im N-Panel (Projekt → Import → Materialien → Kontaktabzug → Rendern mit Fortschritt aus der Log-Datei). Fertig: „Neues Projekt …“ (legt Artikelnummer/Revision/Kurzname als Szenen-Property `dis_render` ab, `project.store_info`), Dreh-Knöpfe, „Alle Bilder rendern“ (zweiter Blender, Timer liest `[i/n]` aus `render.log` im Projektordner, Fortschrittsbalken, Abbrechen, „Ordner öffnen“), „Kontaktabzug“ (04.12.2026: derselbe Job mit `contact_sheet`/`background`/Vorschau-Auflösung/-Samples/`persistent_data`; Grey, `<Artikelnummer>_<Revision>_Contact_Sheet.png` im Projektordner, geht nach dem Job von selbst im eigenen Blender-Fenster auf – `ui/image_window.py`, `screen.area_dupli` + Bildeditor, Fenster wird wiederverwendet; Fenster-Knopf zeigt den letzten Kontaktabzug erneut; 922 in 9,8 s statt 33 s), „Materialien“ (04.12.2026, DESIGN §7 „Prüfung von Hand“: Prüfliste der unsicheren Teile + angeklicktes Teil, Menü mit den Presets + „Originalfarbe“, Auge = Lokalansicht, zweiter Klick zurück zur Kamera; Zustand als Custom Properties `dis_render_check`/`dis_render_original` am Objekt; `ui/material_check.py`). „Stapel rendern …“ (11.12.2026, DESIGN §10: Dialog mit allen Projektdateien unter `rendering_root` inkl. alter, von Hand gebauter – Artikelnummer/Revision aus dem Dateinamen, `project.find_projects`; ein zweiter Blender öffnet sie nacheinander, `job.main` mit `projects`; Protokoll `batch.log` im Nutzerordner der Extension; beim Start wählbar „Nach dem Schließen von Blender weiterrendern“ – sonst beendet `atexit` den Stapel, mit Häkchen findet ein neu gestarteter Blender ihn über `pid` wieder; Kontaktabzug während des Stapels erlaubt, „Alle Bilder rendern“ nicht; `ui/batch.py`). „Neues Projekt …“ mit Produktkatalog (11.12.2026, DESIGN §9: Menü „Produkt“ aus der Excel, nur „relevant for Marketing/Sales“, füllt Artikelnummer/Revision/Kurzname, Felder bleiben frei; `paths.catalog` = Liste, Original vor Kopie; `core/catalog.py`, openpyxl als Wheel in `dis_render/wheels/`). „Bildformat“ (18.12.2026, DESIGN §10: 16:9/1:1 + lange Kante in Pixel, virtuelle Szenen-Properties auf der Render-Auflösung, Formatwechsel rahmt neu; `ui/output_format.py`). Meldungen aus `core` auf Deutsch (21.12.2026: Beispiele statt Regex aus `naming.*_example`; `job.error_text` – eigene Fehler ohne Python-Typ, unerwartete mit; „Neues Projekt …“ fängt jeden Fehler als Meldung ab; Log endet mit `error: <Text>`, Traceback davor).
- **Praxistest 11.12.2026** (`tools/field_test.py`, DESIGN §15): alle 28 STEP-Dateien laufen fehlerfrei durch, Rahmung überall im Soll; mit v0.1.1 und v0.2 (21.12.2026, dazu ein Halbschnitt pro Produkt) und v0.3 (22.12.2026, dazu Schatten und vier Turntable-Winkel) wiederholt, Ergebnis identisch. **Ausrichtung ist produktabhängig** (u. a. 922-00004, 933-00016, 931-00020, 932 anders als Z + 90°) → Dreh-Knöpfe; Drehung pro Projekt im Sidecar (seit 21.12.2026). **Persistent Data ignoriert den Hintergrundwechsel** – nur mit `cyclorama.update_tag()` nach `set_background` (DESIGN §10); seit v0.1 macht `set_background` das, und `render.persistent_data = true` gilt für alle Jobs (Nathan, 11.12.2026; Vorschau ≈ doppelt, finale Qualität ≈ 20–30 % schneller, Bilder gleich).
- **Sidecar fertig** (21.12.2026, D13, DESIGN §10 „Sidecar“, `core/sidecar.py`): `<Artikelnummer>_<Revision>.json` neben der Projektdatei, geschrieben bei jedem Speichern (`save_post`, nur Projekte des Tools) mit Auflösung, absoluter Drehung des Wurzel-Empties und **nur der Materialwahl von Hand** (`dis_render_choice`, "" = Originalfarbe). „Neues Projekt …“ übernimmt **automatisch** von der neuesten Revision mit Sidecar (vor `create_project` gelesen); Stapel-Dialog zählt Bilder mit dem Format aus dem Sidecar. Von Hand gebaute Projekte: kein Sidecar.
- **Schnittansichten fertig** (21.12.2026, D18, DESIGN §16, `core/cut.py`, `ui/cut_box.py`): Kasten „Schnitt“ (Kein/Halb/Viertel, Seite links/rechts/vorn, Kamera; „Schnitt zeigen“ im Viewport), ein Würfel „DIS Cut“ außerhalb von `OBJEKT` + Boolean `DIFFERENCE` (`material_mode="INDEX"`) auf jedem Teil, **Solver-Kette pro Teil** EXACT → EXACT hole tolerant → MANIFOLD → FLOAT bis sauber (offene Zukaufteile ließen sonst den Kasten stehen, Praxistest 21.12.2026: 7 von 28), Ebene 0,1 mm neben der Mitte. 4 Bilder (eine Kamera × Hintergründe) in `Medien-Output/Cut/` als `…_<Kamera>_Cut{format}.png`, am Ende von „Alle Bilder rendern“ und Stapel, Knopf „Schnitt rendern“ (`cut_only`), Kachel „<Kamera> Cut“ im Kontaktabzug, Einstellung im Sidecar. Rahmung misst immer ohne Schnitt (`cut.suspended` in `pipeline.reframe`).
- **Turntables umgesetzt** (22.12.2026, D19, DESIGN §17, `core/turntable.py`, `ui/turntable_box.py`): Kasten „Turntable“ (Kamera, Hintergrund, Format; voreingestellt Hauptkamera, Bright, **16:9**, unabhängig vom Bildformat), Knopf „Turntable rendern“ – nicht Teil von „Alle Bilder rendern“; im Stapel per Häkchen „Turntables rendern“. „Vorschau“ rendert 8 Winkel klein als ein Bild (≈ 15 s). Ein abgebrochener Turntable geht weiter, solange sich nichts geändert hat (`unfinished.txt` mit Fingerabdruck im Sequenzordner). Eine weiche Umdrehung ohne Keyframes, 300 PNGs in `Render/<Hintergrund>_<Kamera>{format}/`, daraus `…_Rotation{format}.mp4` (60 fps) und `…_compressed.mp4` (30 fps), vorwärts + rückwärts = 10 s. Mittige Rahmung über die ganze Umdrehung. Der Hintergrund-Spot steht **im Produkt** → beim Turntable und bei `Transparent_Shadow` blockt das Produkt ihn nicht (Light Linking, regelt `render.set_background`), sonst flackert der Hintergrund. Kompletter Turntable 922-00003 in 16:9 geprüft (22.12.2026): kein Flackern, 92 min (nebenher liefen Tests; ungestört eher 70–80).
- **STEP-Dateien ohne Farben** (931-00009, 933-00016): Teile ohne Material-Slot → Namensregeln, sonst `materials.fallback` = Stainless Steel.001 + Prüfliste (Nathan, 04.12.2026).

## Nicht ins Repo
STEP/PDF/glTF, Renderings, Bildsequenzen, Poliigon-Texturen, `.blend1`, Katalog-Excel (siehe `.gitignore`).
