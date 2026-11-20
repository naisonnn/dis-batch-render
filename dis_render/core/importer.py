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
from __future__ import annotations

import contextlib
import os
import time
from dataclasses import dataclass

import addon_utils
import bpy


class ImporterUnavailable(RuntimeError):
    """The STEP Importer extension is not installed or cannot be enabled."""


@dataclass
class ImportResult:
    root: bpy.types.Object      # single Empty all parts hang under
    objects: list               # all new objects incl. root
    meshes: list                # new mesh objects
    seconds: float


def is_available(module: str) -> bool:
    """True if the extension is enabled (cheap, safe to call from UI draw code)."""
    return module in bpy.context.preferences.addons


def ensure_enabled(module: str) -> None:
    if is_available(module):
        return
    # default_set=True adds the entry to preferences.addons, which the importer needs.
    # In the GUI this marks the extension as enabled in the user preferences.
    addon_utils.enable(module, default_set=True, persistent=False)
    if not is_available(module):
        raise ImporterUnavailable(
            f"STEP Importer ({module}) not found. Install it from "
            "https://extensions.blender.org/add-ons/step-importer/ and enable it."
        )


@contextlib.contextmanager
def _temporary_preferences(prefs, values: dict):
    saved = {key: getattr(prefs, key) for key in values}
    try:
        for key, value in values.items():
            setattr(prefs, key, value)
        yield
    finally:
        for key, value in saved.items():
            setattr(prefs, key, value)


def _find_layer_collection(layer_collection, name: str):
    if layer_collection.collection.name == name:
        return layer_collection
    for child in layer_collection.children:
        found = _find_layer_collection(child, name)
        if found:
            return found
    return None


def _operator(idname: str):
    category, name = idname.split(".")
    return getattr(getattr(bpy.ops, category), name)


def _operator_kwargs(op, cfg: dict, filepath: str) -> dict:
    kwargs = {
        "filepath": filepath,
        "up_axis": cfg["up_axis"],
        "rotation_deg": cfg["rotation_deg"],
        "scale": cfg["scale"],
        "placement": "ORIGIN",
        "origin_offset": "KEEP",  # normalisation is done by core.placement
        "merge_objects": cfg["merge_objects"],
        "use_assembly_collections": cfg["use_assembly_collections"],
    }
    # skip_* filters drop objects by name prefix; set all of them from one switch,
    # read from the operator so new filters in later versions are covered too.
    for prop in op.get_rna_type().properties:
        if prop.identifier.startswith("skip_"):
            kwargs[prop.identifier] = cfg["skip_construction_geometry"]
    return kwargs


def _ensure_single_root(new_objects: list, name: str, collection) -> bpy.types.Object:
    """Return the one parentless Empty, or create one and parent all roots to it."""
    new_set = set(new_objects)
    roots = [o for o in new_objects if o.parent not in new_set]
    if len(roots) == 1 and roots[0].type == "EMPTY":
        return roots[0]
    root = bpy.data.objects.new(name, None)
    collection.objects.link(root)
    for obj in roots:
        world = obj.matrix_world.copy()
        obj.parent = root
        obj.matrix_world = world
    new_objects.append(root)
    return root


def import_step(filepath: str | os.PathLike, cfg: dict, collection=None) -> ImportResult:
    """Import a STEP file into ``collection`` (default: active collection).

    ``cfg`` is the ``[importer]`` table of the configuration.
    """
    filepath = os.path.abspath(filepath)
    if not os.path.isfile(filepath):
        raise FileNotFoundError(filepath)

    module = cfg["module"]
    ensure_enabled(module)
    prefs = bpy.context.preferences.addons[module].preferences
    op = _operator(cfg["operator"])

    view_layer = bpy.context.view_layer
    previous_active = view_layer.active_layer_collection
    if collection is not None:
        layer_collection = _find_layer_collection(view_layer.layer_collection, collection.name)
        if layer_collection is None:
            raise ValueError(f"Collection {collection.name!r} is not in the view layer")
        view_layer.active_layer_collection = layer_collection
    target = view_layer.active_layer_collection.collection

    before = set(bpy.data.objects)
    start = time.perf_counter()
    try:
        with _temporary_preferences(prefs, cfg.get("preferences", {})):
            result = op("EXEC_DEFAULT", **_operator_kwargs(op, cfg, filepath))
    finally:
        view_layer.active_layer_collection = previous_active
    seconds = time.perf_counter() - start

    if "FINISHED" not in result:
        raise RuntimeError(f"STEP import failed ({result}): {filepath}")

    new_objects = [o for o in bpy.data.objects if o not in before]
    if not new_objects:
        raise RuntimeError(f"STEP import created no objects: {filepath}")
    stem = os.path.splitext(os.path.basename(filepath))[0]
    root = _ensure_single_root(new_objects, stem, target)
    meshes = [o for o in new_objects if o.type == "MESH"]
    return ImportResult(root=root, objects=new_objects, meshes=meshes, seconds=seconds)
