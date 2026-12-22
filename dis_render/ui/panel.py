"""N-panel "D.I.S Render" in the 3D viewport sidebar (key N): status of the STEP Importer,
"Neues Projekt …", the turn buttons and the render section with progress bar, cancel and
"Ordner öffnen". Only draws - the work is done by the operators in ui/operators.py
(UI texts German)."""

# === imports ===
from pathlib import Path

import bpy

from ..core import config, cut, importer
from . import batch, cut_box, material_check, operators, output_format, turntable_box


# === main panel of the assistant: sidebar tab "D.I.S Render" in the 3D viewport ===
class DISRENDER_PT_main(bpy.types.Panel):
    bl_label = "D.I.S Product Render Add-on"
    bl_idname = "DISRENDER_PT_main"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "D.I.S Render"

    def draw(self, context):
        layout = self.layout
        cfg = config.get()
        if importer.is_available(cfg["importer"]["module"]):
            layout.label(text="STEP Importer: bereit", icon="CHECKMARK")
        else:
            layout.label(text="STEP Importer fehlt", icon="ERROR")
            layout.label(text="Bitte unter Erweiterungen installieren.")

        # create new project button
        layout.separator()
        layout.operator("dis_render.new_project", text="Neues Projekt …", 
                        icon="FILE_NEW")

        # turn product
        box = layout.box()
        box.label(text="Produkt drehen", icon="ORIENTATION_GIMBAL")
        for axis in ("X", "Y", "Z"):
            row = box.row(align=True)
            for degrees in (-90, 90):
                op = row.operator("dis_render.turn_product", text=f"{axis} "
                                                             f"{degrees:+d}°")
                op.axis, op.degrees = axis, degrees

        # image format: aspect ratio and long edge
        output_format.draw(layout, context)

        # cut view: shape, side, camera, show in the viewport
        cut_box.draw(layout, context)

        # turntable: camera, background, format
        turntable_box.draw(layout, context)

        # material check: parts to check, selected part
        todo = material_check.draw(layout, context)

        # render button with progress bar and status messages
        _render_box(layout, cfg, todo)
        batch.draw(layout)


# === render box: buttons, progress bar and status messages of the open project ===
def _render_box(layout, cfg: dict, todo: int) -> None:
    box = layout.box()
    box.label(text="Rendern", icon="RENDER_STILL")
    running, progress = operators.render_state()
    sheet = operators.is_contact_sheet_job()
    turntable = operators.is_turntable_job()
    if running:
        what = ("Vorschau: " if sheet and turntable else "Kontaktabzug: " if sheet
                else "Turntable: " if turntable else "")
        if progress.total:
            box.progress(factor=progress.done / progress.total, type="BAR",
                         text=f"{what}{progress.done} von {progress.total} Bildern")
        else:
            box.progress(factor=0.0, type="BAR", text=f"{what}Vorbereitung …")
        box.operator("dis_render.cancel_render", icon="CANCEL")
        return
    row = box.row(align=True)
    row.operator("dis_render.contact_sheet", text="Kontaktabzug", icon="IMAGE_DATA")
    row.operator("dis_render.show_contact_sheet", text="", icon="WINDOW")
    box.operator("dis_render.render", text="Alle Bilder rendern", 
                 icon="RENDER_STILL")
    if cut.read(bpy.context.scene):
        box.operator("dis_render.render", text="Schnitt rendern", 
                     icon="MOD_BOOLEAN").cut_only = True
    box.operator("dis_render.render", text="Turntable rendern",
                 icon="FILE_MOVIE").turntable = True
    if todo:
        box.label(text=f"{todo} Teile noch ungeprüft", icon="INFO")
    if progress is None:
        return
    if progress.state == "done" and sheet:
        box.label(text="Vorschau fertig" if turntable else "Kontaktabzug fertig",
                  icon="CHECKMARK")
    elif progress.state == "done":
        box.label(text=f"Turntable fertig" if turntable
                  else f"Fertig: {progress.done} Bilder", icon="CHECKMARK")
        if bpy.data.filepath:
            output = Path(bpy.data.filepath).parent / cfg["folders"]["output"]
            op = box.operator("wm.path_open", text="Ordner öffnen", 
                              icon="FILE_FOLDER")
            op.filepath = str(output)
    elif progress.state == "cancelled":
        box.label(text=f"Abgebrochen nach {progress.done} von {progress.total} "
                  "Bildern", icon="CANCEL")
    elif progress.state == "error":
        box.label(text=f"Fehler: {progress.message}", icon="ERROR")


_classes = (DISRENDER_PT_main,)


def register():
    for cls in _classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(_classes):
        bpy.utils.unregister_class(cls)
