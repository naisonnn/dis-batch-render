"""Turntables (docs/DESIGN.md §17): one turn of the product about the vertical axis as an
image sequence, then as MP4 forwards and backwards (loops without a jump). The product is
turned image by image, without keyframes; the project file stays as it is."""

# === imports === 
import hashlib
import json
import math
import os
import tempfile
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix

from . import contact_sheet, cut, pipeline, placement, render

KEY = "dis_render_turntable"        # scene property: {"camera", "background", "format"}


# === the turntable set for the open project ===
def read(scene: bpy.types.Scene, turntable: dict) -> dict:
    """{"camera": suffix, "background": name, "format": name}: what is stored in the
    project, else the defaults of cfg["turntable"]."""
    settings = {key: turntable[key] for key in ("camera", "background", "format")}
    stored = scene.get(KEY)
    if stored:
        settings.update(stored.to_dict())
    return settings


def store(scene: bpy.types.Scene, settings: dict) -> None:
    """Remember the turntable settings in the project file."""
    scene[KEY] = settings


def cameras(cfg: dict) -> list[dict]:
    """The cameras a turntable can use: enabled, and not the view from above"""
    return [c for c in cfg["cameras"] if c["enabled"] and not c.get("top_view")]


# === look an entry up by name ===
def _entry(entries: list, key: str, value: str, what: str) -> dict:
    for entry in entries:
        if entry[key] == value:
            return entry
    raise ValueError(f"Turntable: {what} „{value}“ gibt es nicht")


# === how far the product has turned in an image ===
def angle(image: int, images: int) -> float:
    """Angle in radians of image 1..images: starts at 0, ends at a full turn, starts
    and stops softly (same curve as two Blender keyframes with default handles)."""
    t = (image - 1) / (images - 1)          # 0..1
    return 2 * math.pi * t * t * (3 - 2 * t)


# === the space the product needs during the whole turn ===
def swept_points(points: np.ndarray, slices: int = 500, steps: int = 72) -> np.ndarray:
    """Points around everything the product passes through while it turns about the Z
    axis: cut into `slices` layers, of each only the largest radius counts, as a ring of
    `steps` points. 36,000 points instead of every vertex at every angle."""
    z = points[:, 2]
    radius = np.hypot(points[:, 0], points[:, 1])       # distance from the axis
    heights = np.linspace(z.min(), z.max(), slices)
    layer = (z - z.min()) / max(np.ptp(z), 1e-9) * (slices - 1)     # 0..slices - 1
    largest = np.zeros(slices)
    np.maximum.at(largest, layer.round().astype(int), radius)
    turn = np.linspace(0, 2 * math.pi, steps, endpoint=False)
    return np.column_stack([np.outer(largest, np.cos(turn)).ravel(),
                            np.outer(largest, np.sin(turn)).ravel(),
                            np.repeat(heights, steps)])


# === image size and framing ===
def image_size(fmt: dict, short_edge: int) -> tuple[int, int]:
    """(width, height) for an entry of cfg["output"]["formats"]; the width is even,
    H.264 needs that."""
    w, h = fmt["ratio"]
    return round(short_edge * w / h / 2) * 2, short_edge


def frame(scene: bpy.types.Scene, camera: bpy.types.Object, root: bpy.types.Object,
          turntable: dict) -> tuple[float, float]:
    """Zoom and shift the camera so the product stays in the image during the whole turn,
    centred. Returns the (width, height) share of the image it needs."""
    points = swept_points(placement.world_points([root, *root.children_recursive]))
    a, b = placement.image_plane_coords(camera, points,
                                        bpy.context.evaluated_depsgraph_get())
    aspect = scene.render.resolution_x / scene.render.resolution_y
    width, height = turntable["width_max"], turntable["height_max"]
    return placement.frame_top_view(camera, a, b, width, width, height, aspect)


# === continue an interrupted turntable ===
STATE_FILE = "unfinished.txt"   # in the sequence folder while a turntable is not finished


def _state(scene: bpy.types.Scene, cfg: dict, settings: dict) -> str:
    """Fingerprint of everything the images depend on: another one = start again."""
    root = pipeline.product_root(cfg)
    parts = [[obj.name, len(obj.data.vertices),
              [round(v, 5) for row in obj.matrix_world for v in row],
              [slot.name for slot in obj.material_slots]]
              for obj in [root, *root.children_recursive] if obj.type == "MESH"]
    data = [settings, cfg["turntable"], scene.cycles.samples, parts]
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def first_missing(folder: str, names: list[str], state: str) -> int:
    """Number of the image to start with. 1, unless the folder holds an unfinished
    turntable with the same fingerprint: then its last image, which may be only half
    written. Images older than the fingerprint belong to an earlier turntable."""
    file = Path(folder) / STATE_FILE
    if not file.is_file() or file.read_text() != state:
        Path(folder).mkdir(parents=True, exist_ok=True)
        file.write_text(state)
        return 1
    started = file.stat().st_mtime
    done = 0
    for name in names:
        image = Path(folder) / name
        if not image.is_file() or image.stat().st_mtime < started:
            break 
        done += 1
    return max(done, 1)


# === render the image sequence ===
def render_sequence(scene: bpy.types.Scene, cfg: dict, settings: dict, folder: str,
                    log=print, angles: list[float] | None = None,
                    first: int = 1) -> list[str]:
    """One turn of the product as PNGs in `folder`. Everything changed in the scene
    is put back at the end. `angles` (radians): these instead of the soft turn. Images
    before number `first` are there already. Returns the paths in order."""
    turntable, template = cfg["turntable"], cfg["template"]
    cam_cfg = _entry(cameras(cfg), "suffix", settings["camera"], "Kamera")
    background = _entry(cfg["backgrounds"], "name", settings["background"], "Hintergrund")
    background = {**background, "spot_through": True}   # steady background
    fmt = _entry(cfg["output"]["formats"], "name", settings["format"], "Bildformat")
    os.makedirs(folder, exist_ok=True)
    cut.remove(cfg)                         # a cut shown in the viewport is no turntable
    root = pipeline.product_root(cfg)
    camera = scene.objects[cam_cfg["object"]]
    spot = scene.objects[template["background_spot_target"]]
    r, data = scene.render, camera.data
    start = root.matrix_world.copy()
    saved = (scene.camera, scene.view_settings.exposure, r.resolution_x, r.resolution_y,
             r.resolution_percentage, data.lens, data.shift_x, data.shift_y,
             spot.location.x)
    written = []
    if angles is None:
        angles = [angle(i, turntable["frames"]) for i in range(1, turntable["frames"] + 1)]
    try:
        r.resolution_x, r.resolution_y = image_size(fmt, turntable["short_edge"])
        r.resolution_percentage = 100
        width, height = frame(scene, camera, root, turntable)
        log(f"turntable: {width:.0%} x {height:.0%} of the image")
        if cam_cfg.get("spot_follows", False):
            target = scene.objects[template["camera_target"]]
            spot.location.x = render.background_spot_x(camera, target, spot)
        for i, turned in enumerate(angles, start=1):
            name = cfg["naming"]["sequence_file"].format(image=i)
            path = os.path.join(folder, name)
            written.append(path)
            if i < first:
                continue
            root.matrix_world = Matrix.Rotation(turned, 4, "Z") @ start
            render.render_view(scene, camera, template, background, path)
            log(f"[{i}/{len(angles)}] {name}")
    finally:
        render.set_background(template, cfg["backgrounds"], settings["background"])
        root.matrix_world = start
        (scene.camera, scene.view_settings.exposure, r.resolution_x, r.resolution_y,
         r.resolution_percentage, data.lens, data.shift_x, data.shift_y,
         spot.location.x) = saved
    return written


# === MP4 from the image sequence ===
def encode(files: list[str], path: str, video: dict, fps: int) -> None:
    """Write the images forwards and backwards as MP4 (H.264). `fps` is the speed the
    images are made for; a video with fewer frames per second leaves images out.
    `video` is an entry of cfg["turntable"]["videos"]."""
    order = (files + files[::-1])[::fps // video["fps"]]
    first = bpy.data.images.load(files[0], check_existing=False)
    size = tuple(first.size)
    bpy.data.images.remove(first)
    scene = bpy.data.scenes.new("D.I.S Turntable")      # a scene only for the video
    try:
        strips = scene.sequence_editor_create().strips
        strip = strips.new_image("images", order[0], channel=1, frame_start=1)
        for file in order[1:]:
            strip.elements.append(os.path.basename(file))
        strip.alpha_mode = "PREMUL"     # ignore alpha: the outermost pixels are slightly
                                        # transparent and would get a dark edge
        r = scene.render
        r.resolution_x, r.resolution_y, r.resolution_percentage = *size, 100
        r.fps, r.fps_base = video["fps"], 1.0
        scene.frame_start, scene.frame_end = 1, len(order)
        scene.view_settings.view_transform = "Standard"     # colours as in the PNG
        r.image_settings.media_type = "VIDEO"
        r.image_settings.file_format = "FFMPEG"
        r.ffmpeg.format, r.ffmpeg.codec = "MPEG4", "H264"
        r.ffmpeg.constant_rate_factor = "NONE"              # bitrate instead of quality
        r.ffmpeg.video_bitrate = video["bitrate"]
        r.ffmpeg.maxrate, r.ffmpeg.buffersize = video["bitrate"] * 2, video["bitrate"] * 2
        r.filepath, r.use_file_extension = path, False      # exactly this name
        bpy.ops.render.render(animation=True, scene=scene.name)
    finally:
        bpy.data.scenes.remove(scene)


# === preview: a few angles, small, in one labelled image ===
def render_preview(scene: bpy.types.Scene, cfg: dict, path: str, log=print) -> None:
    """Contact sheet of the turntable set in the project, to check framing and background
    before the long render."""
    turntable = cfg["turntable"]
    count = turntable["preview_images"]
    small = {**cfg, "turntable": {**turntable,
                                  "short_edge": turntable["preview_short_edge"]}}
    angles = [2 * math.pi * i / count for i in range(count)]
    with tempfile.TemporaryDirectory() as tmp:
        files = render_sequence(scene, small, read(scene, turntable), tmp, log, angles)
        labels = [f"{math.degrees(a):.0f}°" for a in angles]
        contact_sheet.compose(list(zip(labels, files)), path)
    log(f"sheet: {path}")


# === sequence and videos of the open project ===
def render_turntable(scene: bpy.types.Scene, cfg: dict, project_folder: str, article: str,
                     revision: str, log=print, overwrite: bool = True) -> list[str]:
    """Render the turntable set in the project: images into the sequence folder, videos
    into the output folder. Goes on where an interrupted one stopped. `overwrite` False:
    nothing to do if it is finished already. Returns the path of the videos."""
    turntable, naming = cfg["turntable"], cfg["naming"]
    settings = read(scene, cfg["turntable"])
    fmt = _entry(cfg["output"]["formats"], "name", settings["format"], "Bildformat")
    names = {"article": article, "revision": revision, "camera": settings["camera"],
                 "background": settings["background"], "format": fmt["suffix"]}
    output = os.path.join(project_folder, cfg["folders"]["output"])
    videos = [os.path.join(output, naming["turntable_file"].format(video=v["suffix"],
                                                                   **names))
              for v in turntable["videos"]]
    folder = os.path.join(project_folder, cfg["folders"]["sequences"],
                              naming["sequence_folder"].format(**names))
    unfinished = os.path.join(folder, STATE_FILE)
    if (not overwrite and not os.path.isfile(unfinished)
        and all(os.path.isfile(v) for v in videos)):
        log("turntable: exists, skipped")
        return []
    images = [naming["sequence_file"].format(image=i)
              for i in range(1, turntable["frames"] + 1)]
    first = first_missing(folder, images, _state(scene, cfg, settings))
    if first > 1:
        log(f"turntable: continued at image {first}")
    files = render_sequence(scene, cfg, settings, folder, log, first=first)
    os.makedirs(output, exist_ok=True)
    for video, path in zip(turntable["videos"], videos):
        encode(files, path, video, cfg["turntable"]["fps"])
        log(f"video: {os.path.basename(path)}")
    os.remove(unfinished)           # finished: the next one starts anew
    return videos