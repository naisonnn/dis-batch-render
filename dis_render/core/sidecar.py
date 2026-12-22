"""Sidecar (docs/DESIGN.md D13): per project a JSON file next to the project file with
the product's orientation, the image size and the materials chosen by hand. Written
whenever a project file made by the tool is saved; a new revision of the article takes
it over, so corrections are not lost."""

# === imports ===
import json
from dataclasses import dataclass
from pathlib import Path

import bpy
from bpy.app.handlers import persistent
from mathutils import Matrix

from . import config, cut, materials, pipeline, project, render, turntable

VERSION = 1     # raise when the layout changes


# === where a project's sidecar lies ===
def path_for(cfg: dict, folder, article: str, revision: str) -> Path:
    """folder / cfg["naming"]["sidecar_file"]"""
    name = cfg["naming"]["sidecar_file"].format(article=article, revision=revision)
    return Path(folder) / name


# === the state of the open project ===
def collect(cfg: dict, scene: bpy.types.Scene) -> dict:
    """Project data, render resolution and - once there is a product - the rotation of
    its root Empty (3 x 3, without scale) and the materials chosen by hand."""
    data = {"version": VERSION, **project.read_info(scene),
            "resolution": [scene.render.resolution_x, scene.render.resolution_y]}
    settings = cut.read(scene)
    if settings:
        data["cut"] = settings
    if turntable.KEY in scene:              # changed in the panel, else the defaults
        data["turntable"] = turntable.read(scene, cfg["turntable"])

    try:
        root = pipeline.product_root(cfg)
    except (KeyError, ValueError):          # no product yet
        return data
    rotation = root.matrix_world.to_3x3().normalized()
    data["orientation"] = [[round(v, 6) + 0.0 for v in row] for row in rotation]
    data["materials"] = materials.choices(root.children_recursive)
    return data


# === read and write ===
def write(path, data: dict) -> None:
    Path(path).write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def read(path) -> dict | None:
    """The sidecar's data, or None if there is none. A broken file raises ValueError."""
    try:
        text = Path(path).read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    return json.loads(text)                 # JSONDecodeError is a ValueError


# === save handler: the sidecar follows the saved project file ===
@persistent
def on_save(filepath: str, _) -> None:
    """Registered in bpy.app.handlers.save_post. Only for project files made by the tool:
    in old projects built by hand the root Empty's rotation means something else."""
    scene = bpy.context.scene
    info = project.read_info(scene)
    if info is None:
        return
    cfg = config.get()
    folder = Path(filepath).parent
    write(path_for(cfg, folder, info["article"], info["revision"]), collect(cfg, scene))


# === the sidecar a new project takes over ===
def find_previous(cfg: dict, article: str, root=None) -> tuple[project.ProjectFile,
                                                               dict] | None:
    """(project, sidecar data) of the newest revision of this article that has a readable
    sidecar - the same revision too, so a project keeps its corrections."""
    for found in reversed(project.find_projects(cfg, root)):    # newest revision first
        if found.article != article:
            continue
        try:
            data = read(path_for(cfg, found.blend.parent, found.article, found.revision))
        except ValueError:                  # broken file: try an older revision
            continue
        if data is not None:
            return found, data
    return None


@dataclass
class Taken:
    format: bool = False                    # resolution differed from the template's
    orientation: bool = False               # product turned like before
    materials: int = 0                      # slots set as chosen by hand before
    cut: bool = False                       # cut view set like before
    turntable: bool = False                 # turntable set like before


def apply(cfg: dict, data: dict) -> Taken:
    """Take a sidecar over into the open project, right after pipeline.prepare_product:
    resolution, orientation (then frames every camera again), materials chosen by hand."""
    scene = bpy.context.scene
    taken = Taken()
    resolution = data.get("resolution")
    if resolution and resolution != [scene.render.resolution_x, scene.render.resolution_y]:
        scene.render.resolution_x, scene.render.resolution_y = resolution
        taken.format = True
    root = pipeline.product_root(cfg)
    if "orientation" in data:
        location, rotation, scale = root.matrix_world.decompose()
        wanted = Matrix(data["orientation"]).to_quaternion()
        if rotation.rotation_difference(wanted).angle > 1e-4:
            root.matrix_world = Matrix.LocRotScale(location, wanted, scale)
            taken.orientation = True
    pipeline.reframe(cfg, root)
    if data.get("cut"):
        cut.store(scene, data["cut"])
        taken.cut = True
    if data.get("turntable"):
        turntable.store(scene, data["turntable"])
        taken.turntable = True
    if data.get("materials"):
        library = materials.load_library(
            config.package_path(cfg["paths"]["material_library"]),
            cfg["materials"]["presets"])
        taken.materials = materials.apply_choices(root.children_recursive,
                                                  data["materials"], library)
    return taken


# === image format of a project without opening it (batch dialog) === 
def read_for(cfg: dict, found: project.ProjectFile) -> dict:
    """Sidecar data of a project; {} without a readable sidecar."""
    try:
        data = read(path_for(cfg, found.blend.parent, found.article, found.revision))
    except ValueError:
        data = None
    return data or {}
    

def format_suffix(cfg: dict, found: project.ProjectFile) -> str:
    """File name suffix of the project's image format from its sidecar; "" (the
    template's 16:9) without a readable one."""
    data = read_for(cfg, found)
    if "resolution" not in data:
        return ""
    return render.ratio_suffix(cfg["output"]["formats"], *data["resolution"])


def cut_camera(cfg: dict, found: project.ProjectFile) -> str:
    """Camera suffix of the project's cut views from its sidecar; "" without a cut."""
    return read_for(cfg, found).get("cut", {}).get("camera", "")