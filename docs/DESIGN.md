# DIS Render Tool – Design-Dokument

Stand: 20.11.2026 · Autor: Nathan Richter (Marketing, D.I.S Germany GmbH) mit Claude (Cowork)

Dieses Dokument hält **alle bisher getroffenen Entscheidungen, das „Warum“ dahinter, die verifizierten Fakten zur Studio-Vorlage und die Analyse-Ergebnisse** fest. Es ist die ausführliche Referenz zur kompakten `.claude/CLAUDE.md`.

---

## 0. Zweck

Ein Werkzeug, das Nathans manuellen Blender-Workflow für Marketing-Produktrenderings automatisiert:
STEP-Datei vom Konstrukteur rein → fertige, einheitlich gerahmte PNG-Renderings (8 Kameras × 4 Hintergründe) mit korrektem Dateinamen raus.
Das Tool soll **auch von Kollegen ohne Blender-Erfahrung** bedienbar sein.

## 1. Ist-Workflow (heute, manuell)

1. Konstrukteur liefert `.STEP` (SolidWorks), oft mit PDF (Spezifikation, Ansichten).
2. Import mit dem kostenlosen Add-on **STEP Importer** (extensions.blender.org/add-ons/step-importer) in eine Kopie von `STUDIO_DIS.blend`.
3. Produkt skalieren/positionieren: Unterkante auf den Cyclorama-Boden, genug „Fleisch“ ringsum für spätere Zuschnitte (PowerPoint, Social Media, Druck).
4. Kameras teilweise nachjustieren (Zoom/Shift der ISO-/Draufsicht-Kamera, Zielpunkt-Höhe).
5. Materialien ersetzen: Metall-Presets aus einem älteren Projekt appenden, Texturen neu verknüpfen.
6. Pro Kamera × Hintergrund mit F12 rendern und manuell benennen/speichern.

Hauptschmerzpunkte: Platzierung/Rahmung, Materialzuordnung (v. a. Stahl vs. Keramik), 32 manuelle Renders + Benennung.

## 2. Anforderungen

### v0.1 (Bilder – Priorität)
- Projekt anlegen (Ordnerstruktur, Kopie der Vorlage), Produktauswahl aus dem Produktkatalog (Excel).
- STEP-Import über den STEP Importer.
- Automatische Normierung + Rahmung pro Kamera (Regeln in §6).
- Materialvorschläge nach Regeln (§7), Korrektur per Liste/Dropdown, zentrale Materialbibliothek (§8).
- Rendering: 8 Kameras × 4 Hintergründe, Dateinamen automatisch (§5), im Hintergrund (Blender bleibt bedienbar) und als Stapel.
- Schnelle Vorschau (Kontaktabzug aller Kameras, niedrige Auflösung/Samples) vor dem finalen Render.
- Bedienbar für Laien: Schritt-für-Schritt-Assistent im N-Panel.
- Läuft auf Nathans PC und ggf. Kollegen-PCs (RTX, OptiX).

### v0.2
- **Schnittansichten** („Cut“; bisher manuell mit Boolean-„Cut Object“, Ausgabe z. B. in `Medien-Output/Cut_Top_Right/…_Cut.png`) → umgesetzt in v0.2, §16.

### v0.3
- **Turntables**: Vorlage hat bereits Frames 1–300 @ 60 fps (= 5 s). Bildsequenz nach `Render/`, MP4 nach `Medien-Output/` (bisherige Beispiele: `…-Rotation.mp4`) → umgesetzt in v0.3, §17.

### v1.0 – reif für Kollegen (Nathan, 22.12.2026; in Arbeit)
- **Einrichtung im Panel** (`core/setup.py`, `ui/setup_box.py`): eine Zeile, wenn alles bereit ist, sonst die Probleme mit Knopf zum Beheben – STEP Importer (fehlt / ausgeschaltet), Rendering-Ordner (vorhanden, beschreibbar), Grafikkarte, Produktkatalog. Geprüft wird erst, wenn das Panel zum ersten Mal sichtbar ist (nicht erreichbare Netzlaufwerke können Sekunden dauern).
- **Rendering-Ordner pro PC wählbar**, lokal oder Netzlaufwerk (heißt für Kollegen bewusst nicht „Marketing-Ordner“; Nathan, 22.12.2026). Ausgeliefert wird er leer, das Panel fragt beim ersten Start danach; `setup.require_folder` schickt „Neues Projekt …“ und „Stapel rendern …“ sonst zur Einrichtung: Dialog „Einrichtung …“ schreibt `config.toml` im Nutzerordner der Extension (`config.save_user_config`; übrige Werte bleiben, Kommentare nicht).
- **Fehlende Kategorieordner** legt „Neues Projekt …“ an, sonst ist ein leerer Rendering-Ordner eine Sackgasse. Namen aus der Tabelle `[categories]` in `defaults.toml`, nicht aus dem Katalog: Der nennt einzelne Klassen anders als die vorhandenen Ordner (951 „TOF-RGA“ ↔ `951_ARIS`, 911 „EBIS C“ ↔ `911_EBIS`), und nicht jeder Kollege hat Katalogzugriff. Ein vorhandener Ordner der Klasse gewinnt immer; unbekannte Klasse → Meldung. (in Arbeit)
- **Interaktives Onboarding in Blender** statt PDF: Das Panel zeigt nur den aktuellen Schritt mit kurzem Text und Knopf und erkennt am Projekt, wann er erledigt ist. (geplant)
- **Verteilung über GitHub-Releases.** Das Repo ist privat: Zum Herunterladen brauchen Kollegen ein GitHub-Konto mit Zugriff auf das Repo.

### Später / nice to have
- Stapelliste aus Katalogspalte „Rendering yes/no?“ (Projekt-Scope enthält „edit actual renderings from all products“).
- PDF-Textauswertung als Zusatzindiz für Materialien.
- Farbkonvention mit den Konstrukteuren (z. B. feste SolidWorks-Farbe für Keramik) – Nathan hält das für machbar, aber erst später.
- Vorlage/Bibliothek/Katalog auf Netzlaufwerk (aktuell alles lokal, für die Entwicklung irrelevant).

## 3. Architektur-Entscheidungen (mit Begründung)

| # | Entscheidung | Warum |
|---|---|---|
| D1 | **Blender-Add-on (Extension)** statt eigenständiger App | Blender ist ohnehin installiert; ein Assistent im Panel ist für Laien ausreichend; keine zweite Laufzeitumgebung. |
| D2 | **Drei Schichten:** `core` (reines bpy, ohne UI) · `ui` (Assistent im N-Panel) · Hintergrund-Rendering (separater `blender -b`-Prozess) | Kern testbar und headless/stapelfähig; UI bleibt beim Rendern bedienbar; derselbe Kern dient Panel, CLI und Stapel. |
| D3 | **Blender 5.2 LTS festschreiben** (Nathan nutzt 5.2.3 LTS) | API-Unterschiede zu 4.x (siehe §11), Dateiformat 5.x; alle Render-PCs brauchen dieselbe Version. |
| D4 | **Import über den STEP Importer**, Import-Schicht austauschbar (Fallback: Cascadio direkt) | Nathans bewährtes Werkzeug; liefert Teilenamen + verschachtelte Baugruppen-Collections. Add-on nutzt intern Cascadio (OpenCascade → glTF → Blender-glTF-Import). |
| D5 | **Produkt immer in Collection `OBJEKT`** einsortieren | Light Linking: Objektlichter beleuchten nur `OBJEKT` (§4). Sonst fehlt das Hauptlicht. |
| D6 | **Produktgröße normieren** (größte Abmessung ≈ 0,4 m, wie bisher 0,36–0,42 m) **+ Rahmung pro Kamera über Zoom und Lens Shift** | Licht/Reflexe der Studio-Vorlage sind auf diese Größe abgestimmt. Zoom (Brennweite/Ortho-Scale) und Shift sind reine Bildausschnitte – Perspektive und Licht ändern sich nicht. Nathan macht das heute schon manuell (ISO Ortho 1,7→1,3 + Shift −0,04; Draufsicht 1,5→1,2; Zielpunkt 0,05→0,015). |
| D7 | **Unterkante in allen Ansichten (außer Draufsicht) bei 9 % Bildhöhe** | Nathans Anforderung „perspektivübergreifend gleicher Abstand zur Unterkante“; gemessen in bisherigen Renderings ≈ 8,5–9 %. |
| D8 | **Produkthöhe ≈ 50 % der Bildhöhe, bei schmalen hohen Produkten bis ≈ 80 %** | Nathans Entscheidung; bisherige Renderings 45–55 %. Viel Rand für Zuschnitte; hohe Produkte (Faraday Cups) werden vom Marketing ohnehin hochkant eingebaut. |
| D9 | **Materialzuordnung pro Teil (nicht pro Farbe)**, regelbasiert, mit „unsicher“-Markierung und manueller Korrektur | Normteile haben oft dieselbe Farbe wie Gehäuseteile; manche STEPs haben für alle Teile dieselbe SolidWorks-Standardfarbe (§7). |
| D10 | **Isolatoren werden immer als Stahl gerendert** | Nathans Entscheidung (deckt sich mit beiden Beispielprojekten). |
| D11 | **Zentrale Materialbibliothek** (`.blend`) mit Stainless Steel, Stainless Steel.001, Copper, Copper Dark; beim Anhängen vorhandene Datenblöcke wiederverwenden | Heute: Texturpfade je Projekt unterschiedlich (3 Varianten, teils absolute `D:/`-Pfade), Node-Groups vermehren sich bei jedem Append (`.001`–`.003`). Nathan: zentrale Einbettung ist sinnvoll. |
| D12 | **Alle firmenspezifischen Einstellungen in Konfigurationsdatei** (TOML; `tomllib` ist in Blenders Python 3.13 enthalten) | Kameras, Hintergründe, Namensschema, Randwerte, Materialregeln änderbar ohne Code. |
| D13 | **Pro Produkt eine Sidecar-Datei** (JSON im Projektordner) mit Materialzuordnung, Drehung, Overrides | Neuer Stand/Revision mit einem Klick neu rendern; Korrekturen gehen nicht verloren. Umgesetzt 21.12.2026: Drehung, Bildformat, Materialwahl von Hand (§10 „Sidecar“). |
| D14 | **Orientierung**: Import-Ausrichtung übernehmen, Prüfung über Kontaktabzug aller Kameras, Dreh-Knöpfe (±90° um X/Y/Z) | Nathan entscheidet heute per PDF/Bauchgefühl – automatisch nicht zuverlässig lösbar. |
| D15 | **Privates Git-Repo (GitHub)**; CAD-Daten, Renderings und Texturen bleiben draußen | Versionierung/Verteilung; STEP/PDF/PNG vertraulich und groß; Poliigon-Lizenz + Größe. |
| D16 | Konventionen: Code, Bezeichner, Commits **Englisch**; UI-Texte **Deutsch**; Kommunikation mit Nathan Deutsch | Nutzer sind deutschsprachig; Code bleibt international lesbar. (Annahme – änderbar.) **Fehlermeldungen** (Nathan, 21.12.2026): Texte, die ein Nutzer auslösen kann, stehen deutsch direkt im `raise` in `core` – mit Beispiel statt Regex (`naming.article_example` usw., ein Test prüft, dass die Beispiele zu den Mustern passen), Namen in „…“, Listen per `", ".join`. Reine Entwicklerfehler (Vorlage/Code kaputt) bleiben englisch. `job.error_text`: `ValueError`/`OSError`/`RuntimeError` = eigene Meldung, wird so angezeigt; alles andere mit Typ („KeyError: 'revision'“). Deshalb fehlende Presets als `ValueError`, nicht `KeyError` (dessen `str()` setzt Hochkommas). „Neues Projekt …“ fängt jeden Fehler ab (Meldung + Traceback in der Systemkonsole), „Material wählen“ eine unvollständige Bibliothek. Render-Log: erst der Traceback, als letzte Zeile `error: <Text>` – das Panel zeigt nur den Text; Stapel: `project error: <Text>`. |
| D17 | **Projekt aus beliebiger Blender-Datei starten** (auch „Neu“); das Tool lädt die Studio-Vorlage selbst, speichert sie sofort als Projektdatei und arbeitet erst dann weiter. Vorlage wird **mit der Extension ausgeliefert** (`dis_render/assets/STUDIO_DIS.blend`, Konfig `paths.template` relativ zum Add-on-Ordner, per `config.toml` überschreibbar) (Nathan, 27.11.2026) | Unabhängig vom Pfad `D:MarketingVorlage Produktrendering`; Kollegen haben nach Installation alles. Studio (Lichter + Light Linking, Cylorama, Kameras, Compositor, Render-Einstellungen) nicht per Code nachbauen oder appenden (Szene-/Welt-/Compositor-Einstellungen lassen sich nicht sauber anhängen, Namenskonflikte). |
| D18 | **Schnittansicht als nicht-destruktiver Boolean auf jedem Teil**, ein gemeinsamer Schneidekasten; Halb- oder Viertelschnitt pro Projekt, eine Kamera × alle Hintergründe, Ausgabe `Medien-Output/Cut/` (Nathan, 21.12.2026; §16) | Kein Duplikat des Produkts in der Datei (Nathan baute bisher eine versteckte „… Cut“-Kopie mit angewendetem Boolean); Schnitt folgt Drehung und Neu-Import von selbst; Schnittflächen behalten das Teilematerial. |
| D19 | **Turntable ohne Keyframes**: Der Render-Job dreht das Wurzel-Empty Bild für Bild, danach entstehen die MP4s aus den PNGs; eigene Rahmung über die ganze Umdrehung (Nathan, 22.12.2026; §17) | Projektdatei bleibt unverändert; gleicher Weg wie bei den Bildern (Nachbelichtung, Log, Fortschritt, Abbrechen); weitere Videos lassen sich aus denselben Bildern bauen. |

## 4. Verifizierte Fakten: `STUDIO_DIS.blend`

Pfad: `D:\Marketing\Vorlage Produktrendering\STUDIO_DIS.blend` (gespeichert mit 5.x, zstd-komprimiert, Header `BLENDER17-01v0500`).

**Collections:** `STUDIO_DIS_DEFAULT` → `KAMERAS`, `LICHT` (→ `OBJEKTBELEUCHTUNG` (→ `REFLEX`), `HINTERGRUNDBELEUCHTUNG`), `EMPTIES`, `HINTERGRUND` (`Cylorama` – sic, ohne „c“), `OBJEKT` (enthält Platzhalter `Test Monkey` – nur Objekt, eigenes Mesh, eigenes Material „Testcolor Monkey Orange“, eigener Copy-Location-Constraint; nichts verweist auf ihn → im neuen Projekt löschen, in der Vorlage behalten).

**Light Linking (kritisch):**
- Fülllicht, Hauptlicht, Oberlicht, Streiflicht, Linker/Rechter Reflexstreifen → Empfänger nur Collection `OBJEKT`.
- Hintergrundbeleuchtung links/rechts/Rückwand/Objekt-Spot → Empfänger nur `HINTERGRUND`.
- Keine Blocker-Collections → alle Objekte werfen Schatten. Bodenschatten entstehen daher nur durch die Hintergrundlichter.

**Cyclorama:** Boden bei **Z = −0,3125 m** (tiefster Vertex; im Tool dynamisch aus dem Mesh lesen, nicht hart codieren). Geometry-Nodes-Modifier `GeometryNodes` mit Node-Group `Hintergrundauswahl` (nur „Set Material Index“). Eingang **`Socket_2` = „Ausgewählter Hintergrund“** (Int 0–255). Materialien:
`0 - Anthracite BG` · `1 - Neutral White BG` (ungenutzt) · `2 - Warm White BG` · `3 - DIS Dark Blue BG` · `4 - Transparent BG` (Principled, Alpha 0 → Cyclorama komplett unsichtbar, kein Bodenschatten).

**Kameras** (alle außer der Draufsicht mit Track-To auf Empty `Target Cameras` bei (0, 0, 0,05); die Draufsicht schaut ohne Constraint senkrecht nach unten):

| Kamera | Typ | Position | Optik |
|---|---|---|---|
| Frontansicht | Persp | (0, −3,5, 0) | 80 mm, Sensor 36 mm, Fit Auto |
| Frontansicht links | Persp | (−1,5, −3,162, 0) | 80 mm |
| Frontansicht rechts | Persp | (1,5, −3,162, 0) | 80 mm |
| Hauptkamera | Persp | (0, −3,378, 1,0) | 80 mm (hat doppelten Track-To) |
| Seitenkamera | Persp | (3,5, 0, 0) | 80 mm |
| Rückkamera | Persp | (0, 3,5, 0) | 80 mm – wird nicht genutzt, deckt Cyclorama nicht vollständig ab |
| ISO-Ansicht links/rechts | Ortho | (∓2,375, −2,375, 1,0045) per Driver | Ortho-Scale 1,7; Custom Prop `a` = 2,375, Driver hält Abstand 3,5 m (Skript im Textblock `Text`) |
| Orthografische Draufsicht | Ortho | (0, 0, 3,5) | Ortho-Scale 1,5 |

Einige Kameras haben zusätzliche leere Track-To-Constraints ohne Ziel (harmlos).
Lage der Bodenmitte im Bild (von unten), Vorlage unverändert: Front/Seite/Front L/R 9,0 % · Hauptkamera 11,8 % · ISO 13,5 % · Draufsicht 50 %.

**Render:** Cycles, GPU, 500 Samples, Adaptive Threshold 0,03, Denoising (OptiX), Light Tree an, 4000×2250 @ 100 %, PNG RGBA 8 bit, Compression 15, **Film Transparent immer an**, AgX / Look None. Frames 1–300 @ 60 fps.
**Compositor** (`scene.compositing_node_group` „Compositor Nodes“): Render Layers → Glare (Fog Glow, Strength 0,1) → RGB Curves → Lens Distortion (Dispersion 0,008) → Output.
**World:** zwei Environment-Texture-Nodes **ohne Bild** (Nathan weiß nicht, ob gewollt) → tragen nichts bei; so lassen.

## 5. Konventionen: Kameras, Hintergründe, Namen, Ordner

**Kamera → Bildname** (Rückkamera standardmäßig aus):

| Kamera | Suffix |
|---|---|
| Frontansicht | `Front` |
| Frontansicht links | `Front_Left` |
| Frontansicht rechts | `Front_Right` |
| Hauptkamera | `Front_Top` |
| ISO-Ansicht links | `ISO_Left` |
| ISO-Ansicht rechts | `ISO_Right` |
| Orthografische Draufsicht | `Top` |
| Seitenkamera | `Side` |
| (Rückkamera) | (`Back`) |

**Hintergrund → Index → Name:** Grey = 0 · Bright = 2 · Blue = 3 · Transparent = 4.

**Renderdatei:** `<Artikelnummer>_<Revision>_<Farbe>_<Kamera>.png` → z. B. `922-S7-09-00003_B-01_Blue_Front.png`.
**Ohne** Kurznamen (sonst zu lang) – Nathans Entscheidung. Ältere Projekte weichen ab (deutsche Namen, Kurzname im Dateinamen) → nicht nachbauen.
**Bildformat im Namen** (18.12.2026, §10 „Bildformat“): Platzhalter `{format}` am Ende von `naming.render_file` = `suffix` des Formats – 16:9 (Vorlage) **ohne** Zusatz, 1:1 → `…_Blue_Front_1x1.png`; eine von Hand gesetzte Auflösung bekommt ihr gekürztes Seitenverhältnis (`_5x4`, höchstens zwei Ziffern je Seite). So überschreibt kein Format ein anderes.

**Projektordner:** `<Artikelnummer>_<Revision>_<Kurzname>` → z. B. `931-S7-09-00026_B-01_FaradayCup_30mm` (Kurzname, damit man im Überordner sieht, welches Produkt es ist). Kurzname vom Tool vorschlagen (aus Katalogbezeichnung, CamelCase/Unterstriche), vom Nutzer editierbar.
Liegt im Kategorieordner `D:\Marketing\<Klasse>_<Name>\` (z. B. `931_Faraday_Cups`, `922_Electrostatic_Deflectors`; Ausnahmen existieren: `Slit System`, `Type M`, `951_ARIS`) → vorhandenen Ordner per Präfix `931_` finden, sonst anlegen.

**Inhalt Projektordner:** `<Artikelnummer>_<Revision>.blend` · `Medien-Output/` (fertige Bilder) · `Objekt-Files/` (STEP, PDF; die dort liegenden `.gltf/.bin` stammen von früheren Importen – STEP Importer 1.2.1 legt keine mehr ab, §15) · `Render/` (Bildsequenzen für Videos).

**Projekt anlegen** (`project.py`, 27.11.2026): `check_ids` (Muster aus `naming`, `re.fullmatch` – `$` allein ließe einen Zeilenumbruch am Ende durch), `find_category_folder` (Ordner mit Präfix `931_` unter `rendering_root`, `None` wenn keiner, Fehler bei mehreren), `project_paths` (alle Pfade nach Schema; prüft auch den Kurznamen gegen `naming.short_name_pattern` = Buchstaben/Ziffern/`_`/`-`, passt auf alle 22 vorhandenen Projekte), `create_project` (Ordner anlegen, STEP nach `Objekt-Files` kopieren, Vorlage laden → sofort als Projektdatei speichern → Platzhalter löschen; D17).
**Bestehende Projektdatei: standardmäßig geschützt** (Entscheidung Nathan, 27.11.2026): `create_project` wirft `FileExistsError`, ersetzt nur mit `overwrite=True`. Der Assistent bietet dann „Bestehendes Projekt öffnen“ oder „Neu anlegen (ersetzt die Projektdatei)“. Grund: In der Projektdatei steckt Handarbeit (Materialkorrekturen, Drehungen, Schnitte) – anders als die jederzeit neu erzeugbaren Renderings (die werden standardmäßig überschrieben, §10).
Fallstrick Windows/Python 3.13: `shutil.copy2` einer Datei auf sich selbst (STEP liegt schon in `Objekt-Files`) wirft `PermissionError` (WinError 32) statt `SameFileError` → vorher mit `os.path.samefile` prüfen. `bpy.ops.wm.open_mainfile` verwirft ungespeicherte Änderungen ohne Rückfrage → der Assistent fragt vorher (`bpy.data.is_dirty`).

**Formate:** Artikelnummer `^\d{3}-S7-\d{2}-\d{5}$` (meist `S7-09`, Motorsteuerungen `S7-10`). Revision `^[A-Z]-\d{2}$` (in der Praxis `[A-Z]-01`; „UE“ ist irrelevant).

## 6. Platzierung & Rahmung (Spezifikation)

### Messdaten aus bisherigen transparenten Renderings (4 Produkte, 24 Bilder)
- Unterkante: Front/Seite/Front L/R 8,1–8,8 % · Front_Top 10,7–11,3 % · ISO 8,5–10,4 % (Ausreißer 17,2 %).
- Produkthöhe: 45–57 % der Bildhöhe; oben frei 34–45 %.
- Produktbreite: 8–35 %; links ≈ rechts (horizontal zentriert), seitlich je 32–46 % frei.
- Draufsicht: zentriert, keine einheitliche Regel erkennbar (größte Ausdehnung 41–63 % der Bildhöhe).
Rohdaten: §14.

### Algorithmus (v0.1)
1. **Import** → alle Teile unter einem Root-Empty in `OBJEKT`; Platzhalter (`template.placeholder_objects`) im neuen Projekt **löschen** samt Mesh und nur von ihm benutztem Material (Nathan, 27.11.2026; `project.remove_placeholders`). Reihenfolge beim Anlegen: Vorlage öffnen → sofort als Projektdatei speichern → dann ändern, damit die Vorlage nie überschrieben wird.
2. **Normieren:** Bounding Box aus evaluierten Mesh-Vertices (Welt), Produkt um Boden-Mittelpunkt so skalieren, dass größte Abmessung ≈ 0,4 m (Konfig). XY-Mitte auf (0, 0), Unterkante auf Cyclorama-Boden.
3. **Punkte:** alle Welt-Vertices des Produkts als numpy-Array (`foreach_get`); Projektion aller Punkte in alle Kameras dauert 3 ms (931, 24 k Punkte) bzw. 13 ms (922, 128 k) → keine konvexe Hülle nötig.
4. **Schlankheit** aus der Frontansicht: `s = Höhe_px / Breite_px` der projizierten Punkte (unabhängig vom Zoom: `s = Δb / Δa`, s. u.). Zielhöhe `h_ziel` = 50 % bei `s ≤ 1,5`, 80 % bei `s ≥ 3,0`, linear dazwischen (Schwellen in der Konfig, mit Nathan kalibrieren). Gleiche Zielhöhe für alle Ansichten außer Draufsicht → konsistente Produktgröße über die Perspektiven.
5. **Pro Kamera** (außer Draufsicht): Zoom (Persp: `lens`; Ortho: `ortho_scale`) so wählen, dass die Silhouettenhöhe = `h_ziel`, **aber** Breite ≤ `w_max` (Default 60 %, kalibrieren) – dann breitenbegrenzt. Danach `shift_y`, sodass der tiefste Punkt bei 9 % liegt, und `shift_x` zur horizontalen Zentrierung.
   **Geschlossene Lösung, keine Iteration** (verifiziert 20.11.2026 gegen `world_to_camera_view`, Abweichung ≈ 1e-7): Da Position und Blickrichtung fest sind (Track-To), hat jeder Punkt feste Bildebenen-Koordinaten im Kamerasystem – Persp `a = x/−z`, `b = y/−z`; Ortho `a = x`, `b = y`. Mit Zoom `k` (Persp `lens/sensor_width`, Ortho `1/ortho_scale`; Sensor-Fit AUTO, Querformat) und Seitenverhältnis `r = W/H` gilt im Bild (0…1, unten links): `u = 0,5 + k·a − shift_x`, `v = 0,5 + (k·b − shift_y)·r`. Daraus: `k = min(h_ziel / (Δb·r), w_max / Δa)`, `shift_x = k·(a_min + a_max)/2`, `shift_y = k·b_min − (unten − 0,5)/r`. Kamera-Matrix wie Blender selbst mit `matrix_world.normalized()` verwenden.
   Prototyp-Ergebnis 922 Front: Breite 28,1 %, Höhe 50 %, unten 9 % (Nathans Rendering: 27,1 / 48,2 / 8,8 %).
6. **Draufsicht:** zentriert (shift_x/shift_y); Default: gleicher Maßstab (Pixel pro Meter) wie Frontansicht, begrenzt auf ≤ 60 % Breite / ≤ 80 % Höhe – mit Nathan kalibrieren.
   **Umgesetzt** in `core/placement.py` (`frame_all`, 20.11.2026); Konfig: `[framing] reference_camera`, `top_view_scale` (Breite der Draufsicht relativ zur Frontansicht).
   **Kontaktabzug-Vergleich** (`tools/contact_sheet.py`, transparent, Ränder aus dem Alphakanal): 922 bei 50 % Auflösung überall unten 8,8 %, Höhe 50,3 % (bei 10 % Auflösung 8,4 / 51,1 % – Kantenglättung/Glow; Nathans Renderings: Front 8,8 %). Abweichungen zu Nathans Bildern = Kalibrierfragen: Front_Top bei ihm unten 10,7–11,3 % (Regel: 9 %), ISO bei ihm 45–57 % hoch (uneinheitlich), Draufsicht 922-00003 bei ihm 1,3× größer (andere Projekte ≈ 1,05×).
   **Entscheidung (Nathan, 20.11.2026):** Unterkante **überall 9 %**, auch Front_Top – keine Ausnahme pro Kamera. ISO (50 %) und `top_view_scale = 1.0` bleiben vorerst Standard; Draufsicht bei Bedarf nur über `top_view_scale` nachjustieren.
7. Kamerapositionen, Track-To und Zielpunkt **nicht** verändern (Licht/Perspektive bleiben wie in der Vorlage). Werte pro Kamera im Sidecar speichern.
8. Plausibilitätsprüfung + Warnung, wenn ein Teil das Bild verlässt oder unter dem Boden liegt.

## 7. Materialzuordnung

### Ziel-Presets
`Stainless Steel` (glänzend, für Normteile) · `Stainless Steel.001` (weniger reflektierend, für generische/eigene Metallteile) · `Copper` · `Copper Dark`. Andere Farben bleiben, weil sie gewollt sind.

### Befund aus den Beispielprojekten (STEP-Originalfarben vs. Nathans finale Zuordnung)
- **922-S7-09-00003_B-01 (Deflector ISO-F100):** Im STEP haben **alle 148 Teile dieselbe Farbe** (0,591 / 0,638 / 0,855 = SolidWorks-Standard-Blaugrau, „keine Darstellung zugewiesen“) → Farbe ohne Aussage, nur Namen helfen. Normteile (ISO 4762, ISO 7092, ISO 7380, KerbKonus, Power push-on Contact, Connecting Pin, Name Plate) → Stainless Steel. Eigene Teile `922-S7-01-…` (Kammer, Deckel, Elektroden, Adapterflansch, **Insulator**) → Stainless Steel.001. Verdeckte Teile (Copper Gaskets, KF-Zentrierringe, innere Schrauben) blieben unverändert (irrelevant, nicht sichtbar).
- **931-S7-09-00026_B-01 (Faraday Cup 30 mm):** Kupferrot (0,672 / 0,184 / 0,112) → Copper (Base Solid, Cup, Aperture). Dunkles Kupfer (0,25 / 0,10 / 0,093) → Copper Dark. Cremeweiß (1,0 / 0,888 / 0,784 – eigentlich Keramik) bei Insulator Ring/Insulating Spacer → Stainless Steel. Fast-Weiß (0,973 / 0,965 / 1,0) Insulating bush: 4× Original, 2× Stainless Steel.001 (inkonsistent → jetzt Regel D10: Stahl). Schrauben teils ersetzt, teils Original-Grau.

### Regeln v0.1 (Reihenfolge = Priorität, erste passende gewinnt; als Liste in der Konfig)
Teilename = Objektname ohne `.001`-Suffixe/`_default`, zusätzlich Namen der Eltern-Collections. Farbe = Base Color des Original-Slots (HSV).

1. **Kupfer per Name:** `\b(Cu|Copper|Kupfer|OFHC)\b` → Copper (z. B. „ISO 4762 - M6 x 12 - Cu“, „Copper Gasket“).
2. **Kupfer per Farbe:** Farbton 0–20°, Sättigung ≥ 0,5, Helligkeit ≥ 0,45 → Copper; Farbton 0–20°, Sättigung ≥ 0,4, Helligkeit < 0,35 → Copper Dark.
3. **Normteile/Zukaufteile per Name:** `^(ISO|DIN|EN)\s?\d+`, `M\d+(\.\d+)?\s?x\s?\d+`, `KerbKonus|Threaded Insert|Helicoil|Screw|Schraube|Mutter|Washer|Scheibe|Name Plate|Typenschild|Feedthrough` sowie die kurzen Wörter `Contact|Pin|Nut|SMA|SHV` **nur mit Buchstaben-Grenzen** (`(?<![a-z])…(?![a-z])`, case-insensitive – sonst trifft „SMA“ auf „small“, und `\b` versagt bei „Contact_1.6“) → Stainless Steel.
4. **Eigene Teile und Isolatoren:** `\d{3}-S7-\d{2}-\d{5}` oder `Insulat|Isolat|Isolier` im Namen → Stainless Steel.001 (Isolatoren immer Stahl, D10 – auch wenn cremefarben).
5. **Fallback Farbe (HSV):** SolidWorks-Standardfarbe (0,591/0,638/0,855 ± 0,02) → Stainless Steel.001. Weiß/Creme (V ≥ 0,9 und S ≤ 0,3) → **„unsicher“**, Original behalten, im UI markieren. Grau (S < 0,25) → Stainless Steel.001. Andere gesättigte Farben → Original behalten.
   Referenzwerte (HSV): Kupfer 8°/0,83/0,67 · dunkles Kupfer 3°/0,63/0,25 · Creme (Keramik) 29°/0,22/1,00 · Fast-Weiß 254°/0,04/1,00 · warmes Schraubengrau 31°/0,19/0,38 und 29°/0,11/0,56 · Hellgrau bläulich 203°/0,07/0,85.

**Validierung** (`tools/rule_prototype.py`): Von 128 Material-Slots, die Nathan in beiden Projekten ersetzt hat, sagen die Regeln **122 identisch** voraus. Abweichungen: 931 – Insulator Ring, Insulating Spacer, Suppressor Electrode (Nathan: Stainless Steel, Regel: .001); 922 – drei Teile des SHV-Feedthroughs (Nathan: .001, Regel: Stainless Steel). Beides sind Fälle, in denen Nathan projektübergreifend selbst unterschiedlich entschieden hat. Teile, bei denen er das Original behalten hat, sind überwiegend verdeckt (Dichtungen, Zentrierringe, innere Schrauben).

**Umgesetzt** in `core/materials.py` (20.11.2026): Regeln als `[[materials.rules]]` in `defaults.toml` (Kriterien `name` als Regex, `hue`/`saturation`/`value` als Bereiche – Farbton darf über 0° laufen –, `rgb` ± `tolerance`; Ziel = Preset, `"keep"` oder `"uncertain"`; Grenzen inklusive). Tippfehler in Schlüsseln und kaputte Muster werden mit Regel-ID gemeldet. `propose()` liefert pro Slot einen Vorschlag – für alle 186 Slots von 931/922 identisch mit dem Prototyp. `apply(proposals, library)` prüft erst, ob alle Presets in der Bibliothek sind (alles oder nichts), und setzt auf ersetzte Originale einen **Fake User**: Blender 5.2 verwirft Materialien ohne Nutzer beim Speichern + Neuladen (verifiziert) – sonst gäbe es kein „zurück zur Originalfarbe“. Proposals enthalten bpy-Verweise → kurzlebig (nach Undo/Neuladen ungültig); gespeichert wird über Teilename + Slot-Index.
**UI:** Tabelle Teil/Gruppe | Originalfarbe | Vorschlag | Regel | Sicherheit; Dropdown zum Ändern; „Teil isolieren“ im Viewport; Korrektur optional als neue Regel speichern; Zuordnung im Sidecar.

### Prüfung von Hand (04.12.2026)
**Befund an 10 echten STEP-Dateien** (Probe über `D:\Marketing`, Regeln aus `defaults.toml`):
- **2 von 10 kommen ganz ohne Farben an** (931-00009 Faraday Cup 30W: 81 Teile, 933-00016 Wien Filter CF63: 145 Teile). Die Teile haben dann **keinen einzigen Material-Slot** – `propose()` lieferte für sie nichts, gerendert hätte Blender sein Standard-Hellgrau.
- Die Namensregeln allein treffen dort 89 % bzw. 94 % der Teile. Übrig bleiben z. B. Cable Lug M3-Ni, Split Bush top M2/M3, Stepper Motor (931-00009), Magnet 100x100x5, Magnet NE1000, Steel Plate, „Socket Crimp Cantact“ (Tippfehler im CAD-Namen; 933-00016).
- „Unsicher“ (weiß/creme) ist selten: nur 943-00012 (Target Manipulator) mit 4 Teilen / 11 Slots (Cable Lug M3-Ni, HTR1001 Assembly, Split Bush top M2/M3). Dieselben Normteile tauchen in mehreren Produkten auf → später „als Regel merken“ lohnt sich.
- Keine Meshes werden zwischen Objekten geteilt, alle Slots hängen am Mesh (`link = DATA`); bis zu 12 Slots pro Teil (HTR1001).

**Entscheidungen (Nathan, 04.12.2026):**
- **Teil ohne Farbe und ohne passende Regel** → vorläufig `Stainless Steel.001` (Konfig `materials.fallback`) **und** auf die Prüfliste. Allgemein: Wo es kein Original zum Behalten gibt (kein Slot, leerer Slot), gilt das Fallback + Prüfen.
- **Panel „Materialien“** (zwischen „Produkt drehen“ und „Rendern“): Prüfliste der unsicheren Teile (je Teil einmal, mit Anzahl gleicher Teile „(×3)“) **und** das im Viewport angeklickte Teil – jeweils mit einem Menü: die vier Presets + „Originalfarbe aus der STEP-Datei“ (falls es eine gab). Eine Auswahl gilt für alle gleichnamigen Teile und nimmt sie von der Prüfliste (auch „Stainless Steel.001“ bestätigen).
- **Zeigen** = Lokalansicht (`view3d.localview(frame_selected=True)`): nur dieses Teil, herangezoomt. Noch einmal klicken (oder „Zurück zur Kamera“) verlässt sie, und die **Kameraansicht kommt von selbst zurück** (in Blender mit Oberfläche erprobt; Lokalansicht wirkt nur im Viewport, nicht beim Rendern).
- **Rendern bleibt erlaubt**; im Render-Kasten steht „n Teile noch ungeprüft“.

**Umsetzung:**
- Zustand als **Custom Properties am Objekt** (mit der .blend gespeichert, wandern beim Umbenennen mit): `dis_render_check` = Slot-Indizes auf der Prüfliste (Schlüssel wird gelöscht, wenn leer), `dis_render_original` = {Slot-Index als Text: Name des importierten Materials} für „zurück zur Originalfarbe“. Ersetzte Materialien behalten einen Fake User (§7 oben).
- `propose(objects, rules, fallback)` behandelt ein Teil ohne Slot wie einen leeren Slot; `apply` legt den Slot an, merkt sich die Originale und setzt die Prüf-Markierung; `to_check`, `part_objects`, `original_material`, `assign` für das Panel (`core/materials.py`). `prepare_product` hebt am Ende die Auswahl auf (der Importer wählt alle Teile aus; sonst stünde unter „Ausgewähltes Teil“ gleich eine Schraube).
- UI in `ui/material_check.py`: `show_part` (Lokalansicht an/aus/wechseln), `choose_material` (`wm.popup_menu` mit einem Eintrag pro Wahl), `set_material` (`bl_options = {"UNDO"}` ohne `REGISTER` → Strg+Z geht, aber kein „Letzte Aktion anpassen“-Kasten). Teilname in eigener Zeile, darunter das Material über die volle Breite – in der schmalen Seitenleiste wurden „[Teil][Material]“ nebeneinander beide abgeschnitten.
- Wahl von Hand steht seit 21.12.2026 im Sidecar (`dis_render_choice`, §10 „Sidecar“). Später: Korrektur „als Regel merken“.

## 8. Materialbibliothek

**Quelle der Presets:** `D:\Marketing\931_Faraday_Cups\931-S7-09-00026_B-01_FaradayCup_30mm\931-S7-09-00026_B-01-new.blend` (enthält alle vier).

**Aufbau der Presets (verifiziert):**
- `Stainless Steel`/`.001`: prozedurale Node-Group „Stainless Steel“ (gebürstet per Noise auf **Generated**-Koordinaten → größenunabhängig; Untergruppen Mapping Ver. 4, Micro Roughness, Reflection, Fresnel …), per Mix Shader (Faktor 0,2) mit einem Principled BSDF kombiniert, der Poliigon-Texturen (BaseColor, Metallic, Roughness, Normal) nutzt. Unterschied der beiden: Roughness/Metallic-Verdrahtung.
- `Copper`/`Copper Dark`: wie Stainless Steel + zweiter Mix (Faktor 0,2) mit Principled in Kupferfarbe (0,995 / 0,249 / 0,132 bzw. 0,25 / 0,10 / 0,093).

**Wichtiger Befund:** Die importierten Teile haben **keine UV-Maps** (alle 185 importierten Meshes beider Projekte geprüft; UVs haben nur die manuell erzeugten „Cut“-Objekte der Schnittansicht). Image-Texture-Nodes ohne Vector-Eingang nutzen UV → ohne UV-Map liest Cycles überall denselben Texel (per Testrender verifiziert: Bildvarianz ≈ 0). **Die 8K-Poliigon-Texturen wirken also bei normalen Renderings nur als Konstanten**; der gebürstete Look kommt allein aus der prozeduralen Gruppe. (Bei Schnittobjekten mit UVs würden sie sichtbar – relevant für v0.2.)

**Entscheidung (Nathan, 20.11.2026): A** – Look 1:1 behalten, Bildtexturen durch Konstanten ersetzen.
**Umgesetzt:** `tools/build_material_library.py <quelle.blend> <bibliothek.blend>` ersetzt jeden Image-Texture-Node durch einen RGB-Node (+ Value-Node für Alpha, falls benutzt) und schreibt nur die vier Presets samt Node-Groups (`bpy.data.libraries.write`, 388 KiB, keine Bilder).
- Konstante = was Cycles bei UV (0, 0) liest: Mittel der vier Eck-Texel (Linear + Repeat), **im gespeicherten sRGB gemittelt, dann linearisiert** – per Emissions-Render auf einer Fläche ohne UV verifiziert. Werte: BaseColor 0,4397/0,4508/0,4692 · Metallic 0,9804 · Roughness 0,2245 · Normal 0,501/0,510/1,0.
- Normal Map (Tangent Space) ohne UV/Tangenten: Cycles nimmt die unveränderte Normale → Node bleibt, wirkt wie bisher nicht.
- Vergleich 931 (Front, ISO_Left, Front_Top; 25 %, 128 Samples, fester Seed, ohne Denoiser): Original vs. Bibliothek weicht in 20–26 von 562 000 Pixeln um > 0,001 ab (Pfad-Divergenz durch Rundung), ein anderer Seed in ~150 000 Pixeln → visuell identisch.
- Offen: 26 Node-Groups enthalten Duplikate (`Fresnel.001` …) – harmlos, Aufräumen optional.
- **Ablage (Nathan, 20.11.2026):** `dis_render/assets/DIS_Materialbibliothek.blend` → wird mit der Extension ausgeliefert; Konfig `paths.material_library` relativ zum Add-on-Ordner. Laden per Append (`bpy.data.libraries.load(link=False)`), vorhandene Presets gleichen Namens werden wiederverwendet.
Optionen zum Nachlesen:
- **A – Look 1:1 behalten (empfohlen für v0.1):** Image-Nodes durch die Konstanten ersetzen, die Cycles heute liest (Texel bei UV (0, 0), Repeat + Linear). Keine externen Dateien mehr, kleine Bibliothek. Vorher/Nachher-Testrender pixelgenau vergleichen (Achtung: Normal Map im Tangent Space ohne UV).
- **B – Echte Brushed-Textur** per Box-/Triplanar-Projektion (Object-Koordinaten). Sieht anders aus als bisher → nur nach Freigabe.

Weitere Aufgaben: Node-Groups deduplizieren (prüfen, ob „Stainless Steel“ und „Stainless Steel.001“ als Gruppen identisch sind); beim Append vorhandene Datenblöcke wiederverwenden statt `.001` zu erzeugen.
Texturen (falls B): `D:\Marketing\Vorlage Produktrendering\Assets\Materials\Poliigon_MetalSteelBrushed_7174\8K\` (BaseColor/Metallic/Roughness JPG, Normal PNG, AO JPG, Displacement TIFF, .mtlx).

## 9. Produktkatalog (Excel)

Datei: „Checklist Product Catalog.xlsx“, Blatt `Tabelle1`. Pfade (Nathan, 11.12.2026):
- **Original** (Fileserver): `Y:\Projects\Default\S7 POC\20-Update Product Catalog for website\Project Management\Checklist Product Catalog.xlsx` – Leserecht beantragt (11.12.2026 noch „Permission denied“).
- **Kopie** (Fallback): `D:\Marketing\Checklist Product Catalog Copy.xlsx`, heruntergeladen aus Rafaels OneDrive (Teams-Chatdatei; eine Einzelfreigabe lässt sich nicht per OneDrive synchronisieren, „Verknüpfung“ erzeugt nur eine `.url`).
- Das Add-on soll das Original lesen und **auf die Kopie ausweichen**, wenn das Original nicht erreichbar ist (Nathan, 11.12.2026).

Aufbau (Kopie vom 11.12.2026 untersucht):
- Zweizeiliger Kopf: Zeile 1 `Main category`, `Sub category`, `relevant for Marketing/Sales`, `Product`, …, `Rendering yes/no?`, …; Zeile 2 unter „Product“: `Number`, `Revision`, `Discription` (sic).
- Kategorien in verbundenen Zellen (`900 - Facilities` / `931 - Faraday Cups` …); bei verbundenen Zellen steht der Wert nur in der ersten Zeile → beim Lesen nach unten weitertragen.
- 60 Artikelnummern (+ EBIS-C2 ohne Nummer); Revisionen `A-01`, `B-01`, `C-01`, … sowie `UE` (8×). „relevant for Marketing/Sales“: 30 × `yes`, 22 × `no`, 8 leer. Zweites Blatt `Project scope` (Notizen, unwichtig).
- Spalten per Kopfzeilen-Namen finden (nicht per Index). Nur lesen.
- Abgleich mit `D:\Marketing` (11.12.2026): Revisionen stimmen meist; 933-00016 liegt als B-01 vor, Katalog sagt B-05; 931-00026 (Faraday Cup 30 mm) fehlt im Katalog; Testprojekte mit `Z-99`.

**Entscheidungen (Nathan, 11.12.2026), umgesetzt in `core/catalog.py` + Dialog „Neues Projekt …“:**
- Lesen mit **`openpyxl`**, als Wheels mitgeliefert (`dis_render/wheels/`: `openpyxl-3.1.5`, `et_xmlfile-2.0.0`, reines Python, zusammen 269 KiB; `blender_manifest.toml` → `wheels`). Blender installiert sie beim Aktivieren bzw. beim nächsten Start nach einer Manifest-Änderung nach `extensions/.local/lib/python3.13/site-packages` (erprobt, auch für die Junction-Installation). Tests nehmen die Wheels direkt auf `sys.path`.
- **Datei:** `paths.catalog` ist eine **Liste**, die erste lesbare Datei gewinnt (Original vor Kopie). Pfade nur in der Nutzer-Konfig (`<Extension-Nutzerordner>/config.toml`). Der Dialog zeigt an, wenn die Kopie benutzt wird, oder dass kein Katalog erreichbar ist bzw. er nicht lesbar ist.
- **Auswahl:** nur Zeilen mit `yes` in „relevant for Marketing/Sales“ (`catalog.relevant_value`, leer = alle), im Menü „Produkt“ nach Unterkategorie gruppiert.
- **Felder bleiben frei:** Die Wahl füllt Artikelnummer, Revision (bei `UE` leer → eintippen) und Kurzname aus; alles bleibt änderbar, „– von Hand eingeben –“ ist der erste Eintrag. Der Dialog funktioniert ohne Katalog.
- **Kurzname:** von einem vorhandenen Projekt derselben Artikelnummer (neueste Revision), sonst aus der Beschreibung: Wörter mit `_` verbunden, Bindestrich nur innerhalb eines Wortes („Wien Filter CF63 - 4 BNC-Pins“ → `Wien_Filter_CF63_4_BNC-Pins`).
- „Rendering yes/no?“ wird (noch) nicht ausgewertet.

## 10. Rendering

- Pro Produkt 39 Bilder (8 Kameras × 5 Hintergründe, Draufsicht ohne Schatten; bis v0.2 32 Bilder). Dauer laut Nathan: Bright ≈ 1,5 min, andere 30–45 s → **≈ 25–30 min pro Produkt**.
- Hintergründe können nicht aus einem Render abgeleitet werden (Farbe beeinflusst Licht/Reflexe).
- GPU im Skript explizit setzen (Hintergrundprozess/Kollegen-PCs): `prefs.addons['cycles'].preferences.compute_device_type = 'OPTIX'`, `get_devices()`, alle Geräte aktivieren, `scene.cycles.device = 'GPU'`; Fallback CUDA → CPU; Denoiser OptiX → OpenImageDenoise.
- Hintergrund-Render (umgesetzt 27.11.2026, `core/job.py`): Projekt speichern → `job.start(blend, job, job_path)` schreibt die Job-Datei (JSON: `article`, `revision`, `out_dir`, `log`, optional `overwrite`, `resolution_percent`, `samples`) und startet `bpy.app.binary_path -b <projekt.blend> --python-exit-code 1 --python-expr "<import des Moduls über __name__>; main()" -- <job.json>` per `subprocess.Popen` (kehrt sofort zurück, kein Konsolenfenster). Im Kindprozess: `job.main()` → GPU-Setup, `render.render_all(..., log=…)`.
  Log-Datei (zeilenweise, sofort geschrieben): `file: …`, `device: …`, `Transparent: exposure …`, `[i/n] <datei>` bzw. `[i/n] exists, skipped: …`, am Ende `done: k images` oder `error: <Traceback>`; Exit-Code 0/1. Das Panel liest den Fortschritt aus der letzten `[i/n]`-Zeile. Getestet mit echtem zweiten Prozess (32 Bilder, 2 %, 13 s).
- Bestehende Dateien: **standardmäßig überschreiben** (Entscheidung Nathan, 27.11.2026 – ersetzt „nur mit Bestätigung“): Neu rendern heißt, die Bilder im `Medien-Output` werden ersetzt. Konfig `render.overwrite_existing = true`, `render.render_all(overwrite=True)` als Standard. Abschaltbar (`overwrite=False`): vorhandene Bilder werden übersprungen – nützlich, um einen abgebrochenen Lauf fortzusetzen.
- **Nachbelichtung (heute Photoshop, muss ins Tool – Nathan, 27.11.2026):** Grey- und Blue-Renderings hellt Nathan in Photoshop auf („Licht → Belichtung +1,2“), Bright nicht.
  Gemessen (eigene Re-Renderings seiner Projektdateien vs. ausgelieferte PNGs, Pixel für Pixel, 25 %): Der Schritt entspricht einer **reinen linearen Verstärkung** auf dem sRGB-Bild (sRGB → linear, × 2^EV, → sRGB), gleich für alle Kanäle: **Grey +1,70 EV** (Abweichung 0,004 / 0,008), **Blue +1,65 EV** (0,024 / 0,017) – identisch bei 922 Front und 931 ISO_Left. Das nominelle „+1,2“ wirkt also wie ≈ +1,7 EV linear. Bright: unverändert (Abweichung 0,003).
  Umsetzung geplant: pro Hintergrund ein Wert in der Konfig, nach dem Rendern auf das Bild angewendet (nicht `view_settings.exposure`: das wirkt vor AgX und sähe anders aus). Zwischenschritt in 16 bit, damit dunkle Verläufe nach der ×3,2-Verstärkung nicht stufig werden.
  **Transparent:** Nathan hellt **nach Augenmaß** auf (27.11.2026) → kein fester Wert: lineare Verstärkung bräuchte 922 ≈ +4,7 EV, 931 ≈ +2,7 EV, Tonkurven unterschiedlich. Gemeinsam ist das Ziel: mittlere Produkthelligkeit (sRGB) 0,557 bzw. 0,529 → **≈ 0,54**.
  Lineare Verstärkung auf diesen Zielwert brennt die Lichter aus (931: 41 % weiße Produktpixel, Nathan 13,5 %). **Blender-Belichtung vor AgX** (`view_settings.exposure`, AgX rundet Lichter weich ab) trifft besser: 922 +4,25 EV → Abweichung 0,034 bei 0,2 % ausgebrannt (Nathan 0,1 %); 931 +2,25…2,5 EV → 0,064 (Nathan brannte hier mehr aus). Visuell sehr nah (Vergleichsbild 27.11.2026).
  Pro Ansicht oder pro Produkt? Nathans 8 transparente 922-Ansichten haben sehr unterschiedliche Produkthelligkeit (Side 0,22 … Front_Right 0,60). Mit **einer** Belichtung für alle Ansichten (+4,0 EV) treffen 6 von 8 auf ≈ ±0,03 (Front, Front_L/R, Front_Top, ISO_L/R); Side und Top hat er deutlich dunkler gelassen. → Vorschlag: Belichtung **einmal pro Produkt** an der `reference_camera` (Frontansicht) bestimmen und für alle Ansichten verwenden (einheitlicher Look; die dünne Seitenansicht würde sonst stark aufgehellt).
  `render.auto_exposure` vorab getestet: 922 Front +4,04 EV, 931 ISO_Left +2,58 EV, 931 Front +3,17 EV, je < 1,1 s (Vorschau 10 %, 16 Samples, 12 Bisektionsschritte); Gegenprobe bei 25 %/128 Samples: Produktmittel 0,535–0,537 (Ziel 0,54).
  **Entscheidung (Nathan, 27.11.2026): Automatik.** Transparent automatisch – Belichtung vor AgX so wählen, dass die mittlere Produkthelligkeit den Zielwert (Konfig, 0,54) erreicht; Bestimmung an einer kleinen Vorschau per `save_render` mit verschiedenen Belichtungen (kein Neu-Rendern), später optional Korrektur pro Produkt im UI (Sidecar).
- **Ausgebrannte Lichter nach der Nachbelichtung (Nathan, 04.12.2026, z. B. Z-99 Blue Front_Top):** Ursache ist die *harte* Begrenzung der reinen Verstärkung. Die Oberseite (glatte Kupferfläche, Hauptkamera schaut steil darauf und sieht die Spiegelung des Oberlichts) ist schon im Rohbild 0,80 und fast neutral (AgX entsättigt sehr helles Licht); ×2^1,65 ≈ 3,1 hebt sie auf 1,33 → 86 % der Fläche reines Weiß, Bohrungen verschwinden.
  Photoshop rundet die Lichter dagegen ab: in Nathans ausgelieferten Bildern 0,00–0,02 % ausgebrannte Pixel, reine Verstärkung 0,06–2,5 %. Angepasst (Anzeigeraum, g = unbegrenzter sRGB-Wert nach der Verstärkung): y = g für g ≤ k, sonst y = k + (1−k)(1 − e^−(g−k)/(1−k)) – Steigung 1 am Knie (kein Knick), nähert sich 1, ohne sie zu erreichen. **Bestes Knie k = 0,62** für Grey und Blue (931 ISO_Left). Gegenprobe Fehler helle Pixel hart → Schulter: 922 Grey Front 0,159 → 0,108, 922 Grey Front_Top 0,158 → 0,111, 922 Blue Front_Top 0,069 → 0,061; Mitteltöne jeweils unverändert, ausgebrannt danach 0 %. Konfig `highlight_knee` pro Hintergrund (fehlt = 1,0 = harte Begrenzung wie bisher).
  Grenze: Die Oberseite bleibt in Front_Top hell (≈ 0,89–0,94 statt 1,0, mit Zeichnung) – das kommt vom Licht der Vorlage, nicht von der Nachbelichtung; Photoshop hätte dasselbe ergeben.
- **Hintergrund-Spot folgt Frontansicht links/rechts (Nathan, 04.12.2026):** Der Flächenstrahler „Hintergrundbeleuchtung Objekt-Spot“ (im Ursprung) zielt per Track-To auf das Empty „Target Background Spot“ (0; 4,75; 0, ohne Parent). Nathan setzte dessen X für die seitlich versetzten Frontkameras von Hand auf ≈ ±2,25 m. Exakt: Sichtlinie Kamera → `Target Cameras` bis zur Ebene y = 4,75 verlängern, x = c.x + (4,75 − c.y)/(t.y − c.y)·(t.x − c.x) = **+2,2531** (links, Kamera −1,5/−3,162) bzw. **−2,2531** (rechts); Front und Front_Top liegen auf der Achse (0). Andere Kameras bleiben laut Nathan unverändert → Kennzeichen `spot_follows = true` nur an diesen zwei Kameras, Y/Z unverändert, nach dem Lauf zurückgesetzt.
  Geprüft (922 Grey Front_Left, 20 %): Spot bei X = 0 → hellste Hintergrundspalte bei 1 % der Bildbreite (Spot am Rand), bei +2,2531 → 49 %, Nathans Bild 48 %, Profilkorrelation 1,000.
- **Kontaktabzug im Panel (Entscheidungen Nathan, 04.12.2026):** alle aktiven Kameras mit **Grey** (inkl. Nachbelichtung, sieht aus wie die Auslieferung), Vorschau-Auflösung/Samples aus `render.preview_*`, im zweiten Blender wie der finale Render (gleiche Fortschrittsanzeige). Ergebnis als **`<Artikelnummer>_<Revision>_Contact_Sheet.png` im Projektordner** (`naming.contact_sheet_file`, Name von Nathan; nicht in `Medien-Output`, jedes Mal überschrieben), Einzelbilder nur temporär; Anzeige automatisch in einem **eigenen Blender-Fenster** (Bildeditor, beim nächsten Lauf aktualisiert).
  Fenster (in Blender mit Oberfläche erprobt, 04.12.2026): `screen.area_dupli` auf den 3D-View (neues Fenster mit genau einem Bereich, so groß wie der 3D-View; `wm.window_new` kopiert das ganze Layout, `screen.info_log_show` ist nur 900×580) → Bereich auf `IMAGE_EDITOR`, Bild setzen, `image.view_all(fit_view=True)` – klappt sofort, auch aus dem Timer (`temp_override`). Läuft schon ein Bildeditor mit dem Bild, wird nur `image.reload()` gemacht. Ende zu Ende mit der Vorlage: Knopf → Fenster in 7,6 s. Ein beim Speichern offenes Kontaktabzug-Fenster wird mit der Projektdatei gespeichert (harmlos). Layout: 4 Spalten, Kamera-Suffix in einem dunklen Band über jedem Bild (`blf.bind_imbuf` + `imbuf`, in 5.2 auch headless verfügbar), halbtransparente Pixel über Grau 0,5 (Grey-Renderings haben ≈ 900 solche Pixel, Film Transparent ist immer an).
  Gemessen 922 (148 Teile, OptiX, 20 % = 800×450, 32 Samples): 8 Kameras 31 s, davon ≈ 3,3 s pro Bild Szenen-Synchronisation. Mit **`render.use_persistent_data = True`** 8,0 s (erstes Bild 3,7 s, dann 0,6 s); bei 10 % 1,8 s. Zusammensetzen 0,4 s. → Kontaktabzug mit persistenten Daten. Ende zu Ende (zweiter Blender inkl. Start und Laden, 922): **9,8 s** statt 33,3 s; beide Kontaktabzüge gleich bis auf max. 1/255 in 0,7 % der Pixel. Job-Schlüssel: `contact_sheet` (Zielpfad; Einzelbilder dann in einem temporären Ordner), `background` (nur dieser Hintergrund, unbekannter Name → Fehler), `persistent_data`. Für den finalen Render wäre dasselbe ≈ 32 × 3 s ≈ 1,5 min pro Produkt schneller – vorher prüfen, dass die Bilder identisch bleiben.
  **Falle (11.12.2026):** Mit `use_persistent_data` übernimmt Cycles den **Wechsel des Hintergrunds** (Geometry-Nodes-Eingang `Socket_2`) zwischen zwei Bildern **nicht** – alle Bilder behalten den Hintergrund des ersten (z. B. Grey nach Transparent durchsichtig). Heute unkritisch: Kontaktabzug rendert nur Grey, der finale Render läuft ohne persistente Daten. Abhilfe erprobt: nach `set_background` **`cyclorama.update_tag()`** → Wechsel klappt; 922, alle 32 Bilder bei 25 %: 29,3 s → 15,5 s, Bilder gleich bis auf max. 7/255 an Einzelpixeln (Mittel 0,00). **Entscheidung Nathan (11.12.2026): noch in v0.1** – `render.set_background` ruft `cyclorama.update_tag()`, `render.persistent_data = true` (Konfig) gilt für jeden Job, der nichts anderes sagt (finaler Render, Stapel, Kontaktabzug); abschaltbar per Nutzer-Konfig. Gemessen bei 50 % mit 500 Samples (finale Qualität), alle 32 Bilder: 922-00003 358,6 s → 288,4 s, 931-00026 357,5 s → 249,9 s (≈ 20–30 % schneller – bei voller Qualität überwiegt das Rendern selbst), Bilder gleich bis auf max. 2/255 bzw. 4/255 an Einzelpixeln (Mittel 0,00). Geprüft: Stapel mit zwei Projekten in einem Prozess (931 → 922, 10 %) mit/ohne – je 64 Bilder, max. 4/255, Mittel 0,00 (kein „Erben“ zwischen Dateien). Test: Transparent → Grey → Transparent mit persistenten Daten, Grey überall deckend.
- Unsere Pipeline reproduziert die Projektdateien: Produkt-Helligkeit unseres Renderings vs. Re-Rendering von Nathans Datei 0,399/0,402 (931) und 0,119/0,120 (922). Unterschied 922: Glare im Projekt Stärke 0,5/Größe 0,5 statt 0,1/0,3 in der Vorlage (hellerer Lichthof).
- **Transparent mit Bodenschatten (v0.3, 22.12.2026):** eigener Hintergrund `Transparent_Shadow`, **zusätzlich** zu Transparent und **nicht in der Draufsicht** (dort läge der Schatten als große dunkle Fläche hinter dem Produkt; beides Nathan). `project.views` liefert die Paare aus Kamera und Hintergrund. In `render.set_background`:
  - Cyclorama als Shadow Catcher (`is_shadow_catcher`) mit deckendem Material (Index 0).
  - Cyclorama nur für die Kamera sichtbar (`visible_diffuse/glossy/transmission = False`): Sonst hellt das Streulicht das Produkt auf (Front 0,54 → 0,70 bei Grey, 0,92 bei Bright). So weicht das Produkt im Mittel nur 0,002 von Transparent ab.
  - „Objekt-Spot“ mit Blocker-Collection = Hintergrund wie beim Turntable (§17): Sonst liegt ein großer dunkler Fleck hinter dem Produkt (Alpha bis 0,7), vermutlich der Grund für Nathans früheren Versuch.
  - `fade_edges` (`edge_fade`): Alpha läuft zum Bildrand auf 0 aus, sonst sieht man bei seitlichem Schatten (ISO, Seite) eine Kante (Alpha bis 0,23). Das Produkt liegt immer weiter innen.
- **Stapel-Rendering (Entscheidungen Nathan, 11.12.2026):**
  - **Auswahl:** Knopf „Stapel rendern …“ (eigener Kasten „Stapel“ im Panel) öffnet einen Dialog mit **allen Projektdateien** unter `paths.rendering_root`: `<Kategorie>/<Projektordner>/<blend_file>`, genau zwei Ebenen tief, Name passend zu `naming.blend_file` mit den Mustern für Artikelnummer und Revision (`project.find_projects`). Liste mit Häkchen und Suchfeld (UIList-Namensfilter, immer offen), rechts die Zahl der schon vorhandenen Bilder nach dem aktuellen Namensschema („12/32“, `project.image_count`). Nichts ist vorausgewählt.
  - **Auch alte, von Hand gebaute Projekte** dürfen in den Stapel: Artikelnummer und Revision kommen aus dem **Dateinamen**, nicht aus der Szenen-Property. Stand 11.12.2026: 10 Projektdateien mit Namensschema, nur eine davon (931-00006 Z-99) mit dem Tool angelegt. Erprobt: 922-00003 und 921-00023 (von Hand) rendern mit `render_all` fehlerfrei (je 32 Bilder). Sie rendern aber deutlich langsamer (2 %, 4 Samples: 105 s bzw. 112 s statt 14 s), vermutlich wegen ihrer schweren Szenen: ≈ 3 s Synchronisation pro Bild. Ihre Bilder in `Medien-Output` werden ersetzt, mit unserer Nachbelichtung statt Photoshop. Alte Bilder mit anderem Namensschema bleiben liegen und zählen nicht mit.
  - **Ein zweiter Blender für den ganzen Stapel:** `blender -b` ohne Datei, `job.main` öffnet die Projekte nacheinander (`wm.open_mainfile`, Dateien werden nie gespeichert) und ruft pro Projekt GPU-Setup, Overrides und `render_all` auf. Ein fehlerhaftes Projekt wird protokolliert (`project error: …`), der Stapel läuft weiter. Ein Prozess pro Projekt wäre robuster gegen Abstürze, kostet aber mehr Code; Fortsetzen geht mit „Vorhandene Medien überspringen“ (`overwrite = false`). Seit v0.3 zwei Häkchen: „Bilder rendern“ (`images`) und „Turntables rendern“ (`turntables`), pro Projekt erst die Bilder, dann der Turntable.
  - **Protokoll** `render.batch_log_file` im Nutzerordner der Extension (bei Tests im Temp-Ordner, `job.batch_folder`): `pid: …`, je Projekt `project [i/n] <datei>` und die `[i/n]`-Zeilen von `render_all`, am Ende `done: n projects, k images, f failed`. Die erste Zeile `pid:` schreibt jetzt jeder Job. `job.read_progress` liest daraus Projekt i von n, Dateiname und Fehlerzahl. Die Bildzählung beginnt pro Projekt bei 0, der Balken im Panel läuft über den ganzen Stapel.
  - **Offenes Projekt:** Ist es im Stapel, wird es vorher gespeichert (wie beim Einzel-Render). Während des Stapels sind **Kontaktabzug** und Vorbereitung erlaubt, „Alle Bilder rendern“ und ein zweiter Stapel nicht. Umgekehrt kann während eines Einzel-Renders kein Stapel starten.
  - **Blender schließen – wählbar beim Start** (Häkchen „Nach dem Schließen von Blender weiterrendern“, Standard aus): Ist das Häkchen aus, beendet ein `atexit`-Handler den Stapel beim Schließen. Mit Blender mit Oberfläche erprobt (`wm.quit_blender` → `atexit` läuft, zweiter Prozess beendet). Ist es an, rendert der Stapel weiter: Ein mit `subprocess.Popen` gestarteter Prozess überlebt das Ende des startenden Blender (erprobt). Beim nächsten Start liest das Panel das Protokoll, prüft die `pid` (Windows: `OpenProcess`/`GetExitCodeProcess` per `ctypes`, `job.process_alive`) und zeigt den laufenden Stapel wieder mit Fortschritt und Abbrechen. Abbrechen geht per `os.kill(pid, SIGTERM)` = `TerminateProcess`. Ein beendeter Stapel wird nach dem Neustart als letztes Ergebnis angezeigt („Stapel fertig: 3 von 3 Projekten“), ein unvollständiges Protokoll ohne laufenden Prozess als „abgebrochen“.
- **Bildformat pro Projekt (Entscheidungen Nathan, 18.12.2026):** Kasten „Bildformat“ im Panel unter den Dreh-Knöpfen: Seitenverhältnis als Knöpfe (`output.formats`: 16:9, 1:1; weitere als Block in der Konfig, nur Quer- oder Quadratformat – die Rahmung lehnt Hochformat ab) und **lange Kante in Pixel** (`output.long_edge_min/max`); die Höhe rechnet das Tool aus (4000 → 4000×2250 bzw. 4000×4000).
  - **Gespeichert wird nur die Render-Auflösung der Szene** – beide Felder sind „virtuelle“ Szenen-Properties (`get`/`set`, `ui/output_format.py`), es gibt keinen zweiten Speicherort. Kontaktabzug, „Alle Bilder rendern“ und Stapel nehmen das Format der jeweiligen Projektdatei. `core/render.py`: `find_format` (Verhältnis ± 0,005, weil z. B. 3000×1688 gerundet ist), `format_size`, `set_format`, `format_suffix`.
  - **Formatwechsel rahmt alle Kameras neu** (`pipeline.reframe`, ≈ 0,01 s; die Verschiebungen hängen vom Seitenverhältnis ab), die lange Kante nicht. Strg+Z nimmt Auflösung und Rahmung zusammen zurück. Probelauf 931/922 in 1:1: Hohlkehle füllt das Bild, Unterkante bei 9 %, keine Kanten sichtbar.
  - Der Stapel-Dialog zählt vorhandene Bilder, ohne die Projektdatei zu öffnen → das Format kommt aus dem Sidecar (`sidecar.format_suffix`, ohne Sidecar 16:9).
- **Sidecar (D13; Entscheidungen Nathan, 18.12.2026; umgesetzt 21.12.2026, `core/sidecar.py`):**
  - **Datei** `naming.sidecar_file` = `<Artikelnummer>_<Revision>.json` neben der Projektdatei, lesbares JSON: `version`, Projektdaten (`article`, `revision`, `short_name`), `resolution` [B, H], sobald es ein Produkt gibt `orientation` (3×3) und `materials` {Teil: {Slot als Text: Preset oder "" = Originalfarbe}}.
  - **Geschrieben bei jedem Speichern** (`bpy.app.handlers.save_post`, `@persistent`, Argumente in 5.2: `(filepath, None)`), aber nur für Projekte, die das Tool angelegt hat (`project.read_info` ≠ None). In alten, von Hand gebauten Projekten bedeutet die Drehung des Wurzel-Empties etwas anderes → kein Sidecar, keine Übernahme. v0.1-Projekte bekommen ihn beim nächsten Speichern.
  - **Ausrichtung = absolute Drehung des Wurzel-Empties** (`matrix_world.to_3x3().normalized()`, Größe herausgerechnet). Der Importer legt Z + 90° in den Wurzel-Empty, die Dreh-Knöpfe drehen ihn weiter, die Teile darunter bleiben ungedreht (erprobt) → eine Matrix beschreibt alles, auch für v0.1-Projekte.
  - **Material: nur die Wahl von Hand**, nicht die Regel-Ergebnisse – so wirken verbesserte Regeln auch bei alten Artikeln. `materials.assign` merkt sie als Custom Property `dis_render_choice` am Objekt ("" = Originalfarbe, weil das importierte Material in der nächsten Revision anders heißen kann); `materials.choices` sammelt sie, `apply_choices` setzt sie wieder (Teil oder Slot nicht mehr da / Preset unbekannt → übersprungen). Übernommene Wahl gilt wieder als „von Hand“ und wandert so weiter.
  - **Übernahme automatisch** bei „Neues Projekt …“: `find_previous` sucht die neueste Revision des Artikels mit lesbarem Sidecar (auch dieselbe Revision – vor `create_project` gelesen, weil Ersetzen sofort speichert); kaputte Dateien werden übersprungen. `sidecar.apply` nach `prepare_product`: Auflösung, Drehung (`Matrix.LocRotScale`, Ort und Größe der neuen Revision bleiben), neu rahmen, Materialwahl. Meldung z. B. „von B-01 übernommen: Format 4000 × 4000, Drehung, 1 Materialien“; die Zahl der zu prüfenden Teile kommt danach aus `materials.to_check` (übernommene Wahl ist schon geprüft).
  - Test des Gesamtablaufs (`test_ui`): 931 als B-01 anlegen, Z 90° drehen, ein Teil auf Copper Dark, 1:1, speichern → C-01 übernimmt alles und schreibt seinen eigenen Sidecar.

## 11. Blender-5.2-API-Fallstricke (mit bpy 5.2.3 verifiziert)

- Geometry-Nodes-Modifier-Eingänge: **`mod.properties.inputs.Socket_2.value`** (lesen/schreiben). Das alte `mod["Socket_2"]` wirft „this type doesn't support IDProperties“. Für Robustheit Helper mit Fallback schreiben.
- Compositor: `scene.compositing_node_group` (statt `scene.node_tree`); `Scene.use_nodes`/`Material.use_nodes` sind deprecated (Entfernung in 6.0).
- `.blend` sind zstd-komprimiert; Header `BLENDER17-01v0500`/`v0502`.
- Datenblöcke ohne Nutzer (z. B. ersetzte Materialien) werden beim Speichern **nicht** mitgeschrieben – nach dem Neuladen sind sie weg. Behalten nur mit `use_fake_user = True` (verifiziert 20.11.2026).
- Neue Materialien haben automatisch einen Node Tree mit Principled BSDF; `Material.use_nodes` ist deprecated (Entfernung in 6.0).
- Auch `blender -b` hat `context.window_manager.windows` (mit einem Fenster) – „ohne Oberfläche?“ daher mit **`bpy.app.background`** prüfen, nicht über die Fensterliste (verifiziert 04.12.2026).
- Text in ein Bild schreiben geht ohne Zusatzbibliothek: `imbuf.load` → `with blf.bind_imbuf(0, buf): blf.draw_buffer(…)` → `imbuf.write`, auch headless (verifiziert 04.12.2026).
- Blender 5.2 nutzt **Python 3.13**. `pip install bpy==5.2.3` (Python 3.13, venv) funktioniert für schnelle Tests ohne Blender-GUI (CPU-Cycles; OptiX dort nicht verfügbar).
- **Persistent Data und Modifier:** Cycles mit `render.use_persistent_data` merkt es, wenn ein Modifier **hinzugefügt oder entfernt** wird, aber **nicht**, wenn bei einem vorhandenen nur `show_render` umgeschaltet wird – das Bild bleibt dann ungeschnitten (verifiziert 21.12.2026, §16). Gleiches Muster wie beim Hintergrundwechsel (§10).
- `--factory-startup` lädt keine Nutzer-Extensions → für Import-Tests den STEP Importer explizit aktivieren: `addon_utils.enable("bl_ext.blender_org.step_importer", default_set=True)` (verifiziert; `default_set=True` ist nötig, §15). Das Repo der Extension wird auch mit `--factory-startup` gefunden.

## 12. Repository

**Struktur** (Repo-Ordner heißt `dis-batch-render`; angelegt am 20.11.2026: Manifest, `core/config.py`, `core/importer.py`, `ui/panel.py` (Statusanzeige), `defaults.toml`, `tests/`; `assets/` und `wheels/` folgen mit Inhalt):
```
dis-batch-render/
├─ .claude/                    # CLAUDE.md (Projektregeln für Claude Code), settings.json (Deny-Regeln)
├─ docs/DESIGN.md
├─ dis_render/                 # Blender-Extension
│  ├─ blender_manifest.toml
│  ├─ __init__.py              # register/unregister
│  ├─ core/                    # bpy-Logik ohne UI
│  │  ├─ config.py  catalog.py  project.py  importer.py
│  │  ├─ placement.py  materials.py  render.py  sidecar.py  cut.py
│  ├─ ui/                      # Panels, Operatoren (Assistent)
│  ├─ config/defaults.toml
│  ├─ assets/                  # DIS_Materialbibliothek.blend (389 KiB, ohne Texturen; ausgeliefert mit der Extension)
│  └─ wheels/                  # openpyxl, et_xmlfile
├─ tools/                      # Analyse-/Bauskripte (build_material_library.py, contact_sheet.py …)
└─ tests/                      # unittest, läuft in Blender: tests/run_tests.py
```
**Tests:** Auf dem Entwicklungs-PC gibt es kein separates Python → alle Tests laufen mit Blenders Python (`blender -b --factory-startup --python-exit-code 1 --python tests/run_tests.py`). Tests mit lokalen Daten (Vorlage, STEP) werden übersprungen, wenn die Dateien fehlen; Pfade per Umgebungsvariable `DIS_TEST_*` (`tests/fixtures.py`).
**Konfiguration:** `defaults.toml` (Repo) ← `config.toml` im Nutzerverzeichnis der Extension (pro Rechner, z. B. Katalogpfad) ← Datei aus `$DIS_RENDER_CONFIG`. Tabellen werden schlüsselweise gemischt, Listen ersetzt.
**Nicht ins Repo:** STEP/PDF/glTF, Renderings, Bildsequenzen, Poliigon-Texturen, `.blend1`, Katalog-Excel (interne Daten → Pfad per Konfig). Test-Fixtures per Umgebungsvariable/Konfig auf lokale Pfade.
**Verteilung:** Extension-Zip (`blender --command extension build`), Installation per Drag & Drop/„Install from Disk“.
**GitHub:** privates Repo, von Nathan anzulegen (Firmen- oder eigenes Konto).

## 13. Offene Punkte / zu verifizieren

1. ~~STEP Importer: Operator-ID, Optionen, Hintergrundmodus, Modulname, Cascadio~~ → erledigt, §15. ~~Standard-Ausrichtung mit weiteren Projekten bestätigen~~ → Praxistest 11.12.2026: produktabhängig, Dreh-Knöpfe; ~~Drehung pro Artikel im Sidecar~~ → erledigt 21.12.2026 (§10 „Sidecar“).
2. ~~Materialbibliothek: Entscheidung A/B~~ → A (§8).
3. Kalibrierung: Schlankheits-Schwellen, `w_max`, Draufsicht-Regel – am besten mit einem breiten Produkt (z. B. Slit System, Type M) testen.
4. ~~Shadow Catcher für Transparent~~ → v0.3 (§10).
5. ~~Pfad zum Produktkatalog~~ → §9 (Original auf Y:, Leserecht beantragt; Kopie unter `D:\Marketing`). (Blender-Pfad gefunden: `D:\blender-5.2.3-windows-x64\blender-5.2.3-windows-x64\blender.exe`, portable Installation; unter `C:\Program Files` liegt nur 4.5.)
6. Vorlage aufräumen (optional): doppelter/leerer Track-To. (Test Monkey bleibt in der Vorlage, das Tool löscht ihn im Projekt.)

## 14. Analyse-Rohdaten

### Ränder in bestehenden transparenten Renderings (4000×2250)

| Produkt | Kamera | links % | rechts % | oben % | unten % | Breite % | Höhe % |
|---|---|---|---|---|---|---|---|
| 922-S7-09-00003_B-01 | Front | 36,4 | 36,4 | 43,0 | 8,8 | 27,1 | 48,2 |
| | Front_Left | 37,2 | 37,9 | 43,0 | 8,8 | 24,9 | 48,2 |
| | Front_Right | 37,9 | 37,2 | 43,0 | 8,8 | 24,9 | 48,2 |
| | Front_Top | 36,6 | 36,6 | 43,0 | 11,3 | 26,7 | 45,7 |
| | ISO_Left | 38,0 | 38,0 | 34,4 | 9,0 | 24,0 | 56,6 |
| | ISO_Right | 38,0 | 38,0 | 34,4 | 9,0 | 24,0 | 56,6 |
| | Side | 45,9 | 45,9 | 45,2 | 6,5 | 8,2 | 48,2 |
| | Top | 32,3 | 32,3 | 40,8 | 40,8 | 35,4 | 18,3 |
| 922-S7-09-00011_A-01 | Front | 35,2 | 35,2 | 38,6 | 8,8 | 29,6 | 52,6 |
| | Front_Top | 35,4 | 35,3 | 38,6 | 11,0 | 29,3 | 50,3 |
| | ISO | 36,6 | 36,6 | 37,7 | 8,5 | 26,8 | 53,8 |
| | Side | 43,1 | 43,1 | 38,6 | 8,8 | 13,8 | 52,6 |
| | Top | 34,5 | 34,5 | 37,5 | 37,5 | 30,9 | 25,0 |
| 931-S7-09-00020_A-01 | Front | 39,1 | 39,1 | 37,8 | 8,7 | 21,8 | 53,5 |
| | Front_Top | 39,3 | 39,3 | 36,3 | 10,7 | 21,4 | 53,0 |
| | ISO | 40,5 | 40,5 | 36,5 | 17,2 | 19,0 | 46,2 |
| | Side | 39,1 | 39,1 | 37,8 | 8,1 | 21,8 | 54,0 |
| | Top | 38,6 | 38,6 | 29,7 | 29,7 | 22,8 | 40,6 |
| 931-S7-09-00026_B-01 | ISO_Left/Right | 37,5 | 37,8 | 44,8 | 10,4 | 24,7 | 44,7 |

### Kameraanpassungen in Beispielprojekten
- 922-S7-09-00003_B-01: Produkt-Root-Empty Scale 1,75 (Produkt 0,42 × 0,12 × 0,42 m); ISO Ortho 1,3 + Shift Y −0,04; Draufsicht Ortho 1,2, Z = 3,0; Hintergrund-Index gespeichert 3.
- 931-S7-09-00026_B-01-new: Produkt 0,36 × 0,42 × 0,39 m; `Target Cameras` Z 0,05 → 0,015; zusätzlich versteckte „Cut“-Objekte (Schnittansicht).

### Werkzeuge
Die Skripte in `tools/` reproduzieren diese Analysen (Vorlage inspizieren, STEP-Farben auslesen, Zuordnung vergleichen, Ränder messen, STEP-Import untersuchen, Import-Ausrichtung bestimmen, Kontaktabzug mit Randvergleich: `contact_sheet.py`, läuft komplett in Blender – im Gegensatz zu `measure_margins.py` ohne Pillow; Praxistest über alle STEP-Dateien: `field_test.py`).

## 15. STEP Importer (verifiziert 20.11.2026)

**Installation:** STEP Importer **1.2.1** (Clonephaze) unter `%APPDATA%\Blender Foundation\Blender\5.2\extensions\blender_org\step_importer`, Modul **`bl_ext.blender_org.step_importer`**, `blender_version_min` 5.1. Bringt das Wheel `cascadio-0.0.18rc8+clonephaze` (cp312-abi3 → läuft unter Python 3.13) mit; Blender installiert es nach `extensions\.local\lib\python3.13\site-packages`, danach ist `import cascadio` auch direkt möglich (Fallback D4). In Nathans Blender aktiviert. Zusätzlich installiert, aber deaktiviert: SimLab STEP Importer (`simlab_import_scene.step`) – kein Konflikt.

**Aufruf** (Wrapper: `dis_render/core/importer.py`, Untersuchung: `tools/probe_step_import.py`):
```python
bpy.ops.import_scene.step("EXEC_DEFAULT", filepath=..., up_axis="Z", ...)
```
Mit `EXEC_DEFAULT` läuft `invoke()` nicht → die Standardwerte aus den Add-on-Einstellungen werden *nicht* übernommen, nur die übergebenen Werte bzw. die Operator-Defaults. Gibt nur `{'FINISHED'}`/`{'CANCELLED'}` zurück → neue Objekte per Mengendifferenz von `bpy.data.objects` ermitteln.

| Operator-Option | Default | Bedeutung / Tool-Wert |
|---|---|---|
| `up_axis` | `Y` | `X/Y/Z/MINUS_*`; **Tool: `Z`** (siehe „Ausrichtung“) |
| `rotation_deg` | `"0"` | Enum-**String** `-90/0/90/180`, Drehung um Z danach; **Tool: `"90"`** (siehe „Ausrichtung“) |
| `scale` | 1,0 | Geometrie kommt bereits in Metern |
| `placement` / `origin_offset` | `ORIGIN` / `KEEP` | `CENTERXY`, `CENTERXYZ`, `BOTTOM` möglich; Tool normiert selbst (§6) → `KEEP` |
| `merge_objects` | False | bleibt aus (Materialien pro Teil) |
| `use_assembly_collections` | False | bleibt aus (s. u.) |
| `skip_*` (10 Filter) | axes, sketches, lines, hatches = True | löschen Objekte per **Namenspräfix** (`line`, `arc`, `axis`, `cut`, `site` …) → im Tool alle aus, damit kein echtes Teil verschwindet |

**Tesselierung & Co. sind Add-on-Einstellungen, keine Operator-Optionen:** `tol_linear`, `tol_angular`, `tol_relative` (`tol_preset` steuert nur die UI), `import_materials`, `shade_smooth`, `cleanup_topology` (+ `ct_*`), `show_progress` liest der Importer aus `context.preferences.addons[MODUL].preferences`. Das Tool setzt sie aus `[importer.preferences]` nur für die Dauer des Imports und stellt danach Nathans Werte wieder her (per Test geprüft). Nathans aktuelle Werte = Grundlage der bisherigen Renderings: 0,01 / 0,5 rad / relativ, Materialien an, Smooth an, Cleanup aus. Achtung: Preset „Balanced“ setzt beim Anklicken 0,01 / **0,25** – die gespeicherten 0,5 sind der Feld-Default → im Tool explizite Werte statt Preset.

**Hintergrundmodus:** funktioniert, auch mit `--factory-startup` (Fortschrittsbalken wird bei `bpy.app.background` übersprungen). Voraussetzung: Die Extension steht in `preferences.addons` → `addon_utils.enable(MODUL, default_set=True)`. Mit `default_set=False` lädt das Modul, hat aber keinen Eintrag in `preferences.addons`; der Importer liest dort seine Einstellungen und bricht ohne ihn ab (`utils.get_addon_preferences`).

**Ergebnis in der Szene:**
- Objekte landen in der **aktiven Collection** → vor dem Import `OBJEKT` aktiv setzen (Wrapper macht das und stellt die vorherige wieder her).
- Ein **Root-Empty**, benannt nach der Baugruppe (z. B. „931-S7-09-00026 - Faraday Cup, 30mm“), alle Teile direkt darunter. Die Baugruppen-Hierarchie kommt in beiden Testdateien **flach** an; `use_assembly_collections=True` erzeugt nur eine Unter-Collection für das Root-Empty → bringt nichts. Der Wrapper legt ein Root-Empty an, falls ein STEP mehrere Wurzeln liefert.
- Teilenamen = SolidWorks-Produktnamen (`NodeNameFormat.PRODUCT_OR_INSTANCE`), z. B. „ISO 4762 - M2 x 14 - A4-70_default“, auch gedoppelt „ISO 2009 - M2 x 8 - A4-70_ISO 2009 - M2 x 8 - A4-70“; Mehrfachteile mit `.001` ….
- Das Root-Empty hat `rotation_mode = 'QUATERNION'` (vom glTF-Import) → Änderungen an `rotation_euler` wirken **nicht**. Drehen über `root.matrix_world = Matrix.Rotation(…) @ root.matrix_world` oder `rotation_quaternion` – wichtig für die Dreh-Knöpfe (D14). Danach erneut normalisieren (`placement.normalize` ist idempotent, verifiziert 20.11.2026).
- Custom Properties pro Mesh: `step_source_file` (Pfad) und `step_node_path` (Name ohne `.001`) → stabiler Teile-Schlüssel für Sidecar und Materialregeln.
- Materialien `mat_0` … (eins pro STEP-Farbe, Base Color im Principled BSDF; Metallic/Roughness vom glTF-Default 1/1 auf 0/0,5 korrigiert). 931: 9 Materialien, 922: 1 (SolidWorks-Blaugrau).
- Maßstab Meter, **keine UV-Maps** (bestätigt §8).
- **Glättung:** `shade_smooth` macht *alle* Flächen weich, ohne Winkelgrenze, und setzt keine scharfen Kanten (Attribut `sharp_face` vorhanden, `sharp_edge` fehlt) → ebene Flächen wirken an Kanten verbeult (gesehen im ersten Projekt aus dem Panel, 04.12.2026). Der Importer bietet keine Winkel-Option. Nathans 931-Projekte haben dieselbe Tessellierung, aber `sharp_edge` auf allen Teilen: scharf ab **30°** (Blender-Standard „Shade Smooth by Angle“) – nachgeprüft: `mesh.set_sharp_from_angle(30°)` auf den frischen Import ergibt Kante für Kante dieselben scharfen Kanten (45 561/45 561). → Nach dem Import auf jedes Mesh `set_sharp_from_angle` mit `importer.sharp_edge_angle` (Konfig, 30°) anwenden; Datenblock-Methode, braucht keinen Kontext.
- Es wird nur ein temporäres GLB geschrieben und gelöscht; nichts landet neben der STEP-Datei.
- Dauer (BALANCED-Werte oben): 931 (2 MB STEP) 0,9 s, 48 k Dreiecke · 922 (29 MB) 6,4 s, 257 k Dreiecke.

**Ausrichtung:** Der Importer-Default `up_axis = Y` passt **nicht** zu Nathans Projekten. `tools/detect_up_axis.py` importiert das STEP mit allen Achsen und vergleicht mit dem fertigen Projekt:
- 931-S7-09-00026 (mit demselben Importer erstellt): **`Z` + Drehung 90°** reproduziert alle 12 eindeutig benannten Teile exakt (Lageabstand 0,0000); mit `Y` 0 von 12. Gegenprobe mit `rotation_deg = "90"` im Importer: `Z` ohne Zusatzdrehung 12/12 → `"90"` = +90° um Z (`"-90"` ergibt dieselben Maße, aber gespiegelte X/Y-Bereiche). Der Importer dreht die Teile, das Root-Empty bleibt unrotiert.
- 922-S7-09-00003 (älterer Import, andere Namen, ohne Stempel): Die Hochachse ist egal (Y/Z/−Y/−Z gleich gut, symmetrisch um die dünne Achse), die Drehung um Z **nicht**: Im Projekt liegt die dünne Seite in Y (breite Seite zur Frontkamera, Side-Rendering nur 8 % breit), der Import mit `"0"` legt sie in X (0,07 × 0,24 × 0,24 m → Frontkamera sähe die Kante). Mit `"90"` passt es.
- Nachgemessen 20.11.2026 (sichtbare Meshes in `OBJEKT`): 931 0,356 × 0,416 × 0,391 m, 922 0,424 × 0,123 × 0,424 m; Unterkante jeweils exakt auf dem Boden (−0,3125).
→ Default **`up_axis = "Z"`, `rotation_deg = "90"`** (passt zu beiden Beispielprojekten). Welche Seite nach vorn zeigt, bleibt pro Produkt prüfbar (Kontaktabzug + Dreh-Knöpfe, D14). `tests/test_importer.py` prüft die Lage über Bounds statt Maße, damit auch ein falsches Vorzeichen auffällt.

**Praxistest 11.12.2026 (`tools/field_test.py`, alle 28 STEP-Dateien unter `D:\Marketing`):** Import, Rahmung, Materialien und Rendern laufen bei **allen 28 ohne Fehler** (19–733 Teile, Import 1–31 s, Produkt 0,09–1,2 m). Ränder (aus Transparent gemessen) überall im Soll: Unterkante 7,5–10,5 %, Breite ≤ 61 %, mittig, nichts angeschnitten. Aussehen (Grey) passt zu Nathans Bildern aus dem neuen Studio; sehr helle flache Oberseiten in der Draufsicht sind auch bei Nathan so. Transparent-Belichtung automatisch +3,2 … +5,9 EV.
- **Ausrichtung ist produktabhängig** – Z + 90° passt nicht überall. Gleich wie Nathans Projekt: 921-00001/2/11/24/25, 922-00001/2/3, 931-00026, 934-00001, 913. **Anders:** 922-00011 (Z 180° – Rückseite vorn, von vorn fast gleich; Lageabstand 0,0055), 922-00004 (L500, liegt quer – `detect_up_axis`: Z −90°, Geometrie exakt), 933-00016 (Z +90°, Lageabstand 0,014), 931-00020 (steht bei Nathan aufrecht, Hochachse X), 921-00023 (Draufsicht 180° gedreht), 943-00012 und die Slit-Systeme 932-00101/102 (Strahlachse nicht zur Kamera). Die Lage hängt davon ab, wie das Produkt in SolidWorks konstruiert wurde → **keine Import-Einstellung passt für alle**. v0.1: Kontaktabzug ansehen, Dreh-Knöpfe. Seit 21.12.2026 merkt der Sidecar die Drehung pro Projekt, eine neue Revision übernimmt sie (D13, §10 „Sidecar“).
- Materialien: STEP-Dateien ohne Farbe (933-00016 u. a.) → Fallback + Prüfliste wie geplant (Magnet bei Nathan blau). Test Bench RGA (kein Katalogprodukt): 34 unsichere Teile. ECRIS-Grundplatte war im alten Studio holzfarben (Poliigon-Holz), jetzt Stahl.

**Praxistest 21.12.2026 (Release v0.1.1: Bildformat, Sidecar, deutsche Meldungen):** wieder alle 28 ohne Fehler; Teile, Materialverteilung, unsichere Teile, Transparent-Belichtung und Rahmungsprüfung **identisch** mit dem Lauf vom 11.12.2026, keine Auffälligkeiten. 298 Tests grün, Extension validiert, Zip 905 KB.

**Praxistest 21.12.2026 (Release v0.2):** alle 28 ohne Fehler; Teile, Materialien, unsichere Teile, Transparent-Belichtung und Rahmung **identisch** mit v0.1.1. Neu pro Produkt ein Halbschnitt links (`tools/field_test.py`, Grey + Transparent von ISO links, `overview_cut.png`; seither mit Persistent Data wie in jedem Job). Erster Lauf: Kasten-Fehler bei 7 Produkten (§16) → Solver-Kette; zweiter Lauf: alle 28 Schnitte sauber, keine Teile ganz geblieben, Schnittbilder 0–10 s je 2 Bilder bei 10 %. 330 Tests grün, Extension validiert.

**Praxistest 22.12.2026 (Release v0.3):** alle 28 ohne Fehler; Teile, Materialien, unsichere Teile, Transparent-Belichtung und Rahmung **identisch** mit v0.2. Neu pro Produkt (`tools/field_test.py`, vier Produkte gleichzeitig, zusammen ≈ 3 min): `Transparent_Shadow` in 7 Kameras (196 Bilder: Produkt im Mittel höchstens 0,015 anders als ohne Schatten – bei 16 Samples samt Rauschen –, Bildrand immer frei, stärkster Schatten überall ≥ 0,28 Alpha) und vier Turntable-Winkel (höchstens 80 % breit, 75 % hoch, nichts angeschnitten); `overview_shadow.png`, `overview_turntable.png`. 372 Tests grün, Extension validiert, Zip 920 KB in leerem Blender-Profil installiert und eine Turntable-Vorschau gerendert.

## 16. Schnittansichten (v0.2, 21.12.2026)

**Wie Nathan sie bisher gebaut hat** (`tools`-Probe auf drei Projekten): Produkt als versteckte Hierarchie „<Root> Cut“ dupliziert, Boolean **angewendet** (keine Modifier mehr in den Dateien).
- 931-00026: Teile zu einem Mesh vereint, Würfel 0,5 m „Cut Object“ bei (0,25; 0; 0,0995) → rechte Seite oberhalb etwa halber Höhe weg (Viertelschnitt, Ordner `Cut_Top_Right`), Kamera ISO rechts.
- 921: ein Mesh, Halbschnitt an der Ebene x = 0 (x < 0 weg), Kamera ISO links.
- 922-00011: 90 Einzel-Meshes geschnitten, Kamera „ISO“.
- Schnittflächen tragen das Teilematerial; Rahmung wie die normale Ansicht.

**Entscheidungen (Nathan, 21.12.2026):**
- Form **Halb oder Viertel, pro Projekt** im Panel (Kasten „Schnitt“: Kein / Halb / Viertel, Seite links / rechts / vorn, Kamera); im Sidecar gemerkt, neue Revisionen übernehmen ihn.
- Seiten von der Frontkamera aus gesehen (`cut.sides`, Achse [x, y]). Hinten fehlt absichtlich: keine eingeschaltete Kamera sieht eine Schnittfläche auf der Rückseite.
- **Eine Kamera pro Projekt** × alle Hintergründe = 4 Bilder; Vorschlag je Seite (links/vorn → ISO links, rechts → ISO rechts), änderbar.
- **Alle Teile** werden geschnitten, auch Schrauben und Stecker.
- Dateien in **`Medien-Output/Cut/`**, Name wie die normalen Bilder plus `_Cut` vor dem Format-Zusatz: `922-S7-09-00003_B-01_Grey_ISO_Left_Cut.png`, bei 1:1 `…_Cut_1x1.png` (`naming.cut_file`).
- Gerendert mit **„Alle Bilder rendern“** und im **Stapel** (am Ende, nach den normalen Bildern), zusätzlich Knopf **„Schnitt rendern“** nur für die Schnittbilder (`cut_only` im Job).
- **Kontaktabzug:** zusätzliche Kachel „<Kamera> Cut“ (Grey) am Ende.
- Schnittflächen behalten das Material des Teils (`material_mode = "INDEX"`); Rahmung wie ohne Schnitt.

**Umsetzung (`core/cut.py`):**
- Einstellung als Szenen-Property `dis_render_cut` = `{"shape", "side", "camera"}`.
- `box` berechnet den weggenommenen Kasten aus der Hülle des Produkts: über das Produkt hinaus um die größte Abmessung, auf der weggenommenen Seite bis zur Mitte; beim Viertel zusätzlich nur oberhalb der halben Höhe. Die Ebene liegt um `cut.offset` = 0,1 mm in der weggenommenen Seite – viele Teile haben genau in der Mitte eine Symmetriefläche, deckungsgleiche Flächen machen den Boolean unzuverlässig.
- `apply`: ein Würfel „DIS Cut“ (bmesh, in der Szenen-Collection, **nicht** in `OBJEKT`; `hide_render`, im Viewport ausgeblendet, Anzeige als Kasten) und ein Boolean-Modifier `DIFFERENCE` „DIS Cut“ pro Mesh in `OBJEKT`.
- **Solver-Kette pro Teil** (`cut.solvers`, nach dem Praxistest 21.12.2026): EXACT → EXACT „hole tolerant“ → MANIFOLD → FLOAT, bis der Schnitt des Teils **sauber** ist (`_clean`: das Teil ist nicht größer als vorher – Wegnehmen fügt nie etwas hinzu – und kein Eckpunkt liegt mehr im Kasten). Schafft es keiner, bleibt das Teil ganz (Modifier weg, Name im Render-Log `cut: … parts left whole`) – lieber ungeschnitten als falsch.
- `remove` entfernt Modifier, Objekt und Mesh-Datenblock. **Der Schnitt existiert nur, solange er gezeigt oder gerendert wird** – wegen der Persistent-Data-Falle (§11) wird er hinzugefügt und entfernt, nie nur ein-/ausgeschaltet. Gespeichert wird nur die Einstellung.
- `suspended` (Context Manager): `pipeline.reframe` misst ohne Schnitt (Platzierung misst das ausgewertete Mesh) und baut ihn danach mit neuem Kasten wieder auf – so passt er auch nach „Produkt drehen“.
- `render_all`: entfernt einen im Viewport gezeigten Schnitt, rendert die normalen Bilder, fügt den Schnitt vor dem ersten Schnittbild **einmal** hinzu, entfernt ihn im `finally`. Die Transparent-Belichtung wird weiter an der Frontansicht ohne Schnitt gemessen.

**Messungen (Boolean-Probe 21.12.2026, je Teil ein Modifier, Ebene durch die Mitte):**
- STEP-Meshes sind fast immer geschlossen: 0/27 (931), 0/148 (922, 921), 3/733 (913) nicht-manifold.
- Auswertung EXACT / MANIFOLD: 931 0,1 / 0,1 s · 922, 921 0,9–1,0 / 0,1 s · 913 (733 Teile) 3,3 / 0,3 s. Render 913 bei 25 %: 5,7 s / 2,5 s. Bilder gleich, Teilezahl weicht um 1–2 ab (deckungsgleiche Flächen an der Mitte).
- Erste Wahl daher EXACT (Blender-Standard). **Aber:** Einige Zukaufteile sind in der STEP-Datei **nicht geschlossen** (Linear-/Drehdurchführungen CF63/CF40, SHV-Durchführungen, Schrittmotor, Turbopumpe). Daran klassifiziert EXACT innen/außen falsch und behält den Schneidekasten – im Praxistest füllte bei **7 von 28 Produkten** ein riesiger dunkler Kasten das Schnittbild (922-00011, 931-00009/-00011/-00015, 932-00101, 943-00012, Test Bench). Kein einzelner Solver schafft alle: „hole tolerant“ repariert die Durchführungen, lässt aber z. B. das 6-Wege-Kreuz der Test Bench ungeschnitten; MANIFOLD schneidet das Kreuz, lässt aber die SHV-Durchführungen von 922-00011 stehen. → Solver-Kette pro Teil (oben): über alle 28 Produkte **kein Teil übrig**; 99 % der Teile schafft EXACT, der Rest verteilt sich auf hole tolerant (11 Teile) und MANIFOLD (13). Mehrkosten gering (913: 3,5 statt 3,3 s).
- 931 Viertel rechts und 921 Halb links sehen aus wie Nathans Renderings. Flache Produkte wie 922-00003 (Scheibe, Achse zur Kamera): „vorn“ lässt nur eine dünne Hälfte stehen – dort links/rechts wählen.

## 17. Turntables (v0.3, 22.12.2026)

**Wie Nathan sie bisher gebaut hat** (Probe an 15 Projekten, 23 Sequenzen, 22 Videos):
- Wurzel-Empty mit zwei Rotations-Keyframes (0° und 360° um Z, Bézier mit Standard-Handles) → **weich angefahren und abgebremst**, in der Mitte 1,8° pro Bild. 300 PNGs, 1080 × 1080 (20 Sequenzen) oder 1920 × 1080 (EBIS, ECRIS, 933-00016), 60 fps.
- Video: die 300 Bilder **vorwärts und danach rückwärts** (an zwei Videos Bild für Bild geprüft) = 600 Bilder, 10 s, H.264, 10–21 Mbit/s (12–26 MB); Ausnahme Type M mit 14 s. Bei vier Produkten zusätzlich „-komprimiert“: 30 fps, 1,6–2 Mbit/s, 2–3,5 MB.
- Produkt **mittig** im Bild (nicht auf der 9-%-Linie), Höhe meist 70–85 % des Bildes (nach Augenmaß).

**Entscheidungen (Nathan, 22.12.2026):**
- Bewegung wie bisher: weich vor und zurück, 10 s.
- **Ein Hintergrund pro Projekt**, voreingestellt Bright; weitere danach einzeln. Transparent fehlt (MP4 hat keinen Alphakanal).
- **Kamera pro Projekt** wählbar, voreingestellt Hauptkamera (`Front_Top`).
- **Bildformat pro Projekt** wählbar (16:9 / 1:1), unabhängig vom Format der Bilder, voreingestellt **16:9**.
- **Zwei MP4s** aus denselben Bildern: volle Qualität (60 fps, 20 Mbit/s) und `_compressed` (30 fps, 1,6 Mbit/s).

**Annahmen (Claude, änderbar):**
- Eigener Knopf „Turntable rendern“, nicht Teil von „Alle Bilder rendern“; im Stapel per Häkchen (Nathan, 22.12.2026). 922-00003 mit 500 Samples: ≈ 14,5 s pro Bild bei 1920 × 1080 (rund 70 min), ≈ 8 s bei 1080 × 1080 (rund 40 min).
- Draufsicht nicht wählbar (dreht sich dort nur in der Bildebene). Ohne Schnitt.
- Namen: `Medien-Output/922-S7-09-00003_B-01_Bright_Front_Top_Rotation.mp4`, dazu `…_Rotation_compressed.mp4`; Bilder in `Render/Bright_Front_Top/0001.png` …, bei 1:1 mit `_1x1` (`…_Rotation_1x1.mp4`, `Bright_Front_Top_1x1/`) (`naming.turntable_file`, `sequence_folder`, `sequence_file`) – so überschreibt ein zweiter Hintergrund den ersten nicht.

**Umsetzung (`core/turntable.py`):**
- `angle`: 360° · t²(3 − 2t) – dieselbe Kurve wie Nathans Keyframes (Test vergleicht mit Blender).
- `swept_points`: der Raum, den das Produkt während der Umdrehung braucht. Für jede von 500 Höhenschichten zählt nur der größte Abstand zur Drehachse, als Ring aus 72 Punkten; ≈ 0,02 s statt aller Eckpunkte bei jedem Winkel. Rahmung damit über `placement.frame_top_view` (mittig), höchstens 80 % breit und 75 % hoch; gemessen an Transparent-Bildern: 12,6–87,4 % der Bildhöhe, genau wie berechnet.
- **Hintergrund-Spot:** „Hintergrundbeleuchtung Objekt-Spot“ steht bei (0; 0; 0), also **im Produkt**. Je nach Winkel verdeckt das Produkt ihn unterschiedlich stark: 931-00015 auf Blue schwankte von 0,46 bis 0,66 (sRGB) – das Video hätte geflackert. Während des Turntables ist die Blocker-Collection dieses Lichts deshalb nur der Hintergrund (Light Linking; `spot_through` im Hintergrund-Eintrag, gesetzt von `render.set_background`), danach wieder wie in der Vorlage. Helligkeit jetzt konstant (± 0,001); die Schatten auf dem Boden kommen von anderen Lichtern und bleiben. Bei Einzelbildern unverändert.
- `encode`: Hilfsszene mit einem Image-Strip im Sequencer, Bilder vorwärts + rückwärts (bei 30 fps jedes zweite), View Transform „Standard“ → Farben wie in den PNGs (Abweichung ≈ 0,002). `alpha_mode = "PREMUL"`: der äußerste Pixelrand der Renderings hat Alpha 0,8–0,97 und ergäbe sonst eine dunkle Kante. ECRIS-Sequenz (1920 × 1080, 300 Bilder): 26 s / 12 s, 24,1 MB / 2,0 MB – wie Nathans Videos.
- `render_sequence` stellt Drehung, Kamera, Auflösung, Spot und Light Linking im `finally` zurück.
- **Vorschau** (`render_preview`): 8 gleichmäßige Winkel mit 450 px kurzer Kante und Vorschau-Samples als `…_Rotation_Preview.png` im Projektordner, öffnet sich wie der Kontaktabzug. 922-00003: ≈ 15 s.
- **Fortsetzen** (`first_missing`, `_state`): `unfinished.txt` im Sequenzordner enthält einen Fingerabdruck (Einstellungen, `[turntable]`, Samples, pro Teil Name, Punktzahl, Lage, Materialnamen) und verschwindet am Ende. Passt er, geht es beim letzten Bild weiter (es könnte halb geschrieben sein), sonst von vorn. Bilder, die älter als die Datei sind, zählen nicht. Nicht im Fingerabdruck: geänderte Lichter, Kameras oder Materialwerte.
- **Geprüft (22.12.2026)**, 922-00003, 16:9, Bright, 500 Samples, alle 300 Bilder: Helligkeit an acht Stellen des Hintergrunds schwankt um höchstens 0,0011 (sRGB), keine Sprünge in der Bewegung. Videos 10,0 s, 600 Bilder bei 60 fps (23,5 MB) und 300 bei 30 fps (1,9 MB), Reihenfolge an je 8 Stellen richtig, Abweichung zu den PNGs ≤ 0,0033. Dauer 92 min, nebenher liefen Tests auf derselben GPU.
