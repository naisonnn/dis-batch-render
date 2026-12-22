"""Box "Schnitt" in the panel (docs/DESIGN.md §16): no cut, half or quarter cut, the
side taken away and the camera of the cut views. Shape, side and camera are virtual
scene properties on the scene property core.cut.KEY; "Schnitt zeigen" adds the cut in
the viewport, the render job adds it by itself (UI texts German)."""

# === imports ===
import bpy

from ..core import config, cut, pipeline

SHAPE_ITEMS = [("none", "Kein", "Kein Schnitt"),
               ("half", "Halb", "Halbschnitt: eine Seite der Ebene durch die Mitte weg"),
               ("quarter", "Viertel", "Viertelschnitt: nur die obere Hälfte dieser Seite "
                                      "weg")]
SIDE_LABELS = {"left": "links", "right": "rechts", "front": "vorn"}

_side_items = []        # Blender needs the item strings kept alive while a menu is open
_camera_items = []


def _sides(scene, context):
    _side_items[:] = [(s["name"], SIDE_LABELS.get(s["name"], s["name"]),
                       "Diese Seite wegnehmen (von der Frontkamera aus gesehen)")
                       for s in config.get()["cut"]["sides"]]
    return _side_items


def _cameras(scene, context):
    _camera_items[:] = [(c["suffix"], c["object"], f"Schnittbilder mit „{c['object']}“")
                        for c in config.get()["cameras"] if c["enabled"]]
    return _camera_items


# === change the cut: store it, show it anew if it is shown ===
def _change(scene, **changes) -> None:
    cfg = config.get()
    new = cut.read(scene) or {"shape": "half", "side": cfg["cut"]["sides"][0]["name"],
                              "camera": ""}
    new.update(changes)
    if "side" in changes:
        new["camera"] = ""          # the camera that suits the new side
    settings = cut.settings_for(cfg["cut"], new["shape"], new["side"], new["camera"])
    cut.store(scene, settings)
    if cut.is_shown(cfg):
        cut.apply(cfg, settings)


def _get_shape(scene) -> int:
    settings = cut.read(scene)
    return [i[0] for i in SHAPE_ITEMS].index(settings["shape"]) if settings else 0


def _set_shape(scene, index: int) -> None:
    shape = SHAPE_ITEMS[index][0]
    if shape == "none":
        cut.remove(config.get())
        cut.store(scene, None)
    else:
        _change(scene, shape=shape)


def _get_side(scene) -> int:
    settings = cut.read(scene)
    names = [s["name"] for s in config.get()["cut"]["sides"]]
    return names.index(settings["side"]) if settings else -1


def _set_side(scene, index: int) -> None:
    _change(scene, side=config.get()["cut"]["sides"][index]["name"])


def _get_camera(scene) -> int:
    """Index among the enabled cameras; -1 if the cut has none of them."""
    settings = cut.read(scene)
    suffixes = [c["suffix"] for c in config.get()["cameras"] if c["enabled"]]
    if settings and settings["camera"] in suffixes:
        return suffixes.index(settings["camera"])
    return -1


def _set_camera(scene, index: int) -> None:
    suffixes = [c["suffix"] for c in config.get()["cameras"] if c["enabled"]]
    _change(scene, camera=suffixes[index])


# === show / hide the cut in the viewport ===
class DISRENDER_OT_show_cut(bpy.types.Operator):
    """Schnitt im Viewport zeigen oder wieder ausblenden (die Schnittbilder bekommen ihn
    beim Rendern von selbst)"""
    bl_idname = "dis_render.show_cut"
    bl_label = "Schnitt zeigen"
    bl_options = {"UNDO"}

    @classmethod
    def poll(cls, context):
        try:
            pipeline.product_root(config.get())
        except (KeyError, ValueError):      # no product yet
            return False
        return cut.read(context.scene) is not None


    def execute(self, context):
        cfg = config.get()
        if not cut.remove(cfg):
            cut.apply(cfg, cut.read(context.scene))
        return {"FINISHED"}


# === draw the box (called by the panel) ===
def draw(layout, context) -> None:
    scene = context.scene
    box = layout.box()
    box.label(text="Schnitt", icon="MOD_BOOLEAN")
    box.row().prop(scene, "dis_render_cut_shape", expand=True)
    if cut.read(scene) is None:
        return
    box.row().prop(scene, "dis_render_cut_side", expand=True)
    box.prop(scene, "dis_render_cut_camera", text="Kamera")
    shown = cut.is_shown(config.get())
    box.operator("dis_render.show_cut", depress=shown,
                icon="HIDE_OFF" if shown else "HIDE_ON",
                text="Schnitt ausblenden" if shown else "Schnitt zeigen")


_classes = (DISRENDER_OT_show_cut,)


def register():
    for cls in _classes:
        bpy.utils.register_class(cls)
    bpy.types.Scene.dis_render_cut_shape = bpy.props.EnumProperty(
        name="Schnitt", description="Schnittansicht des Projekts", items=SHAPE_ITEMS,
        get=_get_shape, set=_set_shape)
    bpy.types.Scene.dis_render_cut_side = bpy.props.EnumProperty(
        name="Seite", description="Welche Seite weggeschnitten wird", items=_sides,
        get=_get_side, set=_set_side)
    bpy.types.Scene.dis_render_cut_camera = bpy.props.EnumProperty(
        name="Kamera", description="Kamera der Schnittbilder (je Hintergrund ein Bild)",
        items=_cameras, get=_get_camera, set=_set_camera)


def unregister():
    del bpy.types.Scene.dis_render_cut_camera
    del bpy.types.Scene.dis_render_cut_side
    del bpy.types.Scene.dis_render_cut_shape
    for cls in reversed(_classes):
        bpy.utils.unregister_class(cls)