"""Which STEP Importer up_axis / Z-spin reproduces the part orientation of a finished project?

Usage:
    blender -b --factory-startup --python tools/detect_up_axis.py -- "<project>.blend"

Re-imports the STEP from <project>/Objekt-Files with every up_axis and compares:
  - by name: world rotation of parts whose name (without .001) is unique in both
    (decisive when the project was imported with the same importer);
  - by geometry: normalised part centroids (name-independent, but blind to symmetry).
Result 20.11.2026: 931-S7-09-00026 → Z + spin 90 (12/12 parts exact), Y 0/12;
with rotation_deg "90" in the config: Z + spin 0, 12/12 → defaults use "90".
922-S7-09-00003 (older importer, other names) → Y/Z/-Y/-Z identical (symmetric about its
thin axis). The Z spin still matters there (thin side along Y in the project) – check bounds.
"""
import collections
import glob
import math
import os
import re
import sys

import bpy
from mathutils import Matrix, Vector
from mathutils.kdtree import KDTree

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from dis_render.core import config, importer  # noqa: E402

AXES = ("Y", "Z", "MINUS_Y", "MINUS_Z", "X", "MINUS_X")
SPINS = (0, 90, 180, -90)


def strip(name):
    return re.sub(r"\.\d{3,}$", "", name)


def unique_rotations(objs):
    counts = collections.Counter(strip(o.name) for o in objs)
    return {strip(o.name): o.matrix_world.to_quaternion() for o in objs if counts[strip(o.name)] == 1}


def centroids(objs):
    deps = bpy.context.evaluated_depsgraph_get()
    pts = []
    for o in objs:
        ev = o.evaluated_get(deps)
        vs = [ev.matrix_world @ v.co for v in ev.data.vertices]
        if vs:
            pts.append(sum(vs, Vector()) / len(vs))
    lo, hi = Vector(map(min, *pts)), Vector(map(max, *pts))
    centre, size = (lo + hi) / 2, max(hi - lo)
    return [(p - centre) / size for p in pts]


def main():
    blend = sys.argv[sys.argv.index("--") + 1]
    bpy.ops.wm.open_mainfile(filepath=blend, load_ui=False)
    cfg = config.load_config()
    product = [o for o in bpy.data.collections[cfg["template"]["product_collection"]].all_objects
               if o.type == "MESH" and o.visible_get()]
    ref_rot = unique_rotations(product)
    ref_pts = centroids(product)
    tree = KDTree(len(ref_pts))
    for i, p in enumerate(ref_pts):
        tree.insert(p, i)
    tree.balance()

    folder = os.path.join(os.path.dirname(blend), cfg["folders"]["objects"])
    step = sorted(glob.glob(os.path.join(folder, "*.step")) + glob.glob(os.path.join(folder, "*.STEP")))[0]
    print(f"project meshes {len(product)}, unique names {len(ref_rot)}, STEP {os.path.basename(step)}")

    for up in AXES:
        bpy.ops.wm.read_homefile(use_empty=True)
        res = importer.import_step(step, dict(cfg["importer"], up_axis=up))
        new_rot = unique_rotations(res.meshes)
        common = [k for k in new_rot if k in ref_rot]
        pts = centroids(res.meshes)
        rows = []
        for spin in SPINS:
            q = Matrix.Rotation(math.radians(spin), 4, "Z").to_quaternion()
            errs = [math.degrees((q @ new_rot[k]).rotation_difference(ref_rot[k]).angle) for k in common]
            exact = sum(min(e, 360 - e) < 1.0 for e in errs)
            r3 = Matrix.Rotation(math.radians(spin), 3, "Z")
            dists = sorted(tree.find(r3 @ p)[2] for p in pts)
            rows.append((exact, -dists[len(dists) // 2], spin))
        exact, neg_dist, spin = max(rows)
        print(f"up={up:8s} spin={spin:4d}  name match {exact}/{len(common)}  "
              f"median centroid dist {-neg_dist:.4f}")


main()
