"""Box "Turntable" in the panel (docs/DESIGN.md §17): camera, background and image format
of the project's turntable. All three are virtual scene properties on the scene property
core.turntable.KEY (UI texts German)."""

# === imports ===
import bpy

from ..core import config, turntable

_items = {"camera": [], "background": [], "format": []} # Blender needs the item strings
                                                        # kept alive while a menu is open


# === the choices: (stored value, label, description) ===
def _choices(key: str) -> list[tuple[str, str, str]]:
    cfg = config.get()
    if key == "camera":
        return [(c["suffix"], c["object"], f"Turntable mit „{c['object']}“")
                for c in turntable.cameras(cfg)]
    if key == "background":
        return [(name, name, f"Hintergrund „{name}“")
                for name in cfg["turntable"]["backgrounds"]]
    return [(f["name"], f["name"], f"Seitenverhältnis {f['name']}, unabhängig vom "
             "Format der Bilder") for f in cfg["output"]["formats"]]


# === one virtual enum property per setting ===
def _property(key: str, name: str, description: str):
    def items(scene, context):
        _items[key][:] = _choices(key)
        return _items[key]

    def get(scene) -> int:
        """Index of the stored value; -1 (nothing chosen) if it is no choice any more."""
        value = turntable.read(scene, config.get()["turntable"])[key]
        values = [c[0] for c in _choices(key)]
        return values.index(value) if value in values else -1

    def set(scene, index: int) -> None:
        settings = turntable.read(scene, config.get()["turntable"])
        settings[key] = _choices(key)[index][0]
        turntable.store(scene, settings)

    return bpy.props.EnumProperty(name=name, description=description, items=items,
                                  get=get, set=set)


# === draw the box (called by the panel) ===
def draw(layout, context) -> None:
    scene = context.scene
    box = layout.box()
    box.label(text="Turntable", icon="FILE_MOVIE")
    box.prop(scene, "dis_render_turntable_camera")
    box.row().prop(scene, "dis_render_turntable_background", expand=True)
    box.row().prop(scene, "dis_render_turntable_format", expand=True)
    box.operator("dis_render.turntable_preview", text="Vorschau", 
                   icon="IMAGE_DATA")


def register():
    bpy.types.Scene.dis_render_turntable_camera = _property(
        "camera", "Kamera", "Kamera des Turntables")
    bpy.types.Scene.dis_render_turntable_background = _property(
        "background", "Hintergrund", "Hintergrund des Turntables")
    bpy.types.Scene.dis_render_turntable_format = _property(
        "format", "Format", "Seitenverhältnis des Turntables")


def unregister():
    del bpy.types.Scene.dis_render_turntable_format
    del bpy.types.Scene.dis_render_turntable_background
    del bpy.types.Scene.dis_render_turntable_camera