"""Operators of the assistant (UI texts in German)."""

# === imports ===
import bpy

from ..core import config, pipeline, project


# === new project: template -> project file -> import -> framing -> materials ===
class DISRENDER_OT_new_project(bpy.types.Operator):
    """Neues Produktprojekt aus der Studio-Vorlage anlegen und die .STEP-Datei einrichten."""
    bl_idname = "dis_render.new_project"
    bl_label = "Neues Projekt"

    article: bpy.props.StringProperty(name="Artikelnummer", description="9XX-S7-XX-XXXXX")
    revision: bpy.props.StringProperty(name="Revision", description="[A-Z]-XX, z.B. B-01")
    short_name: bpy.props.StringProperty(name="Kurzname", description="menschenlesbarer " \
    "Bezeichner")
    step_file: bpy.props.StringProperty(name=".STEP-Datei", subtype="FILE_PATH")
    overwrite: bpy.props.BoolProperty(name="Vorhandenes Projekt ersetzen", default=False)

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self, width=450)


    def draw(self, context):
        layout = self.layout
        for name in ("article", "revision", "short_name", "step_file", "overwrite"):
            layout.prop(self, name)
        if bpy.data.is_dirty:
            layout.label(text="Ungespeicherte Änderungen der offenen Datei gehen verloren.",
                         icon="ERROR")


    def execute(self, context):
        cfg = config.get()
        article, revision = self.article.strip(), self.revision.strip()
        try:
            project.check_ids(cfg["naming"], article, revision)
            root = cfg["paths"]["marketing_root"]
            category = project.find_category_folder(root, article, 
                                                    cfg["naming"]["category_folder_pattern"])
            if category is None:
                raise ValueError(f"Kein Kategorieordner {article[:3]}_... in {root}")

            paths = project.project_paths(cfg, category, article, revision,
                                          self.short_name.strip())
            step = project.create_project(cfg, paths, bpy.path.abspath(self.step_file),
                                          overwrite=self.overwrite)
            result = pipeline.prepare_product(cfg, step)
            bpy.ops.wm.save_mainfile()
        except FileExistsError:
            self.report({"ERROR"}, "Das Projekt gibt es schon. Zum Ersetzen "
                                    "„Vorhandenes Projekt ersetzen“ ankreuzen.")
            return {"CANCELLED"}
        except (ValueError, FileNotFoundError) as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}

        # Executing worked fine
        message = (f"Projekt angelegt: {result.parts} Teile, {result.assigned} Materialien "
                   "zugewiesen")
        if result.uncertain:
            message += f"; bitte prüfen: {', '.join(result.uncertain)}"
        self.report({"INFO"}, message)
        return {"FINISHED"}


# === turn buttons: rotate the product in 90° steps (DESIGN D14) ===
class DISRENDER_OT_turn_product(bpy.types.Operator):
    """Produkt drehen; danach steht es wieder auf dem Boden und alle Kameras sind neu 
    gerahmt"""
    bl_idname = "dis_render.turn_product"
    bl_label = "Produkt drehen"
    bl_options = {"REGISTER", "UNDO"}

    axis: bpy.props.EnumProperty(name="Achse",
                                 items=[("X", "X", ""), ("Y", "Y", ""), ("Z", "Z", "")])
    degrees: bpy.props.FloatProperty(name="Winkel", default=90.0)


    @classmethod
    def poll(cls, context):
        try:
            pipeline.product_root(config.get())
        except (KeyError, ValueError):
            return False
        return True


    def execute(self, context):
        pipeline.turn_product(config.get(), self.axis, self.degrees)
        return {"FINISHED"}


_classes = (DISRENDER_OT_new_project, DISRENDER_OT_turn_product)


def register():
    for cls in _classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(_classes):
        bpy.utils.unregister_class(cls)