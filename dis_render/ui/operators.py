"""Operators of the assistant (UI texts in German)."""

# === imports ===
import traceback
from pathlib import Path

import bpy

from ..core import (catalog, config, job, materials, pipeline, project, setup, 
                    sidecar)
from . import image_window


# === product catalog for the "Neues Projekt anlegen" dialog (read when the dialog opens) ===
NO_PRODUCT = "NONE"
_catalog = {"file": None, "products": [], "error": "", "items": []}


def load_catalog() -> None:
    """Read the catalog for the dialog: the products and the menu items, grouped by
    category. Remembers which file was read and any error."""
    cfg = config.get()
    _catalog.update(file=catalog.find_file(cfg["paths"]["catalog"]), products=[],
                    error="")
    if _catalog["file"] is not None:
        try:
            _catalog["products"] = catalog.read_products(_catalog["file"], cfg)
        except Exception as error:      # changed headers, broken file, openpyxl missing
            _catalog["error"] = job.error_text(error)

    items = [(NO_PRODUCT, "- von Hand eingeben -", "Artikelnummer und Revision tippen")]
    category = None
    for p in _catalog["products"]:
        if p.category != category:      # heading of a category in the menu
            items.append(("", p.category, ""))
            category = p.category
        items.append((p.article, f"{p.article}   {p.description}",
                      f"Revision {p.revision or 'fehlt im Katalog'}"))
    _catalog["items"] = items           # Blender needs the list to stay alive


def _product_items(self, context):
    return _catalog["items"] or [(NO_PRODUCT, "- von Hand eingeben -", "")]


def fill_from_product(props, article: str) -> None:
    """Choosing a product fills article number, revision and the short name: the one of
    an existing project of this article, else made from the description."""
    product = next((p for p in _catalog["products"] if p.article == article), None)
    if product is None:
        return
    cfg = config.get()
    props.article, props.revision = product.article, product.revision
    props.short_name = (project.existing_short_name(cfg, product.article)
                        or project.short_name_from(product.description))


def _product_changed(self, context):
    fill_from_product(self, self.product)


# === what a new project took over from an earlier revision ===
def _taken_text(taken: sidecar.Taken) -> str:
    """What a new project took over from an earlier revision, for the message."""
    parts = []
    if taken.format:
        r = bpy.context.scene.render
        parts.append(f"Format {r.resolution_x} × {r.resolution_y}")
    if taken.orientation:
        parts.append("Drehung")
    if taken.materials:
        parts.append(f"{taken.materials} Materialien")
    if taken.cut:
        parts.append("Schnitt")
    if taken.turntable:
        parts.append("Turntable")
    return ", ".join(parts)                 # "" if it looked like the template anyway


# === new project: template -> project file -> import -> framing -> materials ===
class DISRENDER_OT_new_project(bpy.types.Operator):
    """Neues Produktprojekt aus der Studio-Vorlage anlegen und die .STEP-Datei einrichten."""
    bl_idname = "dis_render.new_project"
    bl_label = "Neues Projekt"

    product: bpy.props.EnumProperty(
        name="Produkt", items=_product_items, update=_product_changed,
        options={"SKIP_SAVE"},
        description="Aus dem Produktkatalog (nur „relevant for Marketing/Sales“); füllt "
                    "Artikelnummer, Revision und Kurzname aus")
    article: bpy.props.StringProperty(name="Artikelnummer", description="9XX-S7-XX-XXXXX")
    revision: bpy.props.StringProperty(name="Revision", description="[A-Z]-XX, z.B. B-01")
    short_name: bpy.props.StringProperty(name="Kurzname", description="menschenlesbarer " \
    "Bezeichner")
    step_file: bpy.props.StringProperty(name=".STEP-Datei", subtype="FILE_PATH")
    overwrite: bpy.props.BoolProperty(name="Vorhandenes Projekt ersetzen", default=False)

    def invoke(self, context, event):
        load_catalog()
        return context.window_manager.invoke_props_dialog(self, width=600)


    def draw(self, context):
        layout = self.layout
        layout.prop(self, "product")
        file = _catalog["file"]
        if _catalog["error"]:
            layout.label(text=f"Katalog nicht lesbar: {_catalog['error']}", icon="ERROR")
        elif file is None:
            layout.label(text="Kein Produktkatalog erreichbar - bitte von Hand ausfüllen",
                         icon="INFO")
        elif file != Path(config.get()["paths"]["catalog"][0]):
            layout.label(text=f"Original nicht erreichbar - Kopie: {file}", icon="INFO")
        layout.separator()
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
            root = setup.require_folder(cfg)
            category = project.find_category_folder(root, article, 
                                                    cfg["naming"]["category_folder_pattern"])
            if category is None:
                raise ValueError(f"Kein Kategorieordner {article[:3]}_... in {root}")

            paths = project.project_paths(cfg, category, article, revision,
                                          self.short_name.strip())
            # read before create_project: making the same revision again replaces its file
            previous = sidecar.find_previous(cfg, article)
            step = project.create_project(cfg, paths, bpy.path.abspath(self.step_file),
                                          overwrite=self.overwrite)
            result = pipeline.prepare_product(cfg, step)
            taken = sidecar.apply(cfg, previous[1]) if previous else None
            project.store_info(bpy.context.scene, article, revision, 
                               self.short_name.strip())
            bpy.ops.wm.save_mainfile()
        except FileExistsError:
            self.report({"ERROR"}, "Das Projekt gibt es schon. Zum Ersetzen "
                                    "„Vorhandenes Projekt ersetzen“ ankreuzen.")
            return {"CANCELLED"}
        except Exception as error:      # every failure as a message, not a Python error
            traceback.print_exc()           # details in the system console
            self.report({"ERROR"}, job.error_text(error))
            return {"CANCELLED"}

        # Executing worked fine
        message = (f"Projekt angelegt: {result.parts} Teile, {result.assigned} Materialien "
                   "zugewiesen")
        if taken and _taken_text(taken):
            message += f"; von {previous[0].revision} übernommen: " + _taken_text(taken)
        todo = materials.to_check(pipeline.product_root(cfg).children_recursive)
        if todo:
            message += f"; {len(todo)} Teile bitte unter „Materialien“ prüfen"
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


# === the running render job (one at a time) and the timer that watches it ===
_job = {"process": None, "log": None, "progress": None, "cancelled": False, 
        "sheet": None, "turntable": False}
SHEET_IMAGE = "Kontaktabzug"        # name of the image in Blender's Image Editor


def is_contact_sheet_job() -> bool:
    """Is the running (or last) job a contact sheet? - for the panel."""
    return _job["sheet"] is not None


def is_turntable_job() -> bool:
    """Is the running (or last) job a turntable? - for the panel."""
    return _job["turntable"]


def contact_sheet_file(scene: bpy.types.Scene) -> Path | None:
    """Where the contact sheet of the open project is written (None: no project.)"""
    info = project.read_info(scene)
    if info is None or not bpy.data.filepath:
        return None
    name = config.get()["naming"]["contact_sheet_file"].format(**info)
    return Path(bpy.data.filepath).parent / name


def render_state():
    """(is a job running?, last Progress or None) - for the panel."""
    return _job["process"] is not None, _job["progress"]


def redraw_3d_views() -> None:
    """Redraw every 3D view, so the panel shows the new progress."""
    for window in bpy.context.window_manager.windows:
        for area in window.screen.areas:
            if area.type == "VIEW_3D":
                area.tag_redraw()


def _poll_job():
    """Timer: read the log, redraw the 3D views; stop once the second Blender has 
    ended."""
    _job["progress"] = job.read_progress(_job["log"])
    redraw_3d_views()
    process = _job["process"]
    if process.poll() is None:
        return 1.0                      # still running: call again in 1s
    p = _job["progress"]
    if _job["cancelled"]:
        _job["progress"] = job.Progress("cancelled", p.done, p.total, "Abgebrochen")
    elif process.returncode != 0 and p.state != "error":
        _job["progress"] = job.Progress("error", p.done, p.total, 
        f"Blender beendet mit Code {process.returncode}")
    _job["process"] = None
    if _job["progress"].state == "done" and _job["sheet"]:
        image_window.show_image(_job["sheet"], SHEET_IMAGE)     # pops up by itself
    return None                         # stop the timer


# === can a job start? (shared by the render and the contact sheet button) ===
def _can_start(context) -> bool:
    """No job running, the project file is saved and knows its article number."""
    return (_job["process"] is None and bpy.data.filepath != ""
            and project.read_info(context.scene) is not None)


# === start a job in a second Blender and watch it with the timer ===
def _start_job(context, fields: dict, sheet: str | None = None) -> None:
    """Save the project, write the job file (article, revision, log + `fields`) and
    start the second Blender. `sheet`: path of the contact sheet, if this job makes 
    one."""
    cfg = config.get()
    info = project.read_info(context.scene)
    bpy.ops.wm.save_mainfile()          # the second Blender reads the file from disk
    folder = Path(bpy.data.filepath).parent
    log_path = folder / cfg["render"]["log_file"]
    log_path.unlink(missing_ok=True)    # an old log would look like "done" at once
    data = {"article": info["article"], "revision": info["revision"],
            "log": str(log_path), **fields}
    _job.update(process=job.start(bpy.data.filepath, data,
                                  str(folder / cfg["render"]["job_file"])),
                log=str(log_path), progress=job.Progress("starting", 0, 0, ""),
                cancelled=False, sheet=sheet, turntable="turntable" in fields
                or "turntable_preview" in fields)
    bpy.app.timers.register(_poll_job, first_interval=1.0, persistent=True) 


# === rendering: start the render job in a second Blender ===
class DISRENDER_OT_render(bpy.types.Operator):
    """Alle Bilder des Projekts in einer zweiten Blender-Instanz im Hintergrund 
    rendern"""
    bl_idname = "dis_render.render"
    bl_label = "Rendern"
    
    cut_only: bpy.props.BoolProperty(options={"SKIP_SAVE"})     # only the cut views
    turntable: bpy.props.BoolProperty(options={"SKIP_SAVE"})    # the turntable instead

    @classmethod
    def description(cls, context, properties):
        if properties.cut_only:
            return "Nur die Schnittbilder des Projekts rendern (je Hintergrund ein Bild)"
        if properties.turntable:
            return (f"Eine Umdrehung des Produkts rendern "
                    f"({config.get()['turntable']['frames']} Bilder) und als Video "
                    "speichern. Dauer meist > 1 h. Ein abgebrochener Turntable "
                    "wird fortgesetzt, wenn sich nichts geändert hat")
        return " ".join(cls.__doc__.split())        # docstring without line breaks

    @classmethod
    def poll(cls, context):
        from . import batch
        return _can_start(context) and not batch.running()  # one big render at a time

    def execute(self, context):
        output = Path(bpy.data.filepath).parent / config.get()["folders"]["output"]
        fields = {"out_dir": str(output)}
        if self.cut_only:
            fields["cut_only"] = True
        if self.turntable:
            fields["turntable"] = True
        _start_job(context, fields)
        self.report({"INFO"}, "Turntable-Rendern gestartet" if self.turntable 
                    else "Schnitt-Rendern gestartet" if self.cut_only
                    else "Rendern gestartet")
        return {"FINISHED"}


# === cancel: stop the running render job ===
class DISRENDER_OT_cancel_render(bpy.types.Operator):
    """Laufendes Rendern abbrechen (fertige Bilder bleiben erhalten)"""
    bl_idname = "dis_render.cancel_render"
    bl_label = "Abbrechen"

    @classmethod
    def poll(cls, context):
        return _job["process"] is not None


    def execute(self, context):
        _job["cancelled"] = True
        _job["process"].terminate()
        return {"FINISHED"}


# === contact sheet: all cameras small with one background, shown as one image ===
class DISRENDER_OT_contact_sheet(bpy.types.Operator):
    """Alle Kameras klein mit grauem Hintergrund rendern und als einen Kontaktabzug 
    zeigen."""
    bl_idname = "dis_render.contact_sheet"
    bl_label = "Kontaktabzug"

    @classmethod
    def poll(cls, context):
        return _can_start(context)


    def execute(self, context):
        r = config.get()["render"]
        sheet = str(contact_sheet_file(context.scene))
        _start_job(context, {"contact_sheet": sheet, "background": r["preview_background"],
                             "resolution_percent": r["preview_resolution_percent"],
                             "samples": r["preview_samples"], "persistent_data": True},
                    sheet=sheet)
        self.report({"INFO"}, "Kontaktabzug gestartet")
        return {"FINISHED"}


# === turntable preview: a few angles as one image, before the long render ===
class DISRENDER_OT_turntable_preview(bpy.types.Operator):
    """Den Turntable aus einigen Winkeln klein rendern und als ein Bild zeigen, um
    Rahmung und Hintergrund vor dem langen Rendern zu prüfen"""
    bl_idname = "dis_render.turntable_preview"
    bl_label = "Turntable-Vorschau"

    @classmethod
    def poll(cls, context):
        return _can_start(context)

    def execute(self, context):
        cfg = config.get()
        info = project.read_info(context.scene)
        name = cfg["naming"]["turntable_preview_file"].format(**info)
        sheet = str(Path(bpy.data.filepath).parent / name)
        _start_job(context, {"turntable_preview": sheet,
                             "samples": cfg["render"]["preview_samples"]}, sheet=sheet)
        self.report({"INFO"}, "Turntable-Vorschau gestartet")
        return {"FINISHED"}


# === show the last contact sheet again (e.g. after closing its window) ===
class DISRENDER_OT_show_contact_sheet(bpy.types.Operator):
    """Den letzten Kontaktabzug des Projekts in einem eigenen Fenster zeigen."""
    bl_idname = "dis_render.show_contact_sheet"
    bl_label = "Kontaktabzug zeigen"

    @classmethod
    def poll(cls, context):
        path = contact_sheet_file(context.scene)
        return path is not None and path.is_file()


    def execute(self, context):
        if not image_window.show_image(str(contact_sheet_file(context.scene)), SHEET_IMAGE):
            self.report({"ERROR"}, "Kein Fenster für den Kontaktabzug gefunden")
            return {"CANCELLED"}
        return {"FINISHED"}


_classes = (DISRENDER_OT_new_project, DISRENDER_OT_turn_product, DISRENDER_OT_render,
            DISRENDER_OT_contact_sheet, DISRENDER_OT_show_contact_sheet, 
            DISRENDER_OT_turntable_preview, DISRENDER_OT_cancel_render)


def register():
    for cls in _classes:
        bpy.utils.register_class(cls)


def unregister():
    if bpy.app.timers.is_registered(_poll_job):
        bpy.app.timers.unregister(_poll_job)
    for cls in reversed(_classes):
        bpy.utils.unregister_class(cls)
        