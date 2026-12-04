import bpy

from ..core import config, importer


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

        layout.separator()
        layout.operator("dis_render.new_project", text="Neues Projekt …", 
                        icon="FILE_NEW")

        box = layout.box()
        box.label(text="Produkt drehen", icon="ORIENTATION_GIMBAL")
        for axis in ("X", "Y", "Z"):
            row = box.row(align=True)
            for degrees in (-90, 90):
                op = row.operator("dis_render.turn_product", text=f"{axis} "
                                                             f"{degrees:+d}°")
                op.axis, op.degrees = axis, degrees


_classes = (DISRENDER_PT_main,)


def register():
    for cls in _classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(_classes):
        bpy.utils.unregister_class(cls)
