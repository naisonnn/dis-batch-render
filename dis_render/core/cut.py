"""Cut views (docs/DESIGN.md §16): a box cuts every part of the product with a Boolean
modifier - a half cut takes away one side of a plane through the product's centre, a
quarter cut only the upper half of that side. The cut exists only while it is shown or
rendered: added and removed again, because Cycles with persistent data does not notice
a modifier that is merely switched on (DESIGN §16)."""

# === imports ===
import contextlib
import numpy as np

import bmesh
import bpy
from mathutils import Vector

from . import placement

KEY = "dis_render_cut"      # scene property: {"shape": ..., "side": ..., "camera": ...}
SHAPES = ("half", "quarter")


# === the cut set for the open project ===
def read(scene: bpy.types.Scene) -> dict | None:
    """{"shape": "half" or "quarter", "side": name in cfg["cut"]["sides"], "camera":
    camera suffix}, or None if the project has no cut."""
    data = scene.get(KEY)
    return data.to_dict() if data else None


def store(scene: bpy.types.Scene, settings: dict | None) -> None:
    """Remember the cut in the project file (None: no cut)."""
    if settings is None:
        scene.pop(KEY, None)
    else:
        scene[KEY] = settings


def side(cut_cfg: dict, name: str) -> dict:
    """The entry of cfg["cut"]["sides"] with this name."""
    for entry in cut_cfg["sides"]:
        if entry["name"] == name:
            return entry
    raise ValueError(f"Unbekannte Schnittseite „{name}“")


def settings_for(cut_cfg: dict, shape: str, side_name: str, camera: str = "") -> dict:
    """Checked settings; without a camera the one configured for the side."""
    if shape not in SHAPES:
        raise ValueError(f"Unbekannte Schnittform „{shape}“")
    entry = side(cut_cfg, side_name)
    return {"shape": shape, "side": side_name, "camera": camera or entry["camera"]}


# === the box that is cut away ===
def box(lo, hi, shape: str, axis, offset: float) -> tuple[Vector, Vector]:
    """(min, max) corner of the box taken away from a product with the world bounds
    lo..hi: the side `axis` ([x, y], each -1, 0 or 1) of the plane through the centre,
    moved by `offset` into that side (no faces exactly on the plane); for a quarter only
    the upper half of that side. The box reaches well beyond the product."""
    lo, hi = Vector(lo), Vector(hi)
    centre = (lo + hi) / 2
    margin = Vector([max(hi - lo)] * 3)
    a, b = lo - margin, hi + margin
    for i, direction in enumerate(axis):
        if direction < 0:
            b[i] = centre[i] - offset
        elif direction > 0:
            a[i] = centre[i] + offset
    if shape == "quarter":
        a.z = centre.z + offset
    return a, b


# === show the cut: one cutter box, one Boolean modifier per part ===
def _product_meshes(cfg: dict) -> list[bpy.types.Object]:
    collection = bpy.data.collections[cfg["template"]["product_collection"]]
    return [o for o in collection.all_objects if o.type == "MESH"]


def _clean(points: np.ndarray, before: np.ndarray, a: Vector, b: Vector) -> bool:
    """True if a cut part is as a cut must be: not bigger than before (taking away
    never adds anything) and no vertex left inside the box a..b."""
    if not len(points):                     # the whole part was in the box
        return True
    if ((points.min(axis=0) < before.min(axis=0) - 1e-4).any()
            or (points.max(axis=0) > before.max(axis=0) + 1e-4).any()):
        return False
    inside = ((points > np.array(a) + 1e-3) & (points < np.array(b) - 1e-3)).all(axis=1)
    return not inside.any()


def apply(cfg: dict, settings: dict) -> list[str]:
    """Cut every part of the product as `settings` say; per part the solvers of
    cfg["cut"]["solvers"] are tried until its cut is clean. Returns the names of the
    parts no solver could cut cleanly - they stay whole."""
    cut_cfg = cfg["cut"]
    remove(cfg)                             # measure the whole product
    meshes = _product_meshes(cfg)
    depsgraph = bpy.context.evaluated_depsgraph_get()
    before = {obj.name: placement.world_vertices(obj, depsgraph) for obj in meshes}
    lo, hi = placement.world_bounds(meshes)
    a, b = box(lo, hi, settings["shape"], side(cut_cfg, settings["side"])["axis"],
               cut_cfg["offset"])
    mesh = bpy.data.meshes.new(cut_cfg["cutter_object"])
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)     # 1 m cube around the origin
    bm.to_mesh(mesh)
    bm.free()
    cutter = bpy.data.objects.new(cut_cfg["cutter_object"], mesh)
    bpy.context.scene.collection.objects.link(cutter)
    cutter.location, cutter.scale = (a + b) / 2, b - a
    cutter.hide_render = True               # cuts, but is never seen itself
    cutter.display_type = "BOUNDS"
    cutter.hide_set(True)
    for obj in meshes:
        mod = obj.modifiers.new(cut_cfg["modifier"], "BOOLEAN")
        mod.operation, mod.operand_type, mod.object = "DIFFERENCE", "OBJECT", cutter
        mod.material_mode = "INDEX"         # cut faces: the part's own material
    todo = meshes
    for solver, hole_tolerant in cut_cfg["solvers"]:
        for obj in todo:
            mod = obj.modifiers[cut_cfg["modifier"]]
            mod.solver, mod.use_hole_tolerant = solver, hole_tolerant
        depsgraph.update()                  # evaluate the parts with this solver
        todo = [obj for obj in todo if not _clean(
            placement.world_vertices(obj, depsgraph), before[obj.name], a, b)]
        if not todo:
            break
    for obj in todo:                        # rather whole than wrong
        obj.modifiers.remove(obj.modifiers[cut_cfg["modifier"]])
    return [obj.name for obj in todo]


# === take the cut away again ===
def remove(cfg: dict) -> bool:
    """Remove the modifiers and the cutter; True if the cut was shown."""
    cut_cfg = cfg["cut"]
    shown = False
    for obj in bpy.data.objects:
        mod = obj.modifiers.get(cut_cfg["modifier"]) if obj.type == "MESH" else None
        if mod is not None:
            obj.modifiers.remove(mod)
            shown = True
    cutter = bpy.data.objects.get(cut_cfg["cutter_object"])
    if cutter is not None:
        mesh = cutter.data
        bpy.data.objects.remove(cutter)
        bpy.data.meshes.remove(mesh)
        shown = True
    return shown


def is_shown(cfg: dict) -> bool:
    return cfg["cut"]["cutter_object"] in bpy.data.objects


# === framing and normalising measure the whole product ===
@contextlib.contextmanager
def suspended(cfg: dict):
    """Without the cut inside the with block; shown again afterwards (with a new box for
    the product as it is then) if it was shown before."""
    shown = remove(cfg)
    try:
        yield
    finally:
        settings = read(bpy.context.scene)
        if shown and settings:
            apply(cfg, settings)