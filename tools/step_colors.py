"""List part names and their colors from a STEP file (via Cascadio, like the STEP Importer).

Usage:
    python tools/step_colors.py "<file.step>" [out.glb]

Needs `pip install cascadio`. Prints one line per distinct color with HLS values and example parts,
then the part -> color list. Useful to check whether a STEP carries meaningful colors
(e.g. all parts in SolidWorks default blue-grey 0.591/0.638/0.855 = no information).
"""
import collections
import colorsys
import json
import os
import struct
import sys
import tempfile

import cascadio


def load_glb_json(path):
    data = open(path, "rb").read()
    length = struct.unpack("<I", data[12:16])[0]
    return json.loads(data[20:20 + length])


def main():
    src = sys.argv[1]
    dst = sys.argv[2] if len(sys.argv) > 2 else os.path.join(tempfile.gettempdir(), "step_colors.glb")
    cascadio.step_to_glb(src, dst, tol_linear=0.5, tol_angular=0.5)
    g = load_glb_json(dst)
    mats = g.get("materials", [])

    def color(i):
        c = mats[i].get("pbrMetallicRoughness", {}).get("baseColorFactor", [1, 1, 1, 1])[:3]
        return tuple(round(x, 3) for x in c)

    by_color = collections.defaultdict(list)
    parts = []
    for n in g["nodes"]:
        if "mesh" not in n:
            continue
        mesh = g["meshes"][n["mesh"]]
        cols = [color(p["material"]) for p in mesh["primitives"] if "material" in p]
        parts.append((mesh.get("name"), cols))
        for c in set(cols):
            by_color[c].append(mesh.get("name"))

    print(f"{len(parts)} parts, {len(by_color)} distinct colors\n")
    for c, names in sorted(by_color.items(), key=lambda kv: -len(kv[1])):
        h, l, s = colorsys.rgb_to_hls(*c)
        hv, sv, vv = colorsys.rgb_to_hsv(*c)
        print(f"{c}  HSV=({hv*360:.0f}°, S={sv:.2f}, V={vv:.2f})  n={len(names)}  e.g. {sorted(set(names))[:5]}")
    print()
    for name, cols in parts:
        print(f"{name}: {cols}")


if __name__ == "__main__":
    main()
