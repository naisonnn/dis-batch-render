"""Batch rendering (docs/DESIGN.md §10): a dialog lists every project file below the
root folder, the ticked ones are rendered one after another in a second Blender. Its
box in the panel shows progress and "Abbrechen". Started with "Nach dem Schließen von
Blender weiterrendern", it outlives Blender and a restarted Blender finds it again;
closing Blender ends it."""

# === imports ===
import atexit
from pathlib import Path

import bpy

from ..core import config, job, project, setup, sidecar
from . import operators


# the running (or last) batch: process id, its log, does it outlive Blender?
_batch = {"pid": 0, "log": None, "keep_running": False, "progress": None}


def running() -> bool:
    return _batch["pid"] != 0


# === the timer that watches the batch ===
def _poll_batch():
    """Timer: read the log, redraw the panel; stop once the batch process has ended."""
    _batch["progress"] = p = job.read_progress(_batch["log"])
    operators.redraw_3d_views()
    if job.process_alive(_batch["pid"]):
        return 1.0                          # still running: again in 1 s
    if p.state not in ("done", "error"):    # ended without its last line
        p.state = "cancelled"
    _batch["pid"] = 0
    return None                             # stop the timer


def _watch(pid: int, log: str, keep_running: bool) -> None:
    _batch.update(pid=pid, log=log, keep_running=keep_running,
                  progress=job.read_progress(log))
    if not bpy.app.timers.is_registered(_poll_batch):
        bpy.app.timers.register(_poll_batch, first_interval=1.0, persistent=True)


# === after a restart: show the last batch, follow it if it is still running ===
def _attach() -> None:
    log = job.batch_folder() / config.get()["render"]["batch_log_file"]
    if not log.is_file():
        return
    p = job.read_progress(log)
    if p.pid and p.state in ("starting", "running") and job.process_alive(p.pid):
        _watch(p.pid, str(log), keep_running=True)
    else:
        _batch.update(log=str(log), progress=p)
        if p.state not in ("done", "error"):
            p.state = "cancelled"


# === Blender closes: end the batch, unless it was started to keep running ===
def _stop_at_exit() -> None:
    if running() and not _batch["keep_running"]:
        job.stop(_batch["pid"])


# === one row of the dialog's list ===
class DISRENDER_PG_batch_project(bpy.types.PropertyGroup):
    name: bpy.props.StringProperty()    # project folder - shown, and the list's filter
    blend: bpy.props.StringProperty()
    article: bpy.props.StringProperty()
    revision: bpy.props.StringProperty()
    images: bpy.props.StringProperty()  # e.g. "12/32" images already there
    selected: bpy.props.BoolProperty()


class DISRENDER_UL_batch_projects(bpy.types.UIList):
    def draw_item(self, context, layout, data, item, icon, active_data, active_propname):
        self.use_filter_show = True     # search field always open
        row = layout.row()
        row.prop(item, "selected", text="")
        split = row.split(factor=0.85)
        split.label(text=item.name)
        split.label(text=item.images)


# === the dialog: tick projects, start the batch ===
class DISRENDER_OT_batch_render(bpy.types.Operator):
    """Mehrere Projekte nacheinander in einer zweiten Blender-Instanz rendern"""
    bl_idname = "dis_render.batch_render"
    bl_label = "Stapel rendern"

    projects: bpy.props.CollectionProperty(type=DISRENDER_PG_batch_project)
    index: bpy.props.IntProperty()      # active row (template_list needs one)
    images: bpy.props.BoolProperty(
        name="Bilder rendern", default=True,
        description="Alle Bilder der Projekte, auch die Schnittbilder")
    turntables: bpy.props.BoolProperty(
        name="Turntables rendern",
        description="Pro Projekt ein Turntable mit seinen Einstellungen, Dauer meist "
                    "> 1 h. Ein abgebrochener wird fortgesetzt.")
    skip_existing: bpy.props.BoolProperty(
        name="Vorhandene Medien überspringen",
        description="Nur fehlende Bilder und Turntables rendern, z.B. um einen "
                "abgebrochenen Stapel fortzusetzen")
    keep_running: bpy.props.BoolProperty(
        name="Nach dem Schließen von Blender weiterrendern",
        description="Der Stapel rendert auch ohne Blender weiter; beim nächsten Start "
                "zeigt das Panel ihn wieder an")


    @classmethod
    def poll(cls, context):
        return not running() and not operators.render_state()[0]


    def invoke(self, context, event):
        cfg = config.get()
        try:
            setup.require_folder(cfg)
        except ValueError as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        self.projects.clear()
        for found in project.find_projects(cfg):
            row = self.projects.add()
            row.name = found.blend.parent.name
            row.blend, row.article, row.revision = (str(found.blend), found.article,
                                                    found.revision)
            suffix = sidecar.format_suffix(cfg, found)      # 1:1 projects: their own names
            row.images = "{}/{}".format(*project.image_count(
                cfg, found, suffix, sidecar.cut_camera(cfg, found)))
        return context.window_manager.invoke_props_dialog(
            self, width=700, confirm_text="Stapel starten"
        )


    def draw(self, context):
        layout = self.layout
        layout.label(text=f"Projekte unter {config.get()['paths']['rendering_root']} "
                           "ankreuzen (rechts: vorhandene Bilder):")
        layout.template_list("DISRENDER_UL_batch_projects", "", self, "projects",
                             self, "index", rows=12)
        row = layout.row()
        row.prop(self, "images")
        row.prop(self, "turntables")
        layout.prop(self, "skip_existing")
        layout.prop(self, "keep_running")


    def execute(self, context):
        chosen = [p for p in self.projects if p.selected]
        if not chosen:
            self.report({"ERROR"}, "Kein Projekt angekreuzt")
            return {"CANCELLED"}
        if not (self.images or self.turntables):
            self.report({"ERROR"}, "Bitte „Bilder rendern“ oder „Turntables rendern“ "
                                   "ankreuzen")
            return {"CANCELLED"}
        if bpy.data.filepath and any(Path(p.blend) == Path(bpy.data.filepath)
                                      for p in chosen):
            bpy.ops.wm.save_mainfile()      # the batch reads the files from disk
        
        cfg = config.get()
        folder = job.batch_folder()
        log = folder / cfg["render"]["batch_log_file"]
        log.unlink(missing_ok=True)         # an old log would look like "done" at once
        data = {"log": str(log), "overwrite": not self.skip_existing,
                "images": self.images, "turntables": self.turntables,
                "projects": [{"blend": p.blend, "article": p.article,
                              "revision": p.revision,
                              "out_dir": str(Path(p.blend).parent
                                             / cfg["folders"]["output"])}
                            for p in chosen]}
        process = job.start(None, data, str(folder / cfg["render"]["batch_job_file"]))
        _watch(process.pid, str(log), self.keep_running)
        self.report({"INFO"}, f"Stapel mit {len(chosen)} Projekten gestartet")
        return {"FINISHED"}


# === cancel the batch ===
class DISRENDER_OT_cancel_batch(bpy.types.Operator):
    """Stapel abbrechen (fertige Bilder bleiben erhalten)"""
    bl_idname = "dis_render.cancel_batch"
    bl_label = "Stapel abbrechen"

    @classmethod
    def poll(cls, context):
        return running()


    def execute(self, context):
        job.stop(_batch["pid"])
        return {"FINISHED"}


# === the batch's box in the panel ===
def draw(layout) -> None:
    box = layout.box()
    box.label(text="Stapel", icon="RENDERLAYERS")
    p = _batch["progress"]
    if running():
        if p.projects:
            part = p.done / p.total if p.total else 0.0
            box.label(text=f"Projekt {p.project} von {p.projects}:")
            box.label(text=p.name)
            box.progress(factor=(p.project - 1 + part) / p.projects, type="BAR",
                         text=("Turntable: " if p.turntable else "")
                                + f"{p.done} von {p.total} Bildern" if p.total
                         else "Vorbereitung …")
        else:
            box.progress(factor=0.0, type="BAR", text="Vorbereitung …")
        if _batch["keep_running"]:
            box.label(text="Läuft auch ohne Blender weiter", icon="INFO")
        box.operator("dis_render.cancel_batch", icon="CANCEL")
        return
    box.operator("dis_render.batch_render", text="Stapel rendern …", icon="RENDERLAYERS")
    if p is None:
        return
    if p.state == "done":
        ok = p.projects - p.failed
        box.label(text=f"Stapel fertig: {ok} von {p.projects} Projekten",
                  icon="ERROR" if p.failed else "CHECKMARK")
    elif p.state == "cancelled":
        where = f" bei Projekt {p.project} von {p.projects}" if p.projects else ""
        box.label(text=f"Stapel abgebrochen{where}", icon="CANCEL")
    else:
        box.label(text=f"Stapel-Fehler: {p.message}", icon="ERROR")
    if p.failed or p.state != "done":
        op = box.operator("wm.path_open", text="Protokoll öffnen", icon="TEXT")
        op.filepath = _batch["log"]


_classes = (DISRENDER_PG_batch_project, DISRENDER_UL_batch_projects,
            DISRENDER_OT_batch_render, DISRENDER_OT_cancel_batch)


def register():
    for cls in _classes:
        bpy.utils.register_class(cls)
    atexit.register(_stop_at_exit)
    _attach()


def unregister():
    atexit.unregister(_stop_at_exit)
    if bpy.app.timers.is_registered(_poll_batch):
        bpy.app.timers.unregister(_poll_batch)
    for cls in reversed(_classes):
        bpy.utils.unregister_class(cls)