"""Render job in a separate background Blender process (docs/DESIGN.md §10): the add-on
writes a job file and starts `blender -b <project.blend> ... -- <job.json>`; main() runs
inside that process and reports progress line by line in a log file.
A batch job names several project files instead; the process opens them one after
another."""

# === imports ===
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import traceback
from dataclasses import dataclass
from pathlib import Path

import bpy

from . import config, contact_sheet, cut, render, turntable


# === contact sheet: render into a temporary folder, then one labelled image ===
def _contact_sheet(scene: bpy.types.Scene, cfg: dict, job: dict, log) -> list[str]:
    """Render every enabled camera with the job's background into a temporary folder
    and compose the images into job["contact_sheet"]. Returns the rendered paths
    (already deleted again)."""
    with tempfile.TemporaryDirectory() as tmp:
        written = render.render_all(scene, cfg, tmp, job["article"], 
                                    job["revision"], log=log)
        labels = [c["suffix"] for c in cfg["cameras"] if c["enabled"]]
        settings = cut.read(scene)
        if settings:            # the cut comes last
            labels.append(f"{settings['camera']} Cut")
        contact_sheet.compose(list(zip(labels, written)), job["contact_sheet"])
    log(f"sheet: {job['contact_sheet']}")
    return written


# === settings of the open file for this job ===
def _setup(scene: bpy.types.Scene, cfg: dict, job: dict, log) -> None:
    """GPU, then the job's optional overrides (e.g. small and fast for a preview)."""
    log(f"device: {render.setup_device(scene, cfg['render'])}")
    if "resolution_percent" in job:
        scene.render.resolution_percentage = job["resolution_percent"]
    if "samples" in job:
        scene.cycles.samples = job["samples"]
    # keep the scene in the renderer between images: much faster (docs/DESIGN.md §10)
    scene.render.use_persistent_data = job.get("persistent_data",
                                               cfg["render"]["persistent_data"])


# === batch: open the project files one after another and render each ===
def _batch(cfg: dict, job: dict, log) -> tuple[int, int]:
    """Render every project in job["projects"]: its images (job["images"], default True)
    and its turntable (job["turntables"], default False). A project that fails
    is logged and skipped, the batch goes on. Returns (images written, failed
    projects)."""
    images = failed = 0
    projects = job["projects"]
    overwrite = job.get("overwrite", cfg["render"]["overwrite_existing"])
    for i, p in enumerate(projects, start=1):
        log(f"project [{i}/{len(projects)}] {p['blend']}")
        try:
            bpy.ops.wm.open_mainfile(filepath=p["blend"])
            scene = bpy.context.scene
            _setup(scene, cfg, job, log)
            if job.get("images", True):
                written = render.render_all(scene, cfg, p["out_dir"], p["article"],
                                            p["revision"], overwrite, log)
                images += len(written)
            if job.get("turntables"):
                turntable.render_turntable(scene, cfg, os.path.dirname(p["blend"]),
                                           p["article"], p["revision"], log, overwrite)
        except Exception as error:
            failed += 1
            log(traceback.format_exc().rstrip())    # details for "Protokoll öffnen"
            log(f"project error: {error_text(error)}")
    return images, failed


# === readable text of an error, for the panel and the log ===
def error_text(error: BaseException) -> str:
    """Our own messages (ValueError, OSError, RuntimeError) as they are; anything
    unexpected with its type - "KeyError: 'revision'" says more than "'revision'"."""
    if isinstance(error, (ValueError, OSError, RuntimeError)) and str(error):
        return str(error)
    return f"{type(error).__name__}: {error}"


# === run the job: called inside the background Blender process ===
def main(argv: list[str] | None = None) -> None:
    """Read the job file named after "--" on the command line and render the open
    project, or every project of a batch."""
    argv = sys.argv[sys.argv.index("--") + 1:] if argv is None else argv
    with open(argv[0], encoding="utf-8") as f:
        job = json.load(f)
    with open(job["log"], "w", encoding="utf-8") as log_file:
        def log(line: str) -> None:
            print(line)
            log_file.write(line + "\n")
            log_file.flush()                # the add-on reads the file while we render
        try:
            log(f"pid: {os.getpid()}")      # lets a restarted Blender find the batch
            cfg = config.load_config()
            if "background" in job:         # only this one, e.g. Grey (contact sheet)
                cfg["backgrounds"] = [b for b in cfg["backgrounds"]
                                      if b["name"] == job["background"]]
                if not cfg["backgrounds"]:
                    raise ValueError(f"Unbekannter Hintergrund „{job['background']}“")
            if "projects" in job:
                images, failed = _batch(cfg, job, log)
                log(f"done: {len(job['projects'])} projects, {images} images, "
                    f"{failed} failed")
                return
            scene = bpy.context.scene
            log(f"file: {bpy.data.filepath}")
            _setup(scene, cfg, job, log)
            if "turntable_preview" in job:
                turntable.render_preview(scene, cfg, job["turntable_preview"], log)
                log("done: preview")
                return
            if "contact_sheet" in job:
                written = _contact_sheet(scene, cfg, job, log)
            elif job.get("turntable"):
                videos = turntable.render_turntable(
                    scene, cfg, os.path.dirname(bpy.data.filepath), job["article"],
                    job["revision"], log=log)
                log(f"done: {len(videos)} videos")
                return
            else:
                written = render.render_all(
                    scene, cfg, job["out_dir"], job["article"], job["revision"],
                    overwrite=job.get("overwrite", cfg["render"]["overwrite_existing"]),
                    log=log, cut_only=job.get("cut_only", False)
                )
            log(f"done: {len(written)} images")
        except Exception as error:
            log(traceback.format_exc().rstrip())    # details for the log file
            log("error: " + error_text(error))      # last line: shown in the panel
            raise


# === start a render job in a separate background Blender (called by the add-on) ===
def start(blend: str | None, job: dict, job_path: str) -> subprocess.Popen:
    """Write `job` to job_path and start `blender -b <blend>` running main() on it.
    `blend` None: no file (a batch opens its files itself).
    Returns at once; the caller watches job["log"] and process.poll()."""
    with open(job_path, "w", encoding="utf-8") as f:
        json.dump(job, f, indent=2)
    root = str(config.PACKAGE_DIR.parent)   # folder that contains the add-on package
    expr = (f"import sys, importlib; sys.path.insert(0, {root!r}); "
            f"importlib.import_module({__name__!r}).main()")
    blend_arg = [blend] if blend else []
    return subprocess.Popen(
        [bpy.app.binary_path, "-b", *blend_arg, "--python-exit-code", "1",
         "--python-expr", expr, "--", job_path],
         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,      # progress -> log file
         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))  # no console window (Windows)


# === is a process still running? end it (by its id, e.g. after a restart) ===
def process_alive(pid: int) -> bool:
    """Windows only: ask the system for the process's exit code."""
    import ctypes
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.OpenProcess(0x1000, False, pid)   # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return False                                    # no such process (any more)
    code = ctypes.c_ulong()
    kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
    kernel32.CloseHandle(handle)
    return code.value == 259                            # STILL_ACTIVE


def stop(pid: int) -> None:
    """End the process at once (Windows: like Popen.terminate)."""
    if process_alive(pid):
        os.kill(pid, signal.SIGTERM)


# === where the batch's job file and log live ===
def batch_folder() -> Path:
    """The extension's user folder (survives restarts and updates), or a folder in
    the temp directory when running outside an installed extension (tests)."""
    user = config.user_config_file()
    folder = user.parent if user else Path(tempfile.gettempdir()) / "dis_render"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


# === progress of a render job, read from its log file (for the panel) ===
@dataclass
class Progress:
    state: str          # "starting", "running", "done" or "error"
    done: int           # images finished (or skipped) so far (in a batch: this project)
    total: int          # images in this job; 0 until the first image is through
    message: str        # last log line, or the error itself
    pid: int = 0        # process that writes the log (0: not written yet)
    project: int = 0    # batch: number of the project being rendered, from 1
    projects: int = 0   # batch: projects in the batch (0: no batch)
    name: str = ""      # batch: file name of that project, without .blend
    failed: int = 0     # batch: projects that failed so far
    turntable: bool = False     # the images counted are those of a turntable


_STEP = re.compile(r"\[(\d+)/(\d+)\] ")
_PROJECT = re.compile(r"project \[(\d+)/(\d+)\] (.*)")


def read_progress(log_path) -> Progress:
    try:
        with open(log_path, encoding="utf-8") as f:
            lines = [line.rstrip() for line in f if line.strip()]
    except FileNotFoundError:
        return Progress("starting", 0, 0, "")
    p = Progress("running" if lines else "starting", 0, 0, lines[-1] if lines else "")
    for line in lines:
        project = _PROJECT.match(line)
        step = _STEP.match(line)
        if line.startswith("pid: "):
            p.pid = int(line[5:])
        elif line.startswith("project error:"):
            p.failed += 1
        elif project:
            p.project, p.projects = int(project.group(1)), int(project.group(2))
            p.name = Path(project.group(3)).stem
            p.done = p.total = 0        # images count from 0 again in each project
            p.turntable = False
        elif line.startswith("turntable: "):
            p.done = p.total = 0        # ... and in its turntable
            p.turntable = True
        elif step:
            p.done, p.total = int(step.group(1)), int(step.group(2))
    errors = [line for line in lines if line.startswith("error: ")]
    if errors:
        p.state, p.message = "error", errors[-1][len("error: "):]
    elif lines and lines[-1].startswith("done:"):
        p.state = "done"
    return p