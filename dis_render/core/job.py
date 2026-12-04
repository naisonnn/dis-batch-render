"""Render job in a separate background Blender process (docs/DESIGN.md §10): the add-on
writes a job file and starts `blender -b <project.blend> ... -- <job.json>`; main() runs
inside that process and reports progress line by line in a log file."""

# === imports ===
import json
import re
import subprocess
import sys
import tempfile
import traceback
from dataclasses import dataclass

import bpy

from . import config, contact_sheet, render


# === contact sheet: render into a temporary folder, then one labelled image ===
def _contact_sheet(scene: bpy.types.Scene, cfg: dict, job: dict, log) -> list[str]:
    """Render every enabled camera with the job's background into a temporary folder
    and compose the images into job["contact_sheet"]. Returns the rendered paths
    (already deleted again)."""
    with tempfile.TemporaryDirectory() as tmp:
        written = render.render_all(scene, cfg, tmp, job["article"], 
                                    job["revision"], log=log)
        labels = [c["suffix"] for c in cfg["cameras"] if c["enabled"]]
        contact_sheet.compose(list(zip(labels, written)), job["contact_sheet"])
    log(f"sheet: {job['contact_sheet']}")
    return written


# === run the job: called inside the background Blender process ===
def main(argv: list[str] | None = None) -> None:
    """Read the job file named after "--" on the command line and render the open
    project."""
    argv = sys.argv[sys.argv.index("--") + 1:] if argv is None else argv
    with open(argv[0], encoding="utf-8") as f:
        job = json.load(f)
    with open(job["log"], "w", encoding="utf-8") as log_file:
        def log(line: str) -> None:
            print(line)
            log_file.write(line + "\n")
            log_file.flush()                # the add-on reads the file while we render
        try:
            cfg = config.load_config()
            scene = bpy.context.scene
            log(f"file: {bpy.data.filepath}")
            log(f"device: {render.setup_device(scene, cfg['render'])}")
            if "resolution_percent" in job: # optional overrides, e.g. for a quick preview
                scene.render.resolution_percentage = job["resolution_percent"]
            if "samples" in job:
                scene.cycles.samples = job["samples"]
            if "background" in job:         # only this one, e.g. Grey (contact sheet)
                cfg["backgrounds"] = [b for b in cfg["backgrounds"]
                                      if b["name"] == job["background"]]
                if not cfg["backgrounds"]:
                    raise ValueError(f"Unknown background {job['background']!r}")
            # keep the scene in the renderer between images: much faster previews
            scene.render.use_persistent_data = job.get("persistent_data", False)
            if "contact_sheet" in job:
                written = _contact_sheet(scene, cfg, job, log)
            else:
                written = render.render_all(
                    scene, cfg, job["out_dir"], job["article"], job["revision"],
                    overwrite=job.get("overwrite", cfg["render"]["overwrite_existing"]),
                    log=log
                )
            log(f"done: {len(written)} images")
        except Exception:
            log("error: " + traceback.format_exc())
            raise


# === start a render job in a separate background Blender (called by the add-on) ===
def start(blend: str, job: dict, job_path: str) -> subprocess.Popen:
    """Write `job` to job_path and start `blender -b <blend>` running main() on it.
    Returns at once; the caller watches job["log"] and process.poll()."""
    with open(job_path, "w", encoding="utf-8") as f:
        json.dump(job, f, indent=2)
    root = str(config.PACKAGE_DIR.parent)   # folder that contains the add-on package
    expr = (f"import sys, importlib; sys.path.insert(0, {root!r}); "
            f"importlib.import_module({__name__!r}).main()")
    return subprocess.Popen(
        [bpy.app.binary_path, "-b", blend, "--python-exit-code", "1",
         "--python-expr", expr, "--", job_path],
         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,      # progress -> log file
         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))  # no console window (Windows)


# === progress of a render job, read from its log file (for the panel) ===
@dataclass
class Progress:
    state: str          # "starting", "running", "done" or "error"
    done: int           # images finished (or skipped) so far
    total: int          # images in this job; 0 until the first image is through
    message: str        # last log line, or the error itself


_STEP = re.compile(r"\[(\d+)/(\d+)\] ")


def read_progress(log_path) -> Progress:
    try:
        with open(log_path, encoding="utf-8") as f:
            lines = [line.rstrip() for line in f if line.strip()]
    except FileNotFoundError:
        return Progress("starting", 0, 0, "")
    done = total = 0
    for line in lines:
        match = _STEP.match(line)
        if match:
            done, total = int(match.group(1)), int(match.group(2))
    if any(line.startswith("error:") for line in lines):
        return Progress("error", done, total, lines[-1])
    if lines and lines[-1].startswith("done:"):
        return Progress("done", done, total, lines[-1])
    return Progress("running" if lines else "starting", done, total, 
                    lines[-1] if lines else "")