"""Import + normalise + frame a STEP file in the template, assign the preset materials
(rules + material library; --no-materials keeps the STEP colours), render every enabled camera
small and build a contact sheet next to the existing renders of the project.

Usage:
    blender -b --factory-startup --python tools/contact_sheet.py -- <file.step> <out_dir>
        [--reference <Medien-Output folder>] [--background Transparent] [--percent 10] [--samples 32]

Writes <out_dir>/<suffix>.png per camera and <out_dir>/contact_sheet.png:
four columns = two pairs (new | existing), cameras in config order, row by row.
Margins are measured from the alpha channel (render with --background Transparent) and
printed as a table – new vs. existing, in % of the image.
The reference folder defaults to <project>/Medien-Output next to <project>/Objekt-Files/<file.step>.
"""
import argparse
import glob
import os
import sys
import time

import bpy
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from dis_render.core import config, importer, materials, placement, project  # noqa: E402

GREY = 0.5     # contact sheet background behind transparent pixels
GAP = 6        # pixels between tiles


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    p = argparse.ArgumentParser()
    p.add_argument("step")
    p.add_argument("out_dir")
    p.add_argument("--reference")
    p.add_argument("--background", default="Transparent")
    p.add_argument("--percent", type=int, default=10)
    p.add_argument("--samples", type=int, default=32)
    p.add_argument("--no-materials", action="store_true", help="keep the STEP colours")
    p.add_argument("--resolution", help="image size WxH instead of the template's, e.g. 2250x2250")
    return p.parse_args(argv)


def use_gpu(scene):
    prefs = bpy.context.preferences.addons["cycles"].preferences
    for device_type in ("OPTIX", "CUDA"):
        try:
            prefs.compute_device_type = device_type
        except TypeError:
            continue
        prefs.get_devices()
        if any(d.type == device_type for d in prefs.devices):
            for d in prefs.devices:
                d.use = d.type == device_type
            scene.cycles.device = "GPU"
            return device_type
    scene.cycles.device = "CPU"
    return "CPU"


def set_background(cfg, name):
    t = cfg["template"]
    index = next(b["index"] for b in cfg["backgrounds"] if b["name"] == name)
    mod = bpy.data.objects[t["cyclorama"]].modifiers[t["background_modifier"]]
    getattr(mod.properties.inputs, t["background_socket"]).value = index


def load_rgba(path):
    """(h, w, 4) float array, row 0 = top of the image."""
    img = bpy.data.images.load(path, check_existing=False)
    w, h = img.size
    px = np.empty(w * h * 4, dtype=np.float32)
    img.pixels.foreach_get(px)
    bpy.data.images.remove(img)
    return px.reshape(h, w, 4)[::-1]


def margins(rgba, threshold=8 / 255):
    """left, right, bottom, top, width, height in % (alpha bounding box) or None."""
    h, w = rgba.shape[:2]
    ys, xs = np.nonzero(rgba[:, :, 3] > threshold)
    if xs.size == 0:
        return None
    x0, x1, y0, y1 = xs.min(), xs.max(), ys.min(), ys.max()
    return (x0 / w * 100, (w - 1 - x1) / w * 100, (h - 1 - y1) / h * 100, y0 / h * 100,
            (x1 - x0 + 1) / w * 100, (y1 - y0 + 1) / h * 100)


def tile(rgba, w, h):
    """Nearest-neighbour resize to (h, w) and composite over grey."""
    src_h, src_w = rgba.shape[:2]
    small = rgba[(np.arange(h) * src_h // h)[:, None], (np.arange(w) * src_w // w)[None, :]]
    alpha = small[:, :, 3:4]
    return small[:, :, :3] * alpha + GREY * (1 - alpha)


def save_rgb(rgb, path):
    h, w = rgb.shape[:2]
    rgba = np.concatenate([rgb, np.ones((h, w, 1), dtype=np.float32)], axis=2)[::-1]
    img = bpy.data.images.new("contact_sheet", w, h, alpha=False)
    img.pixels.foreach_set(rgba.astype(np.float32).ravel())
    img.filepath_raw = path
    img.file_format = "PNG"
    img.save()
    bpy.data.images.remove(img)


def main():
    args = parse_args()
    cfg = config.load_config()
    out_dir = os.path.abspath(args.out_dir)
    os.makedirs(out_dir, exist_ok=True)
    reference = args.reference or os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(args.step))), cfg["folders"]["output"])

    # the template is only opened, never saved – deleting the placeholder is safe here
    bpy.ops.wm.open_mainfile(filepath=str(config.package_path(cfg["paths"]["template"])), load_ui=False)
    scene = bpy.context.scene
    project.remove_placeholders(cfg["template"]["placeholder_objects"])
    objekt = bpy.data.collections[cfg["template"]["product_collection"]]
    res = importer.import_step(args.step, cfg["importer"], collection=objekt)
    if args.resolution:
        scene.render.resolution_x, scene.render.resolution_y = map(int, args.resolution.split("x"))
    floor_z = placement.floor_height(bpy.data.objects[cfg["template"]["cyclorama"]])
    factor = placement.normalize(res.root, floor_z, cfg["framing"]["target_size"])
    shares = placement.frame_all(res.root, scene, cfg["cameras"], cfg["framing"])
    print(f"imported {len(res.meshes)} meshes in {res.seconds:.1f} s, scale factor {factor:.3f}")
    if not args.no_materials:
        library = materials.load_library(config.package_path(cfg["paths"]["material_library"]),
                                         cfg["materials"]["presets"])
        proposals = materials.propose(res.objects, materials.load_rules(cfg["materials"]),
                                      cfg["materials"]["fallback"])
        changed = materials.apply(proposals, library)
        uncertain = sorted({p.part for p in proposals if p.uncertain})
        print(f"materials: {changed} of {len(proposals)} slots assigned"
              + (f", uncertain: {uncertain}" if uncertain else ""))

    set_background(cfg, args.background)
    device = use_gpu(scene)
    scene.render.resolution_percentage = args.percent
    scene.cycles.samples = args.samples
    scene.cycles.denoiser = "OPENIMAGEDENOISE"
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"

    rows = []
    for cam_cfg in [c for c in cfg["cameras"] if c["enabled"]]:
        cam = scene.objects[cam_cfg["object"]]
        scene.camera = cam
        path = os.path.join(out_dir, f"{cam_cfg['suffix']}.png")
        scene.render.filepath = path
        start = time.perf_counter()
        bpy.ops.render.render(write_still=True)
        new = load_rgba(path)
        refs = glob.glob(os.path.join(reference, f"*_{args.background}_{cam_cfg['suffix']}.png"))
        old = load_rgba(refs[0]) if refs else None
        rows.append((cam_cfg["suffix"], new, old, shares[cam.name]))
        print(f"rendered {cam_cfg['suffix']:11s} on {device} in {time.perf_counter() - start:.1f} s"
              f"{'' if refs else '  (no existing render)'}")

    th, tw = new.shape[0], new.shape[1]
    cols = 4
    n_rows = (len(rows) + 1) // 2
    sheet = np.full((n_rows * (th + GAP) + GAP, cols * (tw + GAP) + GAP, 3), 0.15, dtype=np.float32)
    print("\n| Kamera | | links | rechts | unten | oben | Breite | Höhe |")
    print("|---|---|---|---|---|---|---|---|")
    for i, (suffix, new, old, share) in enumerate(rows):
        r, c = divmod(i, 2)
        y = GAP + r * (th + GAP)
        for j, rgba in enumerate((new, old)):
            x = GAP + (2 * c + j) * (tw + GAP)
            sheet[y:y + th, x:x + tw] = tile(rgba, tw, th) if rgba is not None else 0.3
        for label, rgba in (("neu", new), ("bisher", old)):
            m = margins(rgba) if rgba is not None else None
            cells = " | ".join(f"{v:.1f}" for v in m) if m else "– | – | – | – | – | –"
            print(f"| {suffix if label == 'neu' else ''} | {label} | {cells} |")
    sheet_path = os.path.join(out_dir, "contact_sheet.png")
    save_rgb(sheet, sheet_path)
    print(f"\ncontact sheet: {sheet_path}")


main()
