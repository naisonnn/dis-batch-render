"""The steps for one product in the open project file (docs/DESIGN.md §6, §7):
import, normalise, frame every camera, assign the materials."""

# === imports ===
import math
from dataclasses import dataclass

import bpy
from mathutils import Matrix

from . import config, cut, importer, materials, placement


# === what prepare_product did, for the panel's message ===
@dataclass
class PrepareResult:
    root: str                   # name of the product's root Empty
    parts: int                  # imported mesh objects
    assigned: int               # material slots set to a preset
    uncertain: list[str]        # parts whose material should be checked by hand
    import_seconds: float


# === normalise the product and frame every camera ===
def reframe(cfg: dict, root: bpy.types.Object) -> None:
    """After import or any turn: largest dimension to target size, centred on the floor,
    every enabled camera framed (docs/DESIGN.md §6)."""
    template = cfg["template"]
    floor_z = placement.floor_height(bpy.data.objects[template["cyclorama"]])
    with cut.suspended(cfg):    # measure the whole product, not the cut one
        placement.normalize(root, floor_z, cfg["framing"]["target_size"])
        placement.frame_all(root, bpy.context.scene, cfg["cameras"], cfg["framing"])


# === set up the product in the open project ===
def prepare_product(cfg: dict, step_file) -> PrepareResult:
    """Import the .STEP file into the product collection of the open project, normalise it,
    frame every camera and assign the materials. Saves nothing - the caller does."""
    template = cfg["template"]
    collection = bpy.data.collections[template["product_collection"]]
    if collection.all_objects:  # if collection is not empty
        raise ValueError(f"In „{collection.name}“ liegt schon ein Produkt")

    # normalise, frame cameras, get values for PrepareResult object
    res = importer.import_step(step_file, cfg["importer"], collection=collection)
    reframe(cfg, res.root)
    library = materials.load_library(config.package_path(cfg["paths"]["material_library"]),
                                     cfg["materials"]["presets"])
    proposals = materials.propose(res.objects, materials.load_rules(cfg["materials"]),
                                  cfg["materials"]["fallback"])
    assigned = materials.apply(proposals, library)
    for obj in res.objects:             # the importer leaves every part selected
        obj.select_set(False)
    bpy.context.view_layer.objects.active = None
    uncertain = sorted({p.part for p in proposals if p.uncertain})
    return PrepareResult(root=res.root.name, parts=len(res.meshes), assigned=assigned,
                         uncertain=uncertain, import_seconds=res.seconds)


# === the product's root Empty in the open project ===
def product_root(cfg: dict) -> bpy.types.Object:
    """The one parentless object in the product collection - the root Empty all parts
    hang under. ValueError if there is no product yet or something else lies there."""
    collection = bpy.data.collections[cfg["template"]["product_collection"]]
    roots = [o for o in collection.all_objects if o.parent is None]
    if len(roots) != 1:
        raise ValueError(f"In „{collection.name}“ muss genau ein Produkt liegen, "
                         f"gefunden: {len(roots)}")
    return roots[0]


# === turn buttons (DESIGN D14): rotate in 90° steps, then set up again ===
def turn_product(cfg: dict, axis: str, degrees: float = 90.0) -> None:
    """Rotate the product about the world axis "X", "Y" or "Z", then normalise and frame
    every camera again."""
    root = product_root(cfg)
    root.matrix_world = Matrix.Rotation(math.radians(degrees), 4, axis) @ root.matrix_world
    reframe(cfg, root)