"""Is this PC ready for the tool? STEP Importer, rendering folder, graphics card and
product catalog, each as one line for the panel (German). Only looks, changes nothing;
too slow for UI draw code (network drives)."""

# === imports ===
import tempfile
from dataclasses import dataclass
from pathlib import Path

import bpy

from . import catalog, importer


OK, WARNING, ERROR = "ok", "warning", "error"       # error: no new project possible


@dataclass
class Check:
    key: str        # "importer", "importer_off", "folder", "gpu" or "catalog"
    level: str      # OK, WARNING or ERROR
    text: str


# === the four checks ===
def check_importer(cfg: dict) -> Check:
    module = cfg["importer"]["module"]
    if importer.is_available(module):
        return Check("importer", OK, "STEP Importer: bereit")
    if importer.is_installed(module):
        return Check("importer_off", ERROR, "STEP Importer ist ausgeschaltet")
    return Check("importer", ERROR, "STEP Importer fehlt")


def check_folder(cfg: dict) -> Check:
    if not cfg["paths"]["rendering_root"]:      # Path("") would be the current folder
        return Check("folder", ERROR, "Rendering-Ordner fehlt noch")
    root = Path(cfg["paths"]["rendering_root"])
    try:
        if not root.is_dir():
            return Check("folder", ERROR, f"Rendering-Ordner fehlt: {root}")
        with tempfile.TemporaryFile(dir=root):          # may we write? gone again at once
            pass
    except OSError:
        return Check("folder", ERROR, f"Kein Schreibrecht: {root}")
    return Check("folder", OK, f"Rendering-Ordner: {root}")


def check_gpu(cfg: dict) -> Check:
    cycles = bpy.context.preferences.addons.get("cycles")
    for device_type in cfg["render"]["device_order"]:
        if cycles is None or device_type == "CPU":
            continue
        for device in cycles.preferences.get_devices_for_type(device_type):
            if device.type == device_type:              # the list contains the CPU as well
                return Check("gpu", OK, f"Grafikkarte: {device.name}")
    return Check("gpu", WARNING, "Keine passende Grafikkarte: Rendern dauert lange")


def check_catalog(cfg: dict) -> Check:
    candidates = cfg["paths"]["catalog"]
    if not candidates:                              # works without: typed by hand
        return Check("catalog", OK, "Produktkatalog: nicht eingestellt")
    file = catalog.find_file(candidates)
    if file is None:
        return Check("catalog", WARNING, "Produktkatalog nicht erreichbar")
    return Check("catalog", OK, f"Produktkatalog: {file.name}")


# === the folder for everything that needs it ===
def require_folder(cfg: dict) -> str:
    """The rendering folder; a ValueError sends the user to the setup without one."""
    check = check_folder(cfg)
    if check.level == ERROR:
        raise ValueError(f"{check.text} – bitte oben im Panel unter „Einrichtung …“ "
                         "einstellen")
    return cfg["paths"]["rendering_root"]


def check_all(cfg: dict) -> list[Check]:
    return [check_importer(cfg), check_folder(cfg), check_gpu(cfg), check_catalog(cfg)]
