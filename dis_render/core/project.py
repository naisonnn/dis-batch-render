"""Project files: create a product's project from the template; folder and file names
(docs/DESIGN.md §5)."""

# === imports ===
import os
import re
import shutil
from dataclasses import dataclass
from pathlib import Path

import bpy

from . import config

INFO_KEY = "dis_render"     # custom property on the scene that holds the project's data


# === delete the template's placeholder objects (e.g. "Test Monkey") ===
def remove_placeholders(names: list[str]) -> list[str]:
    """Delete these objects from the open file, with their mesh and materials if
    nothing else uses them. Meant for a new project file - the template itself keeps
    them. Returns the names actually removed."""
    removed = []
    for name in names:
        obj = bpy.data.objects.get(name)
        if obj is None:
            continue
        data = obj.data
        materials = {slot.material for slot in obj.material_slots if slot.material}
        bpy.data.objects.remove(obj)                # also unlinks it from all collections
        if data is not None and data.users == 0:    # mesh no longer used by anything
            bpy.data.batch_remove({data})
            # remove also unused materials
        bpy.data.batch_remove({m for m in materials if m.users == 0})
        removed.append(name)
    return removed


# === file name of a final render ===
def render_file_name(naming: dict, article: str, revision: str, background: str,
                     camera: str, format_suffix: str) -> str:
    """Name from cfg["naming"]["render_file"]; background and camera are the configured
    background name and camera suffix, format_suffix the suffix of the image format
    (cfg["output"]["formats"], "" for the template's 16:9 landscape)."""
    return naming["render_file"].format(article=article, revision=revision, 
                                        background=background, camera=camera,
                                        format=format_suffix)


# === which images a project gets ===
def views(cfg: dict) -> list[tuple[dict, dict]]:
    """(camera, background) of every normal image in render order: each enabled camera
    with each background, but no shadow in the view from above."""
    return [(c, b) for c in cfg["cameras"] if c["enabled"]
            for b in backgrounds_for(cfg, c)]


def backgrounds_for(cfg: dict, camera: dict) -> list[dict]:
    """The backgrounds an entry of cfg["cameras"] is rendered with."""
    return [b for b in cfg["backgrounds"]
            if not (b.get("shadow") and camera.get("top_view"))]


# === file name of a cut view (cut.folder inside the output folder) ===
def cut_file_name(naming: dict, article: str, revision: str, background: str,
                  camera: str, format_suffix: str) -> str:
    """Name from cfg["naming"]["cut_file"], like render_file_name."""
    return naming["cut_file"].format(article=article, revision=revision,
                                     background=background, camera=camera,
                                     format=format_suffix)


# === article number, revision, short name stored in the project file ===
def store_info(scene: bpy.types.Scene, article: str, revision: str, 
               short_name: str) -> None:
    scene[INFO_KEY] = {"article": article, "revision": revision, "short_name": short_name}


def read_info(scene: bpy.types.Scene) -> dict | None:
    """The stored project data, or None in a file that was not made by the tool."""
    info = scene.get(INFO_KEY)
    return info.to_dict() if info is not None else None


# === check article number and revision against the configured patterns ===
def check_ids(naming: dict, article: str, revision: str) -> None:
    """Raise ValueError with a readable message if the article number or revision does not
    fit cfg["naming"]."""
    if not re.fullmatch(naming["article_pattern"], article):
        raise ValueError(f"Artikelnummer „{article}“ ist ungültig, "
                         f"Beispiel: {naming['article_example']}")
    if not re.fullmatch(naming["revision_pattern"], revision):
        raise ValueError(f"Revision „{revision}“ ist ungültig, "
                         f"Beispiel: {naming['revision_example']}")


# === category folder of an article ===
def find_category_folder(root, article: str, pattern: str) -> Path | None:
    """The folder under `root` whose name starts with the article's class number
    (cfg["naming"]["category_folder_pattern"]), or None."""
    found = []
    for folder in sorted(Path(root).iterdir()):
        match = re.match(pattern, folder.name)
        if folder.is_dir() and match and match.group(1) == article[:3]:
            found.append(folder)
    if len(found) > 1:
        raise ValueError(f"Mehrere Kategorieordner für {article[:3]}: "
                         + ", ".join(f.name for f in found))
    return found[0] if found else None


# === all paths of a product's project, following the naming scheme ===
@dataclass
class ProjectPaths:
    folder: Path
    blend: Path         # folder / <product-name>.blend
    output: Path        # folder / Medien-Output (final images)
    objects: Path       # folder / Objekt-Files (.STEP, .PDF)
    sequences: Path     # folder / Render (image sequences for videos)


def project_paths(cfg: dict, category_folder, article: str, revision: str,
                   short_name: str) -> ProjectPaths:
    """Paths of the project after cfg["naming"] and cfg["folders"]; checks article
    number, revision and short name first (ValueError)."""
    naming, folders = cfg["naming"], cfg["folders"]
    check_ids(naming, article, revision)
    if not re.fullmatch(naming["short_name_pattern"], short_name):
        raise ValueError(f"Kurzname „{short_name}“ ist ungültig, "
                         f"Beispiel: {naming['short_name_example']}")
    folder = Path(category_folder) / naming["project_folder"].format(
        article=article, revision=revision, short_name=short_name)
    return ProjectPaths(
        folder=folder,
        blend=folder / naming["blend_file"].format(article=article, revision=revision),
        output=folder / folders["output"],
        objects=folder / folders["objects"],
        sequences=folder / folders["sequences"])


# === create a new project from the template (D17) ===
def create_project(cfg: dict, paths: ProjectPaths, step_file, 
                   overwrite: bool = False) -> Path:
    """Create the folders, copy the .STEP file into Objekt-Files, load the template, 
    save it at one as the project file and only then change it (D17) - the template
    on the disk is never written. An existing project file raises FileExistsError
    unless `overwrite`. 
    Returns the .STEP file inside the project."""
    if not Path(step_file).is_file():
        raise FileNotFoundError(f"STEP-Datei nicht gefunden: {step_file}")
    if paths.blend.exists() and not overwrite:
        raise FileExistsError(f"Projektdatei gibt es schon: {paths.blend}")
    for folder in (paths.output, paths.objects, paths.sequences):
        folder.mkdir(parents=True, exist_ok=True)
    step_copy = paths.objects / Path(step_file).name
    if not (step_copy.exists() and os.path.samefile(step_file, step_copy)):
        shutil.copy2(step_file, step_copy)
    bpy.ops.wm.open_mainfile(filepath=str(config.package_path(cfg["paths"]["template"])))
    bpy.ops.wm.save_as_mainfile(filepath=str(paths.blend))
    # from here on, saving hits the project
    remove_placeholders(cfg["template"]["placeholder_objects"])
    bpy.ops.wm.save_mainfile()
    return step_copy


# === file names of all final images of a product ===
def render_file_names(cfg: dict, article: str, revision: str,
                      format_suffix: str = "", cut_camera: str = "") -> list[str]:
    """Every image of views(cfg), in render order, relative to the output
    folder; with a cut camera the cut views at the end (in the folder cut.folder)."""
    names = [render_file_name(cfg["naming"], article, revision, b["name"], c["suffix"],
                              format_suffix)
            for c, b in views(cfg)]
    if cut_camera:
        cam_cfg = next(c for c in cfg["cameras"] if c["suffix"] == cut_camera)
        names += [f"{cfg['cut']['folder']}/" + cut_file_name(
                    cfg["naming"], article, revision, b["name"], cut_camera, 
                    format_suffix) for b in backgrounds_for(cfg, cam_cfg)]
    return names


# === project files below the martketing folder (for the batch) ===
@dataclass
class ProjectFile:
    blend: Path     # <category>/<project folder>/<article_revision>.blend
    article: str
    revision: str


def blend_name_pattern(naming: dict) -> re.Pattern:
    """Regex for project file names after naming["blend_file"], with the groups
    "article" and "revision" (their patterns without ^ and $)."""
    pattern = re.escape(naming["blend_file"])
    for key in ("article", "revision"):
        group = f"(?P<{key}>{naming[key + '_pattern'].strip('^$')})"
        pattern = pattern.replace(re.escape("{" + key + "}"), group)
    return re.compile(pattern)


def find_projects(cfg: dict, root=None) -> list[ProjectFile]:
    """All project files <category>/<project>/<blend_file> below `root` (default:
    paths.marketing_root), sorted by path. Article number and revision come from the
    file name, so projects made by hand count too."""
    pattern = blend_name_pattern(cfg["naming"])
    root = Path(root or cfg["paths"]["marketing_root"])
    found = []
    for blend in sorted(root.glob("*/*/*.blend")):
        match = pattern.fullmatch(blend.name)
        if match:
            found.append(ProjectFile(blend, match["article"], match["revision"]))
    return found


# === how many final images a project already has ===
def image_count(cfg: dict, found: ProjectFile, format_suffix: str = "",
                cut_camera: str = "") -> tuple[int, int]:
    """(images already in its output folder, images a full render makes) - for the
    image format with this file name suffix and the cut views of this camera ("" = no
    cut)."""
    names = render_file_names(cfg, found.article, found.revision, format_suffix,
                              cut_camera)
    output = found.blend.parent / cfg["folders"]["output"]
    return sum((output / name).is_file() for name in names), len(names)


# === short name proposals for a new project ===
def existing_short_name(cfg: dict, article: str, root=None) -> str | None:
    """Short name of an existing project of this article (the newest revision), so a
    new revision gets the same one - or None."""
    for found in reversed(find_projects(cfg, root)):    # sorted: newest revision last
        prefix = f"{found.article}_{found.revision}_"
        folder = found.blend.parent.name
        if found.article == article and folder.startswith(prefix):
            return folder[len(prefix):]
    return None


def short_name_from(description: str) -> str:
    """Catalog description -> short name: its words (letters and digits, "-" only inside
    a word) joined by "_": "Faraday Cup, CF63 air cooled" -> "Faraday_Cup_CF63_air_cooled",
    "Wien Filter CF63 - 4 BNC-Pins" -> "Wien_Filter_CF63_4_BNC-Pins"."""
    return "_".join(re.findall(r"[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*", description))