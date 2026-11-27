"""Build the material library: the four presets with their image textures replaced by the
constant values Cycles reads on meshes without UV map (decision A, docs/DESIGN.md §8).

Usage:
    blender -b --factory-startup --python tools/build_material_library.py -- <source.blend> <library.blend>

<source.blend> holds the presets (today 931-S7-09-00026_B-01-new.blend), its Poliigon images must be
reachable. Imported STEP parts have no UV map, so an Image Texture without Vector input samples
UV (0, 0): with Linear interpolation and Repeat that is the mean of the four corner texels,
averaged in the stored encoding and then converted to linear (verified 20.11.2026 by rendering each
texture as emission on a plane without UV map). Every Image Texture node becomes an RGB node (Color)
plus a Value node (Alpha, only if used); the rest of the node trees stays as it is. The Normal Map
nodes keep working the same way: without UV map Cycles falls back to the unperturbed normal.
"""
import os
import sys

import bpy
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from dis_render.core import config  # noqa: E402


def srgb_to_linear(c):
    c = np.asarray(c, dtype=np.float64)
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def texel_at_uv_origin(image):
    """RGBA Cycles reads at UV (0, 0) with Linear interpolation and Repeat extension."""
    w, h = image.size
    px = np.empty(w * h * image.channels, dtype=np.float32)
    image.pixels.foreach_get(px)
    px = px.reshape(h, w, image.channels)
    rgba = px[[0, 0, h - 1, h - 1], [0, w - 1, 0, w - 1]].mean(axis=0).astype(np.float64)
    image.buffers_free()
    if image.channels == 3:
        rgba = np.append(rgba, 1.0)
    if image.colorspace_settings.name == "sRGB":
        rgba[:3] = srgb_to_linear(rgba[:3])
    elif image.colorspace_settings.name not in ("Non-Color", "Linear Rec.709", "Linear"):
        raise ValueError(f"{image.name}: colour space {image.colorspace_settings.name!r} not handled")
    return rgba


def replace_image_nodes(owner, tree, cache, report):
    for node in list(tree.nodes):
        if node.type == "GROUP" and node.node_tree:
            replace_image_nodes(f"{owner}/{node.node_tree.name}", node.node_tree, cache, report)
            continue
        if node.type != "TEX_IMAGE":
            continue
        if node.inputs["Vector"].is_linked or node.interpolation != "Linear" or node.extension != "REPEAT":
            raise ValueError(f"{tree.name}/{node.name}: only unmapped Linear/Repeat textures are handled")
        image = node.image
        if image.name not in cache:
            cache[image.name] = texel_at_uv_origin(image)
        rgba = cache[image.name]
        rgb = tree.nodes.new("ShaderNodeRGB")
        rgb.outputs["Color"].default_value = (*rgba[:3], 1.0)
        rgb.label = f"was {image.name}"
        rgb.location = node.location
        for link in node.outputs["Color"].links:
            tree.links.new(rgb.outputs["Color"], link.to_socket)
        if node.outputs["Alpha"].is_linked:
            alpha = tree.nodes.new("ShaderNodeValue")
            alpha.outputs["Value"].default_value = rgba[3]
            alpha.label = f"was {image.name} alpha"
            alpha.location = (node.location.x, node.location.y - 200)
            for link in node.outputs["Alpha"].links:
                tree.links.new(alpha.outputs["Value"], link.to_socket)
        tree.nodes.remove(node)
        report.append((owner, image.name, tuple(round(float(v), 5) for v in rgba)))


def main():
    argv = sys.argv[sys.argv.index("--") + 1:]
    source, target = argv[0], os.path.abspath(argv[1])
    presets = config.load_config()["materials"]["presets"]

    bpy.ops.wm.open_mainfile(filepath=source, load_ui=False)
    missing = [name for name in presets if name not in bpy.data.materials]
    if missing:
        raise KeyError(f"Presets missing in {source}: {missing}")
    cache, report = {}, []
    materials = [bpy.data.materials[name] for name in presets]
    for mat in materials:
        replace_image_nodes(mat.name, mat.node_tree, cache, report)
    for owner, image, rgba in report:
        print(f"{owner:22s} {image:52s} -> {rgba}")

    os.makedirs(os.path.dirname(target), exist_ok=True)
    bpy.data.libraries.write(target, set(materials), fake_user=True, compress=True)

    with bpy.data.libraries.load(target) as (data_from, _):
        content = {"materials": list(data_from.materials), "node_groups": len(data_from.node_groups),
                   "images": list(data_from.images)}
    print(f"\nwrote {target} ({os.path.getsize(target) / 1024:.0f} KiB): {content}")
    # do not save the source file – it was only modified in memory


main()
