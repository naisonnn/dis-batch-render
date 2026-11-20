"""Compare original STEP colors with the final material assignment in a finished project .blend.

Usage (Blender 5.2 or `pip install bpy==5.2.3`):
    python tools/step_colors.py "<file.step>" step.glb        # creates step.glb
    blender -b --python tools/compare_assignment.py -- step.glb "<project.blend>"

Output: one line per (original color, final material, part) – the ground truth for material rules.
Note: slot order of multi-material parts may differ between Cascadio and the STEP Importer.
"""
import collections
import colorsys
import json
import re
import struct
import sys

import bpy

SUFFIX = re.compile(r"(\.\d{3})+$")


def load_glb_json(path):
    data = open(path, "rb").read()
    length = struct.unpack("<I", data[12:16])[0]
    return json.loads(data[20:20 + length])


def main():
    args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    glb, blend = args[0], args[1]
    g = load_glb_json(glb)
    mats = g["materials"]

    def color(i):
        c = mats[i].get("pbrMetallicRoughness", {}).get("baseColorFactor", [1, 1, 1, 1])[:3]
        return tuple(round(x, 3) for x in c)

    original = {}
    for n in g["nodes"]:
        if "mesh" in n:
            m = g["meshes"][n["mesh"]]
            original.setdefault(m.get("name"), [color(p["material"]) for p in m["primitives"] if "material" in p])

    bpy.ops.wm.open_mainfile(filepath=blend, load_ui=False)
    rows = collections.Counter()
    for o in bpy.data.collections["OBJEKT"].all_objects:
        if o.type != "MESH":
            continue
        key = SUFFIX.sub("", o.data.name)
        cols = original.get(key) or original.get(SUFFIX.sub("", o.name))
        if not cols:
            continue
        for i, slot in enumerate(o.material_slots):
            mat = slot.material.name if slot.material else None
            if mat and re.fullmatch(r"mat_\d+(\.\d{3})?", mat):
                mat = "(original kept)"
            elif mat and not mat.startswith("Stainless Steel"):
                mat = SUFFIX.sub("", mat)
            c = cols[i] if i < len(cols) else None
            rows[(c, mat, SUFFIX.sub("", o.name)[:50])] += 1

    for (c, mat, part), k in sorted(rows.items(), key=lambda kv: (str(kv[0][0]), str(kv[0][1]))):
        hsv = ""
        if c:
            h, s, v = colorsys.rgb_to_hsv(*c)
            hsv = f"HSV({h*360:3.0f}°,{s:.2f},{v:.2f})"
        print(f"{str(c):22s} {hsv:20s} {str(mat):22s} {part} ({k})")


main()
