"""Tool configuration: package defaults merged with optional per-machine overrides.

Lookup order (later wins, tables are merged key by key, lists are replaced):
    1. dis_render/config/defaults.toml        company-wide defaults (in the repo)
    2. <extension user dir>/config.toml       per machine, e.g. catalog path
                                              (only when running as installed extension)
    3. file named by $DIS_RENDER_CONFIG       tests, batch jobs
    4. paths passed to load_config()

Does not import bpy at module level, so it also works in plain Python.
"""
# === imports ===
import functools
import os
import tomllib
from pathlib import Path

DEFAULTS_FILE = Path(__file__).resolve().parent.parent / "config" / "defaults.toml"
ENV_VAR = "DIS_RENDER_CONFIG"
PACKAGE_DIR = DEFAULTS_FILE.parent.parent               # the add-on folder (dis_render/)

# === mixing of two configurations ===
def _merge(base: dict, override: dict) -> dict:
    result = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _merge(result[key], value)    # recursion -> mixing also in lower hierarchy levels
        else:
            result[key] = value                         # override value wins (is preferred) over base value
    return result


# === read access on .toml files (e.g. config.toml) ===
def _read(path: Path) -> dict:
    with path.open("rb") as f:  # ``with`` automatically closes file after read access
        return tomllib.load(f)


# === get path to per-machine config file ===
def user_config_file() -> Path | None:
    """Per-machine config inside the extension's user directory, or None when the
    package is not running as an installed extension (e.g. in tests)."""
    package = (__package__ or "").rsplit(".", 1)[0]  # leaves only extension name itself: "bl_ext.<repo>.dis_render"
    if not package.startswith("bl_ext."):
        return None
    import bpy

    # create=True treats the path as a directory, so create the directory only.
    return Path(bpy.utils.extension_path_user(package, create=True)) / "config.toml"


# === actual config loader: reads from file, ===
# TODO: warning - typo in path is ignored
def load_config(*overrides: str | os.PathLike) -> dict: # config order: 1. defaults, 2. user config file, 3. environment variables, 4. passed paths
    cfg = _read(DEFAULTS_FILE)
    candidates = [user_config_file(), os.environ.get(ENV_VAR), *overrides]
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            cfg = _merge(cfg, _read(Path(candidate)))
    return cfg


# === resolve a path from the configuration: relative means inside the add-on folder ===
def package_path(value: str | os.PathLike) -> Path:
    """Absolute paths stay as they are; relative ones are taken from the add-on folder."""
    path = Path(value)
    return path if path.is_absolute() else PACKAGE_DIR / path


# === caching loaded configuration ===
@functools.cache
def get() -> dict:
    """Cached configuration for UI code; call get.cache_clear() after editing the files."""
    return load_config()
