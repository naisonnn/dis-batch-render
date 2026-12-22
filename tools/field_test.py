"""Field test: run the real product pipeline over every STEP file under the marketing
folder and collect what a person would check by eye - nothing is written into the
project folders (template opened, never saved; results go to <out_dir>).

Driver (normal Python or Blender's Python; one background Blender per file, --jobs at a time):
    python tools/field_test.py <out_dir> [--root D:/Marketing] [--only <text>]
           [--percent 10] [--samples 16] [--timeout 1200] [--jobs 4]
Worker (started by the driver):
    blender -b --factory-startup --python tools/field_test.py -- --worker <file.step> <dir> ...

Per file <out_dir>/<name>/:
    renders/           Grey, Transparent, Transparent_Shadow of every enabled camera (small); renders/Cut/:
                       the same for a half cut on the left (CUT, DESIGN §16)
    contact_sheet.png  Grey, all cameras + the cut view (+ existing Front_Top, if any)
    turntable.png      TURN_IMAGES angles of the turntable (v0.3)
    <name>.blend       the prepared scene, to open the odd cases
    result.json        parts, times, scale, materials, exposure, framing shares, margins
<out_dir>/summary.md   one table over all files, deviations marked
<out_dir>/overview_<n>.png  per product: Front_Top, ISO_Left, Top new | Front_Top existing
<out_dir>/overview_cut.png  the cut view of every product
<out_dir>/overview_shadow.png  Transparent_Shadow on white, SHADOW_CAMERAS of every product
<out_dir>/overview_turntable.png  the turntable angles of every product
"""
import argparse
import glob
import json
import os
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
BLENDER = "D:/blender-5.2.3-windows-x64/blender-5.2.3-windows-x64/blender.exe"
ARTICLE = re.compile(r"\d{3}-S7-\d{2}-\d{5}")
REVISION = re.compile(r"(?<=[-_ ])([A-Z]-\d{2})(?=\b)")
OVERVIEW_CAMERAS = ("Front_Top", "ISO_Left", "Top")
ROWS_PER_PAGE = 7
CUT = ("half", "left")              # cut set on every product (v0.2): shape, side
SHADOW_CAMERAS = ("Front_Top", "ISO_Right")
TURN_IMAGES = 4
PRODUCT_CHANGE_MAX = 0.03           # mean difference of the product with and without shadow (noise ~0.01)
SHADOW_MIN = 0.1                    # strongest alpha of the shadow, else flagged
CUT_CHANGE_MIN = 0.5                # % of the image that the cut must change, else flagged


def parse_args(argv):
    p = argparse.ArgumentParser()
    p.add_argument("--worker", action="store_true")
    p.add_argument("--root", default="D:/Marketing")
    p.add_argument("--only", default="")
    p.add_argument("--percent", type=int, default=10)
    p.add_argument("--samples", type=int, default=16)
    p.add_argument("--timeout", type=int, default=1200)
    p.add_argument("--jobs", type=int, default=4)
    p.add_argument("paths", nargs="+")
    return p.parse_args(argv)


def name_of(step: Path) -> str:
    """Article (+ revision) from the file name, else the first words of it."""
    article, revision = ARTICLE.search(step.stem), REVISION.search(step.stem)
    if article is None:
        return re.sub(r"[^A-Za-z0-9-]+", "_", step.stem)[:30].strip("_")
    return article.group(0) + (f"_{revision.group(1)}" if revision else "")


def find_steps(root: Path) -> list[Path]:
    """All STEP files up to four levels deep, duplicates (same name and size) once."""
    seen, steps = set(), []
    for path in sorted(root.glob("**/*")):
        if (path.suffix.lower() not in (".step", ".stp") or "dis-batch-render" in path.parts
                or len(path.relative_to(root).parts) > 4):
            continue
        key = (path.name.lower(), path.stat().st_size)
        if key not in seen:
            seen.add(key)
            steps.append(path)
    return steps


def reference_render(step: Path) -> str | None:
    """An existing render of the project the STEP file belongs to: Grey before other
    backgrounds, Front_Top before ISO_Left before anything else; no cut views."""
    for folder in (step.parent.parent, step.parent):
        hits = [h for h in sorted(glob.glob(str(folder / "Medien-Output" / "*.png")))
                if "cut" not in Path(h).name.lower()]
        for camera in ("_Front_Top", "_ISO_Left", ""):
            for background in ("_Grey", ""):
                found = [h for h in hits if background in Path(h).stem and Path(h).stem.endswith(camera)]
                if found:
                    return found[0]
    return None


# ---------------------------------------------------------------- driver
def driver(args):
    out_dir = Path(args.paths[0]).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    steps = [s for s in find_steps(Path(args.root)) if args.only.lower() in str(s).lower()]
    print(f"{len(steps)} STEP files", flush=True)

    def run(job):
        i, step = job
        name = name_of(step)
        target = out_dir / name
        if (target / "result.json").is_file():
            print(f"[{i}/{len(steps)}] {name}: done before, skipped", flush=True)
            return
        target.mkdir(exist_ok=True)
        start = time.perf_counter()
        cmd = [BLENDER, "-b", "--factory-startup", "--python-exit-code", "1",
               "--python", str(Path(__file__).resolve()), "--", "--worker", str(step), str(target),
               "--percent", str(args.percent), "--samples", str(args.samples)]
        with open(target / "worker.log", "w", encoding="utf-8") as log:
            try:
                code = subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT,
                                      timeout=args.timeout).returncode
            except subprocess.TimeoutExpired:
                code = "timeout"
        if code != 0:
            (target / "result.json").write_text(json.dumps(
                {"step": str(step), "name": name, "error": f"exit {code}"}), encoding="utf-8")
        print(f"[{i}/{len(steps)}] {name}: exit {code}, {time.perf_counter() - start:.0f} s",
              flush=True)

    # the same name twice (same article in two folders): never two workers in one folder
    names = [name_of(s) for s in steps]
    first = [(i, s) for i, s in enumerate(steps, start=1) if names.index(names[i - 1]) == i - 1]
    with ThreadPoolExecutor(args.jobs) as pool:
        list(pool.map(run, first))
    for job in enumerate(steps, start=1):
        if job not in first:
            run(job)
    write_summary(out_dir)
    print("overview: run once more with Blender to draw the overview images", flush=True)


FLAGS = {"bottom": (7.5, 10.5), "width_max": 61.0}


def write_summary(out_dir: Path):
    results = [json.loads(p.read_text(encoding="utf-8"))
               for p in sorted(out_dir.glob("*/result.json"))]
    lines = ["| Produkt | Teile | Import s | größte Abm. m | Materialien | unsicher | Transp. EV | Schnitt s / % | Auffällig |",
             "|---|---|---|---|---|---|---|---|---|"]
    for r in results:
        if "error" in r:
            lines.append(f"| {r['name']} | – | – | – | – | – | – | – | **{r['error']}** |")
            continue
        notes = []
        for cam, m in r["margins"].items():
            if m is None:
                notes.append(f"{cam}: leer")
                continue
            left, right, bottom, top, width, height = m
            if cam != "Top" and not FLAGS["bottom"][0] <= bottom <= FLAGS["bottom"][1]:
                notes.append(f"{cam} unten {bottom:.1f} %")
            if width > FLAGS["width_max"]:
                notes.append(f"{cam} breit {width:.0f} %")
            if abs(left - right) > 2.0:
                notes.append(f"{cam} nicht mittig ({left:.0f}/{right:.0f})")
            if top < 1.0 or left < 1.0 or right < 1.0:
                notes.append(f"{cam} angeschnitten")
        cut = r.get("cut")
        if cut and cut["change"] < CUT_CHANGE_MIN:
            notes.append(f"Schnitt kaum sichtbar ({cut['change']} %)")
        for cam, s in r.get("shadow", {}).items():
            if s["product_change"] > PRODUCT_CHANGE_MAX:
                notes.append(f"Schatten {cam}: Produkt verändert ({s['product_change']})")
            if s["border"] > 0.004:
                notes.append(f"Schatten {cam}: Rand nicht frei ({s['border']})")
            if s["strongest"] < SHADOW_MIN:
                notes.append(f"Schatten {cam}: kaum sichtbar ({s['strongest']})")
        if r.get("turntable") and (r["turntable"][0] > 81 or r["turntable"][1] > 76):
            notes.append(f"Turntable zu groß {r['turntable']}")
        cut_text = f"{cut['seconds']:.0f} / {cut['change']:.0f}" if cut else "–"
        mats = ", ".join(f"{k} {v}" for k, v in sorted(r["materials"].items(), key=lambda kv: -kv[1])[:4])
        lines.append(f"| {r['name']} | {r['parts']} | {r['import_seconds']:.0f} | "
                     f"{r['largest_dimension']:.3f} | {mats} | {len(r['uncertain'])} | "
                     f"{r.get('exposure', '–')} | {cut_text} | {'; '.join(notes) or '–'} |")
    (out_dir / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


# ---------------------------------------------------------------- worker (inside Blender)
def alpha_margins(path):
    """left, right, bottom, top, width, height in % of the image (alpha box) or None."""
    import bpy
    import numpy as np
    img = bpy.data.images.load(path, check_existing=False)
    w, h = img.size
    px = np.empty(w * h * 4, dtype=np.float32)
    img.pixels.foreach_get(px)
    bpy.data.images.remove(img)
    alpha = px.reshape(h, w, 4)[::-1][:, :, 3]
    ys, xs = np.nonzero(alpha > 8 / 255)
    if xs.size == 0:
        return None
    x0, x1, y0, y1 = int(xs.min()), int(xs.max()), int(ys.min()), int(ys.max())
    return [round(v, 1) for v in (x0 / w * 100, (w - 1 - x1) / w * 100, (h - 1 - y1) / h * 100,
                                  y0 / h * 100, (x1 - x0 + 1) / w * 100, (y1 - y0 + 1) / h * 100)]


def alpha_change(path_a, path_b):
    """% of the pixels whose alpha differs clearly between two images of one size."""
    import bpy
    import numpy as np
    alphas = []
    for path in (path_a, path_b):
        img = bpy.data.images.load(path, check_existing=False)
        px = np.empty(img.size[0] * img.size[1] * 4, dtype=np.float32)
        img.pixels.foreach_get(px)
        bpy.data.images.remove(img)
        alphas.append(px[3::4])
    return round(float(np.mean(np.abs(alphas[0] - alphas[1]) > 0.25)) * 100, 2)


def pixels(path):
    import bpy
    import numpy as np
    img = bpy.data.images.load(path, check_existing=False)
    img.colorspace_settings.name = "Non-Color"
    w, h = img.size
    px = np.empty(w * h * 4, dtype=np.float32)
    img.pixels.foreach_get(px)
    bpy.data.images.remove(img)
    return px.reshape(h, w, 4)


def shadow_check(plain, shadow):
    """The same product, a visible shadow, nothing left at the image border."""
    import numpy as np
    a, b = pixels(plain), pixels(shadow)
    product, outside = a[..., 3] > 0.99, a[..., 3] < 0.01
    alpha = b[..., 3]
    return {"product_change": round(float(np.abs(a - b)[product][:, :3].mean()), 4),
            "strongest": round(float(alpha[outside].max()), 3),
            "border": round(float(max(alpha[0].max(), alpha[-1].max(), alpha[:, 0].max(),
                                      alpha[:, -1].max())), 4)}


def on_white(src, dst):
    import bpy
    import numpy as np
    px = pixels(src)
    px[..., :3] = px[..., :3] * px[..., 3:] + 1 - px[..., 3:]
    px[..., 3] = 1
    out = bpy.data.images.new("white", px.shape[1], px.shape[0])
    out.pixels.foreach_set(np.ascontiguousarray(px).ravel())
    out.filepath_raw, out.file_format = dst, "PNG"
    out.save()
    bpy.data.images.remove(out)


def scaled_copy(src: str, dst: str, size: tuple[int, int]):
    """Fit `src` into size (w, h) keeping its aspect ratio, on grey (other studios had
    other formats)."""
    import bpy
    import numpy as np
    img = bpy.data.images.load(src, check_existing=False)
    sw, sh = img.size
    px = np.empty(sw * sh * 4, dtype=np.float32)
    img.pixels.foreach_get(px)
    bpy.data.images.remove(img)
    px = px.reshape(sh, sw, 4)
    w, h = size
    k = min(w / sw, h / sh)
    fw, fh = max(1, int(sw * k)), max(1, int(sh * k))
    small = px[(np.arange(fh) * sh // fh)[:, None], (np.arange(fw) * sw // fw)[None, :]]
    alpha = small[:, :, 3:4]
    small = np.concatenate([small[:, :, :3] * alpha + 0.5 * (1 - alpha),
                            np.ones_like(alpha)], axis=2)
    canvas = np.full((h, w, 4), 0.3, dtype=np.float32)
    canvas[:, :, 3] = 1.0
    y0, x0 = (h - fh) // 2, (w - fw) // 2
    canvas[y0:y0 + fh, x0:x0 + fw] = small
    out = bpy.data.images.new("scaled", w, h)
    out.pixels.foreach_set(canvas.ravel())
    out.filepath_raw = dst
    out.file_format = "PNG"
    out.save()
    bpy.data.images.remove(out)


def worker(args):
    import bpy
    sys.path.insert(0, str(REPO))
    sys.path[:0] = [str(w) for w in sorted((REPO / "dis_render" / "wheels").glob("*.whl"))]
    from dis_render.core import config, contact_sheet, cut, pipeline, placement, project, render, turntable

    step, out = Path(args.paths[0]), Path(args.paths[1])
    renders = out / "renders"
    renders.mkdir(parents=True, exist_ok=True)
    cfg = config.load_config()
    everything = dict(cfg)
    cfg["backgrounds"] = [b for b in cfg["backgrounds"]
                          if b["name"] in ("Grey", "Transparent", "Transparent_Shadow")]
    log_lines = []

    def log(line):
        print(line, flush=True)
        log_lines.append(line)

    # spies: the factor and the framing shares the pipeline computes
    captured = {}
    normalize, frame_all = placement.normalize, placement.frame_all

    def spy_normalize(*a, **k):
        captured["factor"] = normalize(*a, **k)
        return captured["factor"]

    def spy_frame_all(*a, **k):
        captured["shares"] = frame_all(*a, **k)
        return captured["shares"]

    placement.normalize, placement.frame_all = spy_normalize, spy_frame_all

    bpy.ops.wm.open_mainfile(filepath=str(config.package_path(cfg["paths"]["template"])),
                             load_ui=False)
    project.remove_placeholders(cfg["template"]["placeholder_objects"])
    start = time.perf_counter()
    result = pipeline.prepare_product(cfg, step)
    prepare_seconds = time.perf_counter() - start

    collection = bpy.data.collections[cfg["template"]["product_collection"]]
    meshes = [o for o in collection.all_objects if o.type == "MESH"]
    tally = {}
    for obj in meshes:
        for slot in obj.material_slots:
            key = slot.material.name if slot.material else "(leer)"
            key = key if key in cfg["materials"]["presets"] else "Original"
            tally[key] = tally.get(key, 0) + 1
    lo, hi = placement.world_bounds(meshes)

    scene = bpy.context.scene
    log(f"device: {render.setup_device(scene, cfg['render'])}")
    scene.render.resolution_percentage = args.percent
    scene.cycles.samples = args.samples
    scene.render.use_persistent_data = True       # like every job since v0.1 (DESIGN §10, §16)
    settings = cut.settings_for(cfg["cut"], *CUT)
    cut.store(scene, settings)
    bpy.ops.wm.save_as_mainfile(filepath=str(out / f"{out.name}.blend"), copy=True)
    cut_times = []
    log_base = log

    def log(line):                                # time of the cut images from the [i/n] lines
        cut_times.append((time.perf_counter(), "_Cut" in line))
        log_base(line)

    start = time.perf_counter()
    written = render.render_all(scene, cfg, str(renders), "P", "R", log=log)
    render_seconds = time.perf_counter() - start
    stamps = [start] + [s for s, _ in cut_times]
    cut_seconds = sum(b - a for (a, (b, is_cut)) in zip(stamps, cut_times) if is_cut)
    cam = settings["camera"]
    cut_dir = renders / cfg["cut"]["folder"]
    cut_result = {"settings": settings, "seconds": round(cut_seconds, 1),
                  "change": alpha_change(str(renders / f"P_R_Transparent_{cam}.png"),
                                         str(cut_dir / f"P_R_Transparent_{cam}_Cut.png")),
                  "shown_after": cut.is_shown(cfg)}

    cameras = [c["suffix"] for c in cfg["cameras"] if c["enabled"]]
    margins = {c: alpha_margins(str(renders / f"P_R_Transparent_{c}.png")) for c in cameras}
    tiles = [(c, str(renders / f"P_R_Grey_{c}.png")) for c in cameras]
    tiles.append((f"{cam} Cut", str(cut_dir / f"P_R_Grey_{cam}_Cut.png")))
    ref = reference_render(step)
    if ref:
        w, h = scene.render.resolution_x * args.percent // 100, scene.render.resolution_y * args.percent // 100
        scaled_copy(ref, str(renders / "existing_Front_Top.png"), (w, h))
        tiles.append((f"bisher: {Path(ref).stem.split('_', 2)[-1][-24:]}",
                      str(renders / "existing_Front_Top.png")))
    contact_sheet.compose(tiles, str(out / "contact_sheet.png"))

    shadow = {c: shadow_check(str(renders / f"P_R_Transparent_{c}.png"),
                              str(renders / f"P_R_Transparent_Shadow_{c}.png"))
              for c in cameras if c != "Top"}
    for c in SHADOW_CAMERAS:
        on_white(str(renders / f"P_R_Transparent_Shadow_{c}.png"), str(renders / f"white_{c}.png"))
    everything["turntable"] = {**cfg["turntable"], "preview_images": TURN_IMAGES,
                               "preview_short_edge": 225}
    turntable.render_preview(scene, everything, str(out / "turntable.png"), log)
    size = next(re.findall(r"(\d+)%", l) for l in log_lines if l.startswith("turntable: "))

    exposure = next((l.split("exposure ")[1] for l in log_lines if "exposure" in l), None)
    (out / "result.json").write_text(json.dumps({
        "step": str(step), "name": out.name, "parts": result.parts,
        "import_seconds": result.import_seconds, "prepare_seconds": prepare_seconds,
        "render_seconds": render_seconds, "images": len(written),
        "largest_dimension": round(float(max(hi - lo)) / captured["factor"], 4),
        "factor": captured["factor"], "assigned": result.assigned,
        "materials": tally, "uncertain": result.uncertain, "exposure": exposure,
        "shares": {k: list(v) for k, v in captured["shares"].items()},
        "margins": margins, "reference": ref, "cut": cut_result,
        "shadow": shadow, "turntable": [int(v) for v in size],
    }, indent=1), encoding="utf-8")


# ---------------------------------------------------------------- overview (inside Blender)
def blank_tile(like: str, path: str):
    """A grey image of the size of `like`."""
    import bpy
    img = bpy.data.images.load(like, check_existing=False)
    w, h = img.size
    bpy.data.images.remove(img)
    blank = bpy.data.images.new("blank", w, h)
    blank.generated_color = (0.3, 0.3, 0.3, 1.0)
    blank.filepath_raw = path
    blank.file_format = "PNG"
    blank.save()
    bpy.data.images.remove(blank)


def overview(out_dir: Path):
    sys.path.insert(0, str(REPO))
    from dis_render.core import contact_sheet
    done = [p.parent for p in sorted(out_dir.glob("*/result.json"))
            if (p.parent / "contact_sheet.png").is_file()]
    for page in range(0, len(done), ROWS_PER_PAGE):
        tiles = []
        for folder in done[page:page + ROWS_PER_PAGE]:
            short = folder.name.replace("-S7-09-", "-")
            for cam in OVERVIEW_CAMERAS:
                tiles.append((f"{short} {cam}", str(folder / "renders" / f"P_R_Grey_{cam}.png")))
            existing = folder / "renders" / "existing_Front_Top.png"
            if not existing.is_file():
                existing = folder / "renders" / "blank.png"
                blank_tile(tiles[-1][1], str(existing))
            reference = json.loads((folder / "result.json").read_text(encoding="utf-8")).get("reference")
            tiles.append((f"bisher {Path(reference).stem[-20:]}" if existing.name != "blank.png"
                          else "(kein bisheriges Bild)", str(existing)))
        contact_sheet.compose(tiles, str(out_dir / f"overview_{page // ROWS_PER_PAGE + 1}.png"))
    cut_tiles = [(f"{folder.name.replace('-S7-09-', '-')} {path.stem.split('_', 3)[-1]}", str(path))
                 for folder in done for path in sorted((folder / "renders" / "Cut").glob("P_R_Grey_*.png"))]
    if cut_tiles:
        contact_sheet.compose(cut_tiles, str(out_dir / "overview_cut.png"))
    short = {folder: folder.name.replace("-S7-09-", "-") for folder in done}
    contact_sheet.compose([(f"{short[f]} {c}", str(f / "renders" / f"white_{c}.png"))
                           for f in done for c in SHADOW_CAMERAS], str(out_dir / "overview_shadow.png"), 8)
    contact_sheet.compose([(short[f], str(f / "turntable.png")) for f in done],
                          str(out_dir / "overview_turntable.png"), 2)


if __name__ == "__main__":
    in_blender = "bpy" in sys.modules or Path(sys.executable).name.lower().startswith("blender")
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    a = parse_args(argv)
    if a.worker:
        worker(a)
    elif in_blender:
        overview(Path(a.paths[0]))
    else:
        driver(a)
