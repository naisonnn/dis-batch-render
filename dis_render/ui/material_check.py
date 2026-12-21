"""Material check in the panel (docs/DESIGN.md §7): the parts on the check list and the
selected part, each with a menu to choose its material, and "show" a part on its own in
the local view (UI texts German)."""

# === imports ===
import bpy

from ..core import config, materials


# === the objects of the product (empty in a file without product) ===
def product_objects() -> list[bpy.types.Object]:
    collection = bpy.data.collections.get(config.get()["template"]["product_collection"])
    return list(collection.all_objects) if collection else []


# === which part does the local view show? ===
def shown_part(context, objects) -> str | None:
    """None outside the local view; else the part name ("" if no product part is shown.)"""
    space = context.space_data
    if space is None or space.type != "VIEW_3D" or space.local_view is None:
        return None
    for obj in objects:
        if obj.type == "MESH" and obj.local_view_get(space):
            return materials.part_name(obj)
    return ""


# === text for the material in a slot: preset name or "Originalfarbe" ===
def material_text(obj: bpy.types.Object, slot: int) -> str:
    if slot >= len(obj.material_slots) or obj.material_slots[slot].material is None:
        return "kein Material"
    material = obj.material_slots[slot].material
    if material.name in config.get()["materials"]["presets"]:
        return material.name
    return "Originalfarbe"


# === the choices for one slot: every preset and, if known, the imported colour ===
def choices(obj: bpy.types.Object, slot: int) -> list[tuple[str, str]]:
    """(material name, menu text) pairs."""
    presets = config.get()["materials"]["presets"]
    result = [(name, name) for name in presets]
    original = materials.original_material(obj, slot)
    if original is not None and original.name not in presets:
        result.append((original.name, "Originalfarbe aus der .STEP-Datei"))
    return result


# === show: only this part, zoomed in; again: back to the camera ===
class DISRENDER_OT_show_part(bpy.types.Operator):
    """Nur dieses Teil zeigen (Lokalansicht). Noch einmal klicken: zurück zur Kamera"""
    bl_idname = "dis_render.show_part"
    bl_label = "Teil zeigen"

    part: bpy.props.StringProperty()        # "" = only back to the full view

    @classmethod
    def poll(cls, context):
        return context.space_data is not None and context.space_data.type == "VIEW_3D"


    def execute(self, context):
        objects = product_objects()
        shown = shown_part(context, objects)
        if shown is not None:
            bpy.ops.view3d.localview()      # leave: the camera view comes back
            if shown == self.part or not self.part:
                return {"FINISHED"}
        parts = materials.part_objects(objects, self.part)
        if not parts:
            self.report({"ERROR"}, f"Teil „{self.part}“ nicht gefunden")
            return {"CANCELLED"}
        for obj in context.selected_objects:
            obj.select_set(False)
        for obj in parts:
            obj.select_set(True)
        context.view_layer.objects.active = parts[0]
        bpy.ops.view3d.localview(frame_selected=True)
        return {"FINISHED"}


# === set one material for this slot of all objects of a part ===
class DISRENDER_OT_set_material(bpy.types.Operator):
    """Dieses Material für das Teil verwenden (alle gleichen Teile - gilt dann als 
    geprüft)"""
    bl_idname = "dis_render.set_material"
    bl_label = "Material setzen"
    bl_options = {"UNDO"}

    part: bpy.props.StringProperty()
    slot: bpy.props.IntProperty()
    material: bpy.props.StringProperty()        # preset or name of the imported material


    def execute(self, context):
        cfg = config.get()
        objects = materials.part_objects(product_objects(), self.part)
        if self.material in cfg["materials"]["presets"]:
            try:
                library = materials.load_library(
                    config.package_path(cfg["paths"]["material_library"]), [self.material])
            except ValueError as error:     # preset missing in the library
                self.report({"ERROR"}, str(error))
                return {"CANCELLED"}
            material = library[self.material]
        else:
            material = bpy.data.materials.get(self.material)
        if not objects or material is None:
            self.report({"ERROR"}, f"Teil „{self.part}“ oder Material „{self.material}“ "
                        " nicht gefunden")
            return {"CANCELLED"}
        materials.assign(objects, self.slot, material)
        return {"FINISHED"}


# === the menu behind a material button ===
class DISRENDER_OT_choose_material(bpy.types.Operator):
    """Material für dieses Teil wählen"""
    bl_idname = "dis_render.choose_material"
    bl_label = "Material wählen"

    part: bpy.props.StringProperty()
    slot: bpy.props.IntProperty()


    def invoke(self, context, event):
        objects = materials.part_objects(product_objects(), self.part)
        if not objects:
            return {"CANCELLED"}
        part, slot = self.part, self.slot   # plain values: the menu outlives this operator
        current = objects[0].material_slots[slot].material \
            if slot < len(objects[0].material_slots) else None
        entries = choices(objects[0], slot)

        def draw(menu, context):
            for name, text in entries:
                chosen = current is not None and current.name == name
                op = menu.layout.operator("dis_render.set_material", text=text,
                                          icon="CHECKMARK" if chosen else "BLANK1")
                op.part, op.slot, op.material = part, slot, name

        context.window_manager.popup_menu(draw, title=part)
        return {"FINISHED"}


# === one part: its name with [show], below one material menu per slot ===
def _part_rows(layout, objects: list, part: str, slots, shown: str | None) -> None:
    same = materials.part_objects(objects, part)
    col = layout.column(align=True)
    row = col.row(align=True)
    row.label(text=part if len(same) == 1 else f"{part} (x{len(same)})")
    op = row.operator("dis_render.show_part", text="", icon="HIDE_OFF", depress=part ==
                      shown)
    op.part = part
    for slot in slots:
        text = material_text(same[0], slot)
        if len(same[0].material_slots) > 1:
            text = f"Farbe {slot + 1}: {text}"
        op = col.operator("dis_render.choose_material", text=text, icon="MATERIAL")
        op.part, op.slot = part, slot


# === the "Materialien" box of the panel
def draw(layout, context) -> int:
    """Draw the box (only if there is a product). Returns how many parts are still to be
    checked - the render box shows a hint then."""
    objects = product_objects()
    if not any(obj.type == "MESH" for obj in objects):
        return 0
    box = layout.box()
    box.label(text="Materialien", icon="MATERIAL")
    shown = shown_part(context, objects)
    if shown is not None:
        box.operator("dis_render.show_part", text="Zurück zur Kamera", icon="LOOP_BACK")
    todo = materials.to_check(objects)
    if todo:
        box.label(text=f"Bitte prüfen ({len(todo)}):", icon="ERROR")
        for part, slots in todo.items():
            _part_rows(box, objects, part, slots, shown)
    else:
        box.label(text="Alle Materialien geprüft", icon="CHECKMARK")
    obj = context.active_object
    if obj is not None and obj.type == "MESH" and obj in objects:
        box.label(text="Ausgewähltes Teil:")
        _part_rows(box, objects, materials.part_name(obj),
                   range(max(1, len(obj.material_slots))), shown)
    else:
        box.label(text="Teil anklicken zum Ändern", icon="INFO")
    return len(todo)


_classes = (DISRENDER_OT_show_part, DISRENDER_OT_set_material, DISRENDER_OT_choose_material)


def register():
    for cls in _classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(_classes):
        bpy.utils.unregister_class(cls)