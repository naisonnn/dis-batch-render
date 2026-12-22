"""Setup of this PC at the top of the panel: one line if everything is ready, else the
problems with a button to solve them. "Einrichtung …" stores the folders in the per-
machine config file (UI texts German)."""

# === imports ===
from pathlib import Path

import bpy

from ..core import config, importer, job, setup
from . import operators

_state = {"checks": None}       # result of the last check, None: not checked yet
ICONS = {setup.OK: "CHECKMARK", setup.WARNING: "INFO", setup.ERROR: "ERROR"}


# === run the checks (timer, and after every change) ===
def refresh() -> None:
    _state["checks"] = setup.check_all(config.get())
    operators.redraw_3d_views()


# === dialog: rendering folder and product catalog ===
class DISRENDER_OT_setup(bpy.types.Operator):
    """Rendering-Ordner und Produktkatalog für diesen PC einstellen"""
    bl_idname = "dis_render.setup"
    bl_label = "Einrichtung"

    rendering_root: bpy.props.StringProperty(
        name="Rendering-Ordner", subtype="DIR_PATH",
        description="Darin liegen die Kategorieordner (z.B. 931_Faraday_Cups) mit den "
                    "Projekten")
    catalog: bpy.props.StringProperty(
        name="Produktkatalog", subtype="FILE_PATH",
        description="Excel-Datei, aus der „Neues Projekt …“ die Produkte liest; leer: "
                    "alles von Hand eingeben")
    catalog_copy: bpy.props.StringProperty(
        name="Ersatzkopie", subtype="FILE_PATH",
        description="Wird gelesen, wenn der Produktkatalog nicht erreichbar ist; darf "
                    "leer bleiben")


    def invoke(self, context, event):
        refresh()
        paths = config.get()["paths"]
        self.rendering_root = paths["rendering_root"]
        self.catalog, self.catalog_copy = [*paths["catalog"], "", ""][:2]
        return context.window_manager.invoke_props_dialog(self, width=600,
                                                          confirm_text="Speichern")

    def draw(self, context):
        layout = self.layout
        for name in ("rendering_root", "catalog", "catalog_copy"):
            layout.prop(self, name)
        layout.separator()
        for check in _state["checks"] or []:
            layout.label(text=check.text, icon=ICONS[check.level])

    def execute(self, context):
        root = bpy.path.abspath(self.rendering_root.strip())
        if not root or not Path(root).is_dir():
            self.report({"ERROR"}, f"Diesen Ordner gibt es nicht: {root or '(leer)'}")
            return {"CANCELLED"}
        files = [bpy.path.abspath(f.strip()) for f in (self.catalog, self.catalog_copy)]
        try:
            config.save_user_config({"paths": {
                "rendering_root": Path(root).as_posix(),
                "catalog": [Path(f).as_posix() for f in files if f]}})
        except (OSError, RuntimeError) as error:
            self.report({"ERROR"}, job.error_text(error))
            return {"CANCELLED"}
        refresh()
        self.report({"INFO"}, "Einrichtung gespeichert")
        return {"FINISHED"}


# === switch on an installed STEP Importer ===
class DISRENDER_OT_enable_importer(bpy.types.Operator):
    """Den installierten STEP Importer einschalten"""
    bl_idname = "dis_render.enable_importer"
    bl_label = "STEP Importer einschalten"

    def execute(self, context):
        try:
            importer.ensure_enabled(config.get()["importer"]["module"])
        except importer.ImporterUnavailable as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        finally:
            refresh()
        return {"FINISHED"}


# === check again, e.g. after installing the STEP Importer ===
class DISRENDER_OT_check_setup(bpy.types.Operator):
    """Die Einrichtung noch einmal prüfen"""
    bl_idname = "dis_render.check_setup"
    bl_label = "Erneut prüfen"

    def execute(self, context):
        refresh()
        return {"FINISHED"}


# === draw the lines at the top of the panel ===
def draw(layout) -> None:
    checks = _state["checks"]
    if checks is None:          # first time: check right after drawing, not while
        if not bpy.app.timers.is_registered(refresh):
            bpy.app.timers.register(refresh, first_interval=0.1)
        layout.label(text="Einrichtung wird geprüft …", icon="SORTTIME")
        return
    problems = [c for c in checks if c.level != setup.OK]
    if not problems:
        row = layout.row()
        row.label(text="Einrichtung: bereit", icon="CHECKMARK")
        row.operator("dis_render.setup", text="", icon="PREFERENCES")
        return
    box = layout.box()
    for check in problems:
        box.label(text=check.text, icon=ICONS[check.level])
        if check.key == "importer_off":
            box.operator("dis_render.enable_importer", icon="CHECKBOX_HLT")
        elif check.key == "importer":
            box.operator("wm.url_open", text="STEP Importer herunterladen",
                         icon="URL").url = config.get()["importer"]["url"]
    row = box.row(align=True)
    row.operator("dis_render.setup", text="Einrichtung …", icon="PREFERENCES")
    row.operator("dis_render.check_setup", text="", icon="FILE_REFRESH")


_classes = (DISRENDER_OT_setup, DISRENDER_OT_enable_importer, DISRENDER_OT_check_setup)


def register():
    for cls in _classes:
        bpy.utils.register_class(cls)


def unregister():
    if bpy.app.timers.is_registered(refresh):
        bpy.app.timers.unregister(refresh)
    _state["checks"] = None
    for cls in reversed(_classes):
        bpy.utils.unregister_class(cls)