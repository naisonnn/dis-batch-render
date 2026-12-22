"""Final renders: GPU setup, background, post exposure and the render loop over cameras x
backgrounds (docs/DESIGN.md §10). Meant to run in a separate background Blender process."""

# === imports ===
import os
import tempfile

from fractions import Fraction

import bpy
import numpy as np

from . import cut, project

# === switch Cycles to one GPU backend, if this PC has such a device ===
def _enable_gpu(device_type: str) -> bool:
    """True if Cycles now renders on all devices of this type (e.g. "OPTIX", "CUDA")."""
    prefs = bpy.context.preferences.addons["cycles"].preferences
    try:
        prefs.compute_device_type = device_type
    except TypeError:                       # backend unknown to this Blender build
        return False
    prefs.get_devices()                     # refresh the device list for this backend
    if not any(d.type == device_type for d in prefs.devices):
        return False
    for d in prefs.devices:
        d.use = d.type == device_type       # only these devices, not the CPU as well
    return True


# === GPU setup: first available device type and a denoiser that works with it ===
def setup_device(scene: bpy.types.Scene, render: dict) -> str:
    """Use the first available entry of render["device_order"] and the first denoiser of
    render["denoiser_order"] that works with it. Returns the device type used."""
    device = next((t for t in render["device_order"] if t == "CPU" or _enable_gpu(t)),
                  "CPU")
    scene.cycles.device = "CPU" if device == "CPU" else "GPU"
    usable = [d for d in render["denoiser_order"] if d != "OPTIX" or device == "OPTIX"]
    scene.cycles.denoiser = usable[0]
    return device


# === background of the cyclorama (input of its Geometry Nodes modifier) ===
def set_background(template: dict, backgrounds: list, name: str) -> None:
    """Select a background by name (cfg["backgrounds"], e.g. "Grey") in the template."""
    background = next((b for b in backgrounds if b["name"] == name), None)
    if background is None:
        raise ValueError(f"Unbekannter Hintergrund „{name}“")
    cyclorama = bpy.data.objects[template["cyclorama"]]
    mod = cyclorama.modifiers[template["background_modifier"]]
    getattr(mod.properties.inputs, template["background_socket"]
            ).value = background["index"]
    # shadow: the cyclorama only catches shadows, and only the camera sees it - so the
    # product is lit exactly as in front of the transparent background
    shadow = background.get("shadow", False)
    cyclorama.is_shadow_catcher = shadow
    cyclorama.visible_diffuse = cyclorama.visible_glossy = not shadow
    cyclorama.visible_transmission = not shadow
    # the background spot stands inside the product. Its shadow would be a big dark spot,
    # and in a turntable it would flicker: there only the background blocks this light
    spot = bpy.data.objects.get(template["background_spot"])
    if spot:
        through = shadow or background.get("spot_through", False)
        spot.light_linking.blocker_collection = (cyclorama.users_collection[0] if through
                                                 else None)
    # with persistent data Cycles only re-reads objects tagged as changed - the new
    # input value alone does not tag the cyclorama (docs/DESIGN.md §10)
    cyclorama.update_tag()


# === background spot: X at which it lies straight behind the product for a camera ===
def background_spot_x(camera: bpy.types.Object, camera_target: bpy.types.Object, 
                      spot_target: bpy.types.Object) -> float:
    """Extend the line of sight camera -> camera target up to the spot target's Y and
    return the X there."""
    c = camera.matrix_world.translation
    t = camera_target.matrix_world.translation
    s = (spot_target.location.y - c.y) / (t.y - c.y)    # how far along the line of sight
    return c.x + s * (t.x - c.x)


# === sRGB transfer curve: stored image values <-> linear light ===
def _srgb_to_linear(c: np.ndarray) -> np.ndarray:
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def _linear_to_srgb(c: np.ndarray) -> np.ndarray:
    c = np.maximum(c, 0.0)          # no upper limit: _soft_clip needs values above 1
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055)


# === highlight shoulder: roll values above the knee off towards white instead of clipping ===
def _soft_clip(g: np.ndarray, knee: float) -> np.ndarray:
    """Values <= knee stay unchanged, values above approach 1 smoothly (like Photoshop's
    exposure step, measured knee 0.62, DESIGN §10). knee >= 1 means hard clipping."""
    if knee >= 1.0:
        return np.minimum(g, 1.0)
    span = 1.0 - knee
    return np.where(g <= knee, g, knee + span * (1.0 - np.exp(-(g - knee) / span)))


# === post exposure: brighten a finished render ===
def post_expose(src: str, dst: str, ev: float, knee: float = 1.0) -> None:
    """Read a 16-bit PNG render, multiply its linear light by 2**ev, roll highlights off
    above `knee` (1.0 = hard clip) and write an 8-bit PNG (measured: Grey +1.70, 
    Blue +1.65 reproduce the delivered images, DESIGN §10)."""
    image = bpy.data.images.load(src, check_existing=False)
    image.colorspace_settings.name = "Non-Color"    # stored values as they are, no conversion
    w, h = image.size
    px = np.empty(w * h * 4, dtype=np.float32)
    image.pixels.foreach_get(px)
    bpy.data.images.remove(image)                   # remove from memory -> efficient
    px = px.reshape(-1, 4)                          # one row per pixel: R, G, B, A
    rgb = _linear_to_srgb(_srgb_to_linear(px[:, :3]) * 2.0 ** ev)
    px[:, :3] = _soft_clip(rgb, knee)               # alpha untouched
    out = bpy.data.images.new("post_exposure", w, h, alpha=True)
    out.pixels.foreach_set(px.ravel())
    out.filepath_raw = dst
    out.file_format = "PNG"
    out.save()                                      # write to PNG
    bpy.data.images.remove(out)


# === shadow: fade out towards the image edges instead of being cut off ===
def fade_edges(src: str, dst: str, share: list[float]) -> None:
    """Read a PNG and let its alpha run out to 0 at the edges, over share = [part of the
    width, part of the height]. The product lies further inside (DESIGN §6)."""
    image = bpy.data.images.load(src, check_existing=False)
    image.colorspace_settings.name = "Non-Color"    # stored values as they are
    w, h = image.size
    px = np.empty(w * h * 4, dtype=np.float32)
    image.pixels.foreach_get(px)
    bpy.data.images.remove(image)
    px = px.reshape(h, w, 4)

    def ramp(size: int, part: float) -> np.ndarray:
        distance = np.minimum(np.arange(size), np.arange(size)[::-1])   # to the nearer edge
        t = np.clip(distance / (size * part), 0.0, 1.0)
        return t * t * (3 - 2 * t)                  # soft start and end

    px[:, :, 3] *= ramp(w, share[0])[None, :] * ramp(h, share[1])[:, None]
    out = bpy.data.images.new("edge_fade", w, h, alpha=True)
    out.pixels.foreach_set(px.ravel())
    out.filepath_raw = dst
    out.file_format = "PNG"
    out.save()
    bpy.data.images.remove(out)


# === mean brightness of the opaqe (product) pixels of a render result ===
def _mean_product_brightness(result: bpy.types.Image, scene: bpy.types.Scene, 
                             path: str) -> float:
    """Save the render result with the scene's colour management and average the opaque
    pixels."""
    result.save_render(filepath=path, scene=scene)
    image = bpy.data.images.load(path, check_existing=False)
    image.colorspace_settings.name = "Non-Color"
    w, h = image.size
    px = np.empty(w * h * 4, dtype=np.float32)
    image.pixels.foreach_get(px)
    bpy.data.images.remove(image)
    px = px.reshape(-1, 4)
    product = px[px[:, 3] > 0.99, :3]       # transarent background: only the product is opaque
    if len(product) == 0:
        raise ValueError("Keine Produktpixel gefunden – ist der transparente Hintergrund "
                         "gesetzt?")
    return float(product.mean())


# === automatic exposure for renders with the transparent background selected ===
def auto_exposure(scene: bpy.types.Scene, target: float, percent: int = 10, samples: int = 16,
                  steps: int = 12) -> float:
    """Blender exposure (before AgX) that brings the product's mean brightness (sRGB) to
    `target`, found on a small preview of the active camera. The scene is left unchanged."""
    settings = scene.render.image_settings
    saved = (scene.render.resolution_percentage, scene.cycles.samples, 
             scene.view_settings.exposure, settings.file_format, settings.color_mode,
             settings.color_depth)
    try:
        scene.render.resolution_percentage, scene.cycles.samples = percent, samples
        settings.file_format, settings.color_mode, settings.color_depth = "PNG", "RGBA", "8"
        bpy.ops.render.render()             # one preview render ...
        result = bpy.data.images["Render Result"]
        low, high = -2.0, 8.0
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "preview.png")
            for _ in range(steps):          # ... saved with different exposures
                scene.view_settings.exposure = (low + high) / 2
                if _mean_product_brightness(result, scene, path) < target:
                    low = scene.view_settings.exposure
                else:
                    high = scene.view_settings.exposure
        return (low + high) / 2
    finally:
        (scene.render.resolution_percentage, scene.cycles.samples,
         scene.view_settings.exposure, settings.file_format, settings.color_mode,
         settings.color_depth) = saved


# === render one camera with one background to its final PNG ===
def render_view(scene: bpy.types.Scene, camera: bpy.types.Object, template: dict,
                background: dict, path: str, exposure: float = 0.0) -> None:
    """Render `camera` with `background` (one entry of cfg["backgrounds"]) and
    write the final 8-bit PNG to `path`. `exposure` is Blender's exposure before
    AgX (the automatic value for Transparent, else 0); a background's `post_exposure`
    is applied afterwards."""
    set_background(template, [background], background["name"])
    scene.camera = camera
    scene.view_settings.exposure = exposure
    settings = scene.render.image_settings
    settings.file_format, settings.color_mode = "PNG", "RGBA"
    post = background.get("post_exposure")
    settings.color_depth = "16" if post else "8"    # 16 bit only as raw image for 
                                                    # post_expose
    bpy.ops.render.render()
    result = bpy.data.images["Render Result"]
    if post:
        with tempfile.TemporaryDirectory() as tmp:
            raw = os.path.join(tmp, "raw.png")
            result.save_render(filepath=raw, scene=scene)
            post_expose(raw, path, post, background.get("highlight_knee", 1.0))
    elif "edge_fade" in background:
        with tempfile.TemporaryDirectory() as tmp:
            raw = os.path.join(tmp, "raw.png")
            result.save_render(filepath=raw, scene=scene)
            fade_edges(raw, path, background["edge_fade"])
    else:
        result.save_render(filepath=path, scene=scene)


# === image format of the project: aspect ratio + long edge = render resolution ===
def find_format(formats: list, width: int, height: int) -> dict | None:
    """The entry of cfg["output"]["formats"] whose ratio matches width x height, or 
    None (a resolution set by hand)."""
    for fmt in formats:
        w, h = fmt["ratio"]
        if abs(width / height - w / h) < 0.005:
            return fmt
    return None


def format_size(fmt: dict, long_edge: int) -> tuple[int, int]:
    """(width, height) in pixels: the long edge is the width (landscape or square)."""
    w, h = fmt["ratio"]
    if w < h:
        raise ValueError(f"Format {fmt['name']}: Die Rahmung braucht Quer- oder "
                         "Quadratformat (Breite ≥ Höhe)")
    return long_edge, round(long_edge * h / w)


def set_format(scene: bpy.types.Scene, fmt: dict, long_edge: int) -> None:
    """Set the render resolution. Frame the cameras again afterwards
    (pipeline.reframe) - the shifts depend on the aspect ratio."""
    scene.render.resolution_x, scene.render.resolution_y = format_size(fmt, long_edge)


def format_suffix(scene: bpy.types.Scene, formats: list) -> str:
    """File name suffix of the scene's format (ratio_suffix)."""
    return ratio_suffix(formats, scene.render.resolution_x, scene.render.resolution_y)


def ratio_suffix(formats: list, x: int, y: int) -> str:
    """File name suffix of the format of an x by y image; for a resolution set by hand
    its aspect ratio, reduced and rounded to at most two digits each, e.g. 1001 x 800
    -> "_5x4"."""
    fmt = find_format(formats, x, y)
    if fmt:
        return fmt["suffix"]
    ratio = Fraction(x, y)
    max_denominator = 99
    while max_denominator > 1 and ratio.limit_denominator(max_denominator).numerator > 99:
        max_denominator -= 1            # wide formats: the numerator must fit too
    ratio = ratio.limit_denominator(max_denominator)
    return f"_{ratio.numerator}x{ratio.denominator}"


# === render every enabled camera with every background ===
def render_all(scene: bpy.types.Scene, cfg: dict, out_dir: str, article: str, 
               revision: str, overwrite: bool = True, log=print, 
               cut_only: bool = False) -> list[str]:
    """Final PNGs for all enabled cameras x backgrounds into out_dir, named after
    cfg["naming"]. Existing files are overwritten unless `overwrite=False` (then
    skipped). Transparent's exposure is found once per product at the reference 
    camera. Cameras with `spot_follows` get the background spot moved straight
    behind the product. A project with a cut (core/cut.py) gets its cut views at the
    end, in the folder cut.folder; `cut_only`: only those. Returns the paths written."""
    os.makedirs(out_dir, exist_ok=True)
    settings = cut.read(scene)
    cut.remove(cfg)                 # a cut shown in the viewport is no normal image
    jobs = [] if cut_only else [(c, b, False) for c, b in project.views(cfg)]
    if settings:
        cam_cfg = next(c for c in cfg["cameras"] if c["suffix"] == settings["camera"])
        jobs += [(cam_cfg, b, True) for b in project.backgrounds_for(cfg, cam_cfg)]
    spot = scene.objects[cfg["template"]["background_spot_target"]]
    target = scene.objects[cfg["template"]["camera_target"]]
    spot_x = spot.location.x        # position in the file, kept for all other cameras
    saved = (scene.camera, scene.view_settings.exposure)
    written = []
    suffix = format_suffix(scene, cfg["output"]["formats"])
    try:
        exposures = {}
        for b in cfg["backgrounds"]:
            if "auto_exposure" in b:
                scene.camera = scene.objects[cfg["framing"]["reference_camera"]]
                set_background(cfg["template"], cfg["backgrounds"], b["name"])
                exposures[b["name"]] = auto_exposure(scene, b["auto_exposure"])
                log(f"{b['name']}: exposure {exposures[b['name']]:+.2f} EV")
        for i, (cam_cfg, b, is_cut) in enumerate(jobs, start=1):
            if is_cut:
                name = project.cut_file_name(cfg["naming"], article, revision,
                                             b["name"], cam_cfg["suffix"], suffix)
                os.makedirs(os.path.join(out_dir, cfg["cut"]["folder"]), exist_ok=True)
                path = os.path.join(out_dir, cfg["cut"]["folder"], name)
                if not cut.is_shown(cfg):
                    whole = cut.apply(cfg, settings)
                    if whole:
                        log(f"cut: {len(whole)} parts left whole: {', '.join(whole)}")
            else:
                name = project.render_file_name(cfg["naming"], article, revision,
                                                b["name"], cam_cfg["suffix"], suffix)
                path = os.path.join(out_dir, name)
            if os.path.exists(path) and not overwrite:
                log(f"[{i}/{len(jobs)}] exists, skipped: {name}")
                continue
            camera = scene.objects[cam_cfg["object"]]
            spot.location.x = (background_spot_x(camera, target, spot)
                               if cam_cfg.get("spot_follows", False) else spot_x)
            render_view(scene, camera, cfg["template"], b, path, 
                        exposures.get(b["name"], 0.0))
            written.append(path)
            log(f"[{i}/{len(jobs)}] {name}")
    finally:
        scene.camera, scene.view_settings.exposure = saved
        spot.location.x = spot_x
        cut.remove(cfg)
    return written