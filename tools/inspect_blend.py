"""Inspect a studio template or product project .blend (Blender 5.2).

Usage:
    blender -b <file.blend> --python tools/inspect_blend.py
    python tools/inspect_blend.py <file.blend>        # with `pip install bpy==5.2.3`

Prints render settings, collection tree, cameras (lens/ortho/shift/constraints/drivers),
light linking, background selector value, materials and images.
"""
import math
import sys

import bpy
from mathutils import Vector


def _maybe_open_file():
    args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    paths = [a for a in args if a.lower().endswith(".blend")]
    if paths and bpy.data.filepath != paths[0]:
        bpy.ops.wm.open_mainfile(filepath=paths[0], load_ui=False)


def gn_input(mod, identifier):
    """Read a Geometry Nodes modifier input (Blender 5.x API, 4.x fallback)."""
    try:
        return getattr(mod.properties.inputs, identifier).value
    except AttributeError:
        return mod[identifier]


def fmt(v, n=4):
    return tuple(round(x, n) for x in v)


def main():
    _maybe_open_file()
    D = bpy.data
    sc = bpy.context.scene
    r = sc.render
    print(f"FILE {D.filepath}  saved with {D.version}")
    print(f"engine={r.engine} camera={sc.camera.name if sc.camera else None} "
          f"res={r.resolution_x}x{r.resolution_y}@{r.resolution_percentage}% "
          f"film_transparent={r.film_transparent} frames={sc.frame_start}-{sc.frame_end}@{r.fps}")
    ims = r.image_settings
    print(f"output {ims.file_format} {ims.color_mode} {ims.color_depth}bit compression={ims.compression}")
    if r.engine == "CYCLES":
        c = sc.cycles
        print(f"cycles device={c.device} samples={c.samples} adaptive={c.use_adaptive_sampling}/{c.adaptive_threshold:.3f} "
              f"denoise={c.use_denoising} light_tree={c.use_light_tree}")
    print(f"color: {sc.view_settings.view_transform} / look {sc.view_settings.look}")
    cnt = getattr(sc, "compositing_node_group", None)
    if cnt:
        print("compositor:", " -> ".join(n.name for n in cnt.nodes))

    print("\n== Collections")

    def walk(col, d=0):
        objs = list(col.objects)
        sample = f" e.g. {[o.name for o in objs[:5]]}" if objs else ""
        print("  " * d + f"[{col.name}] {len(objs)} objs{sample}")
        for ch in col.children:
            walk(ch, d + 1)

    walk(sc.collection)

    cyc = D.objects.get("Cylorama")
    if cyc and "GeometryNodes" in cyc.modifiers:
        print("\nBackground index (Socket_2):", gn_input(cyc.modifiers["GeometryNodes"], "Socket_2"))
        dg = bpy.context.evaluated_depsgraph_get()
        me = cyc.evaluated_get(dg).to_mesh()
        print("Cyclorama floor z:", round(min((cyc.matrix_world @ v.co).z for v in me.vertices), 4))
        cyc.evaluated_get(dg).to_mesh_clear()

    print("\n== Cameras")
    for o in D.objects:
        if o.type != "CAMERA":
            continue
        cam = o.data
        cons = [(c.type, c.target.name if getattr(c, "target", None) else None) for c in o.constraints]
        drv = [(fc.data_path, fc.array_index, fc.driver.expression) for fc in (o.animation_data.drivers if o.animation_data else [])]
        print(f"{o.name:28s} {cam.type:5s} loc={fmt(o.location)} lens={cam.lens} ortho={cam.ortho_scale:.3f} "
              f"shift=({cam.shift_x:.3f},{cam.shift_y:.3f}) cons={cons}{' drivers=' + str(drv) if drv else ''}")

    print("\n== Light linking")
    for o in D.objects:
        ll = getattr(o, "light_linking", None)
        if ll and ll.receiver_collection:
            rc = ll.receiver_collection
            cols = [(rc.children[i].name, cc.light_linking.link_state) for i, cc in enumerate(rc.collection_children)]
            objs = [(rc.objects[i].name, co.light_linking.link_state) for i, co in enumerate(rc.collection_objects)]
            print(f"{o.name:36s} receivers: {cols + objs}")

    print("\n== Product (collection OBJEKT)")
    oc = D.collections.get("OBJEKT")
    if oc:
        mn, mx = Vector((1e9,) * 3), Vector((-1e9,) * 3)
        meshes = [o for o in oc.all_objects if o.type == "MESH" and not o.hide_render]
        for o in meshes:
            for corner in o.bound_box:
                w = o.matrix_world @ Vector(corner)
                mn, mx = Vector(map(min, mn, w)), Vector(map(max, mx, w))
        if meshes:
            print(f"{len(meshes)} meshes, bbox size={fmt(mx - mn, 3)} zmin={mn.z:.4f}, "
                  f"with UVs: {sum(1 for o in meshes if o.data.uv_layers)}")
        for o in oc.all_objects:
            if o.parent is None:
                print(f"root {o.name!r} {o.type} scale={fmt(o.scale, 3)} rot={fmt([math.degrees(a) for a in o.rotation_euler], 2)}")

    print("\n== Materials")
    for m in D.materials:
        print(f"{m.name!r:32s} users={m.users}")
    print("\n== Images")
    for im in D.images:
        print(f"{im.name!r:50s} {im.filepath!r} packed={bool(im.packed_file)}")


main()
