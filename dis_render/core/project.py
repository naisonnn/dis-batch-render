"""Project files: create a product's project from the template; folder and file names
(docs/DESIGN.md §5)."""

# === imports ===
import bpy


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
                     camera: str) -> str:
    """Name from cfg["naming"]["render_file"]; background and camera are the configured
    background name and camera suffix."""
    return naming["render_file"].format(article=article, revision=revision, 
                                        background=background, camera=camera)