"""STEP import via the STEP Importer extension (Clonephaze; cascadio → GLB → glTF importer).

Verified with STEP Importer 1.2.1 on Blender 5.2.3 (docs/DESIGN.md §15):
- Operator ``bpy.ops.import_scene.step``; works in background mode (no progress bar there).
- Tessellation, material import and shading are *add-on preferences*, not operator
  options. They are applied temporarily and restored, so the user's settings stay as they are.
- The extension must be in ``preferences.addons`` (enabled with default_set=True),
  otherwise the importer cannot find its own preferences and raises.
- New objects land in the *active* collection: one root Empty named after the assembly,
  all parts parented directly to it (the assembly hierarchy arrives flat).
- Every mesh carries ``step_source_file`` and ``step_node_path`` (name without ``.001``).
- Materials are named ``mat_0`` … with the STEP colour as Principled Base Color; no UV maps.
- Only a temporary GLB is written (and deleted); nothing is left next to the STEP file.

This is the only module that knows the extension – swap it here (D4).
"""

# === imports ===
from __future__ import annotations

import contextlib
import math
import os
import time
from dataclasses import dataclass

import addon_utils
import bpy


# === runtime error if extension is unavailable ===
class ImporterUnavailable(RuntimeError):
    """The STEP Importer extension is not installed or cannot be enabled."""


# === creating a ImportResult delivers a dataset of STEP import result (return value of import_step()) - accessible e.g. via res.meshes ===
@dataclass
class ImportResult:
    root: bpy.types.Object      # single Empty all parts hang under
    objects: list               # all new objects incl. root
    meshes: list                # new mesh objects
    seconds: float


# === checks in blender context whether the given module is active ===
def is_available(module: str) -> bool:
    """True if the extension is enabled (cheap, safe to call from UI draw code)."""
    return module in bpy.context.preferences.addons


# === is the extension on this PC, enabled or not? ===
def is_installed(module: str) -> bool:
    """Looks through all add-on folders - too slow for UI draw code."""
    return any(m.__name__ == module for m in addon_utils.modules())


# === enables STEP importer add-on if available (necessary when blender is called via CLI) ===
def ensure_enabled(module: str) -> None:
    if is_available(module):
        return
    # default_set=True adds the entry to preferences.addons, which the importer needs.
    # In the GUI this marks the extension as enabled in the user preferences.
    addon_utils.enable(module, default_set=True, persistent=False)
    if not is_available(module):
        raise ImporterUnavailable(
            f"STEP Importer ({module}) nicht gefunden. Bitte von "
            "https://extensions.blender.org/add-ons/step-importer/ installieren und "
            "aktivieren."
        )


# === apply add-on preferences temporarily ===
@contextlib.contextmanager
def _temporary_preferences(prefs, values: dict):
    # getattr/setattr access attributes by name (names come from the config)
    # get-/setattr throw errors if config contains typos
    saved = {key: getattr(prefs, key) for key in values}
    try:
        for key, value in values.items():
            setattr(prefs, key, value)
        yield   # makes function usable in a ``with`` block
    finally:    # always restore the saved values
        for key, value in saved.items():
            setattr(prefs, key, value)


# === find equivalent layer collection in view layer ===
def _find_layer_collection(layer_collection, name: str):
    if layer_collection.collection.name == name:    # every layer collection points to its collection
        return layer_collection
    for child in layer_collection.children:         # search in its children, if not found
        found = _find_layer_collection(child, name)
        if found:
            return found
    return None


# === get operator from full file descriptor ===
def _operator(idname: str):
    category, name = idname.split(".")  # "import_scene.step" -> "import_scene", "step"
    return getattr(getattr(bpy.ops, category), name)


# === build options dictionary for the operator ===
def _operator_kwargs(op, cfg: dict, filepath: str) -> dict:
    kwargs = {
        "filepath": filepath,
        "up_axis": cfg["up_axis"],
        "rotation_deg": cfg["rotation_deg"],
        "scale": cfg["scale"],
        "placement": "ORIGIN",      # placement is done by placement.py, so keep the value
        "origin_offset": "KEEP",    # normalisation is done by core.placement
        "merge_objects": cfg["merge_objects"],
        "use_assembly_collections": cfg["use_assembly_collections"],
    }
    # skip_* filters drop objects by name prefix; set all of them from one switch,
    # read from the operator so new filters in later versions are covered too.
    for prop in op.get_rna_type().properties:
        if prop.identifier.startswith("skip_"):
            kwargs[prop.identifier] = cfg["skip_construction_geometry"]
    return kwargs


# === guarantees that ImportResult.root always is an empty, having every object part hanging under it as a child (so that the whole object can be transformed via root) ===
def _ensure_single_root(new_objects: list, name: str, collection) -> bpy.types.Object:
    """Return the one parentless Empty, or create one and parent all roots to it."""
    new_set = set(new_objects)
    roots = [o for o in new_objects if o.parent not in new_set]
    if len(roots) == 1 and roots[0].type == "EMPTY":    # only one root -> is singular root target
        return roots[0]
    root = bpy.data.objects.new(name, None)             # else: create new root object
    collection.objects.link(root)                       # link to scene so that it is visible in the scene
    for obj in roots:
        world_pos = obj.matrix_world.copy()
        obj.parent = root
        obj.matrix_world = world_pos
    new_objects.append(root)
    return root


# === edges steeper than angle_deg stay sharp (like "Shade Smooth by Angle") ===
def _mark_sharp_edges(meshes: list, angle_deg: float) -> None:
    for obj in meshes:
        obj.data.set_sharp_from_angle(angle=math.radians(angle_deg))


# === imports .STEP object file into blender as a object in a collection ===
def import_step(filepath: str | os.PathLike, cfg: dict, collection=None) -> ImportResult:
    """Import a STEP file into ``collection`` (default: active collection).

    ``cfg`` is the ``[importer]`` table of the configuration.
    """
    # is .STEP file present?
    filepath = os.path.abspath(filepath)
    if not os.path.isfile(filepath):
        raise FileNotFoundError(f"STEP-Datei nicht gefunden: {filepath}")

    # activate add-on (step-importer)
    module = cfg["module"]                                      # load add-on path from config
    ensure_enabled(module)                                      # enable add-on
    prefs = bpy.context.preferences.addons[module].preferences  # add-on preferences
    op = _operator(cfg["operator"])                             # operator (returns {'FINISHED'} or {'CANCELLED'})

    # set target collection to active (because the importer puts the imported object into the active collection)
    view_layer = bpy.context.view_layer
    previous_active = view_layer.active_layer_collection
    if collection is not None:
        layer_collection = _find_layer_collection(view_layer.layer_collection, collection.name)
        if layer_collection is None:
            raise ValueError(f"Collection {collection.name!r} is not in the view layer")
        view_layer.active_layer_collection = layer_collection
    target = view_layer.active_layer_collection.collection

    # save list of already present objects, set temporary preferences -> recovers in error case
    before = set(bpy.data.objects)
    start = time.perf_counter()
    try:
        with _temporary_preferences(prefs, cfg.get("preferences", {})):
            result = op("EXEC_DEFAULT", **_operator_kwargs(op, cfg, filepath))
    finally:
        view_layer.active_layer_collection = previous_active
    seconds = time.perf_counter() - start

    # check import result
    if "FINISHED" not in result:
        raise RuntimeError(f"STEP-Import fehlgeschlagen ({result}): {filepath}")

    # check on newly added object(s)
    new_objects = [o for o in bpy.data.objects if o not in before]
    if not new_objects:
        raise RuntimeError(f"Die STEP-Datei enthält keine Teile: {filepath}")

    # get root object, pack result into a ImportResult object
    stem = os.path.splitext(os.path.basename(filepath))[0]
    root = _ensure_single_root(new_objects, stem, target)
    meshes = [o for o in new_objects if o.type == "MESH"]
    _mark_sharp_edges(meshes, cfg["sharp_edge_angle"])
    return ImportResult(root=root, objects=new_objects, meshes=meshes, seconds=seconds)