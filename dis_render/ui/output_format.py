"""Image format of the open project in the panel: aspect ratio (cfg["output"]["formats"])
and long edge in pixels. Bth are virtual scene properties - get/set read and write the
render resolution, which is saved with the project file (UI texts German)."""

# === imports ===
import bpy

from ..core import config, pipeline, render


# === format menu: one entry per configured format ===
_items = []         # Blender needs the item strings kept alive while the menu is open


def _format_items(scene, context):
    _items[:] = [(f["name"], f["name"], f"Seitenverhältnis {f['ratio'][0]}:{f['ratio'][1]}")
                 for f in config.get()["output"]["formats"]]
    return _items


def _get_format(scene) -> int:
    """Index of the scene's format in the menu; -1 (nothing highlighted) for a resolution
    set by hand."""
    formats = config.get()["output"]["formats"]
    fmt = render.find_format(formats, scene.render.resolution_x, scene.render.resolution_y)
    return formats.index(fmt) if fmt else -1


def _set_format(scene, index: int) -> None:
    """Keep the long edge, change the aspect ratio, frame every camera again."""
    cfg = config.get()
    long_edge = max(scene.render.resolution_x, scene.render.resolution_y)
    render.set_format(scene, cfg["output"]["formats"][index], long_edge)
    try:
        root = pipeline.product_root(cfg)
    except (KeyError, ValueError):      # no product yet: framing happens at the import
        return
    pipeline.reframe(cfg, root)


# === long edge: the width (landscape or square) ===
def _get_long_edge(scene) -> int:
    return max(scene.render.resolution_x, scene.render.resolution_y)


def _set_long_edge(scene, value: int) -> None:
    """Same aspect ratio, new size - no new framing needed."""
    formats = config.get()["output"]["formats"]
    fmt = render.find_format(formats, scene.render.resolution_x, scene.render.resolution_y)
    if fmt:
        render.set_format(scene, fmt, value)
    else:                               # resolution set by hand: scale both edges
        factor = value / _get_long_edge(scene)
        scene.render.resolution_x = round(scene.render.resolution_x * factor)
        scene.render.resolution_y = round(scene.render.resolution_y * factor)


# === box in the panel ===
def draw(layout, context) -> None:
    scene = context.scene
    box = layout.box()
    box.label(text="Bildformat", icon="IMAGE_DATA")
    box.row().prop(scene, "dis_render_format", expand=True)
    box.prop(scene, "dis_render_long_edge")
    r = scene.render
    box.label(text=f"{r.resolution_x} × {r.resolution_y} Pixel")


def register():
    output = config.get()["output"]
    bpy.types.Scene.dis_render_format = bpy.props.EnumProperty(
        name="Format", description="Seitenverhältnis der Bilder; die Kameras werden neu "
        "gerahmt", items=_format_items, get=_get_format, set=_set_format)
    bpy.types.Scene.dis_render_long_edge = bpy.props.IntProperty(
        name="Breite", description="Lange Kante der Bilder in Pixel; die Höhe ergibt sich "
        "aus dem Format", subtype="PIXEL", min=output["long_edge_min"],
        max=output["long_edge_max"], get=_get_long_edge, set=_set_long_edge)


def unregister():
    del bpy.types.Scene.dis_render_long_edge
    del bpy.types.Scene.dis_render_format