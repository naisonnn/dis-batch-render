"""Probe the STEP Importer extension (Clonephaze) from a script / in background mode.

Usage:
    blender -b [--factory-startup] [<template.blend>] --python-exit-code 1 \
        --python tools/probe_step_import.py -- <file.step> [--assembly] [--up Y] [--collection OBJEKT]

Prints: extension module + version, cascadio availability, operator properties,
add-on preferences, import time, created objects/collections, dimensions, UV layers,
materials and the custom properties the importer stamps onto each mesh.
"""
import argparse
import sys
import time

import addon_utils
import bpy
from mathutils import Vector

MODULE = "bl_ext.blender_org.step_importer"


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    p = argparse.ArgumentParser()
    p.add_argument("step")
    p.add_argument("--assembly", action="store_true", help="use_assembly_collections=True")
    p.add_argument("--up", default="Y")
    p.add_argument("--collection", default=None, help="make this collection active before import")
    return p.parse_args(argv)


def find_layer_collection(layer_col, name):
    if layer_col.name == name:
        return layer_col
    for child in layer_col.children:
        found = find_layer_collection(child, name)
        if found:
            return found
    return None


def main():
    args = parse_args()

    print("== Blender", bpy.app.version_string, "| background:", bpy.app.background)
    loaded, enabled = addon_utils.check(MODULE)
    print(f"== {MODULE}: loaded={loaded} enabled={enabled}")
    if not enabled or MODULE not in bpy.context.preferences.addons:
        # default_set=True is required: the importer reads its own AddonPreferences
        # (tessellation, materials, shading) and raises if it has no entry in
        # preferences.addons. With default_set=False the module loads but has no prefs.
        addon_utils.enable(MODULE, default_set=True, persistent=False)
        print("   enabled explicitly ->", addon_utils.check(MODULE))

    mod = sys.modules[MODULE]
    info = addon_utils.module_bl_info(mod)
    print("   version:", info.get("version"), "| file:", mod.__file__)
    try:
        import cascadio
        print("== cascadio importable:", getattr(cascadio, "__version__", "?"), cascadio.__file__)
    except ImportError as e:
        print("== cascadio NOT importable:", e)

    op = bpy.ops.import_scene.step
    print("== operator import_scene.step properties:")
    for prop in op.get_rna_type().properties:
        if prop.identifier == "rna_type":
            continue
        default = getattr(prop, "default", None)
        if prop.type == "ENUM":
            default = (prop.default, [i.identifier for i in prop.enum_items])
        print(f"   {prop.identifier:28s} {prop.type:8s} {default}")

    prefs = bpy.context.preferences.addons[MODULE].preferences
    print("== add-on preferences (not operator options!):")
    for prop in prefs.bl_rna.properties:
        if prop.identifier in ("rna_type", "bl_idname"):
            continue
        print(f"   {prop.identifier:28s} = {getattr(prefs, prop.identifier)!r}")

    if args.collection:
        lc = find_layer_collection(bpy.context.view_layer.layer_collection, args.collection)
        assert lc, f"collection {args.collection!r} not found"
        bpy.context.view_layer.active_layer_collection = lc
    active_col = bpy.context.view_layer.active_layer_collection.collection
    print("== active collection before import:", active_col.name)

    objs_before = set(bpy.data.objects)
    cols_before = set(bpy.data.collections)
    mats_before = set(bpy.data.materials)

    t0 = time.perf_counter()
    result = op(
        "EXEC_DEFAULT",
        filepath=args.step,
        up_axis=args.up,
        use_assembly_collections=args.assembly,
    )
    dt = time.perf_counter() - t0
    print(f"== import result: {result} in {dt:.1f} s")

    new_objs = [o for o in bpy.data.objects if o not in objs_before]
    new_cols = [c for c in bpy.data.collections if c not in cols_before]
    new_mats = [m for m in bpy.data.materials if m not in mats_before]
    meshes = [o for o in new_objs if o.type == "MESH"]
    empties = [o for o in new_objs if o.type == "EMPTY"]
    print(f"   new objects: {len(new_objs)} (meshes {len(meshes)}, empties {len(empties)}, "
          f"other {len(new_objs) - len(meshes) - len(empties)})")
    print(f"   new collections: {len(new_cols)}; new materials: {len(new_mats)}")

    roots = [o for o in new_objs if o.parent is None or o.parent not in new_objs]
    print("   root objects:", [(o.name, o.type) for o in roots][:10])
    link_cols = {}
    for o in new_objs:
        for c in o.users_collection:
            link_cols[c.name] = link_cols.get(c.name, 0) + 1
    print("   objects per collection:", dict(sorted(link_cols.items(), key=lambda kv: -kv[1])[:10]))

    def tree(col, depth=0, limit=[25]):
        if limit[0] <= 0:
            return
        limit[0] -= 1
        print("   " + "  " * depth + f"[{col.name}] objs={len(col.objects)}")
        for ch in col.children:
            tree(ch, depth + 1)
    if new_cols:
        print("   collection tree (from active collection):")
        tree(active_col)

    # world bounding box over evaluated mesh vertices
    deps = bpy.context.evaluated_depsgraph_get()
    lo = Vector((1e9,) * 3)
    hi = Vector((-1e9,) * 3)
    for o in meshes:
        ev = o.evaluated_get(deps)
        mw = ev.matrix_world
        for v in ev.data.vertices:
            w = mw @ v.co
            lo = Vector(map(min, lo, w))
            hi = Vector(map(max, hi, w))
    if meshes:
        print("   bbox min", tuple(round(x, 4) for x in lo), "max", tuple(round(x, 4) for x in hi))
        print("   dimensions (m):", tuple(round(x, 4) for x in hi - lo))
        print("   meshes with UV layers:", sum(1 for o in meshes if o.data.uv_layers))
        for o in meshes:
            o.data.calc_loop_triangles()
        print("   total triangles:", sum(len(o.data.loop_triangles) for o in meshes))

    print("== sample meshes (name | parent | custom props | material slots):")
    for o in meshes[:12]:
        props = {k: o[k] for k in o.keys()}
        mats = [s.material.name if s.material else None for s in o.material_slots]
        print(f"   {o.name!r} | parent={o.parent.name if o.parent else None!r} | {props} | {mats}")
    print("== sample materials:")
    for m in new_mats[:8]:
        bsdf = next((n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None) if m.node_tree else None
        col = tuple(round(x, 3) for x in bsdf.inputs["Base Color"].default_value[:3]) if bsdf else None
        print(f"   {m.name!r} base={col}")


main()
