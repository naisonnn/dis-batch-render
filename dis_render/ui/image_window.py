"""Show an image (the contact sheet) in its own Blender window with an Image Editor."""

# === imports ===
import bpy


# === an Image Editor that already shows the image (in any window) ===
def _find_editor(image: bpy.types.Image) -> bpy.types.Area | None:
    for window in bpy.context.window_manager.windows:
        for area in window.screen.areas:
            if area.type == "IMAGE_EDITOR" and area.spaces.active.image == image:
                return area
    return None


# === a new window: copy of a 3D view (one area, as big as that view) ===
def _new_window() -> tuple[bpy.types.Window, bpy.types.Area] | tuple[None, None]:
    wm = bpy.context.window_manager
    for window in wm.windows:
        for area in window.screen.areas:
            if area.type != "VIEW_3D":
                continue
            region = next(r for r in area.regions if r.type == "WINDOW")
            before = set(wm.windows[:])
            with bpy.context.temp_override(window=window, area=area, region=region):
                bpy.ops.screen.area_dupli("INVOKE_DEFAULT")
            new = [w for w in wm.windows if w not in before]
            if new:
                return new[0], new[0].screen.areas[0]
    return None, None


# === show the image: reuse its window if open, else open a new one ===
def show_image(path: str, name: str) -> bool:
    """Load (or reload) the PNG as image `name` and show it fitted in its own window.
    False if there is no window to work with (background Blender & no 3D view)."""
    if bpy.app.background:              # blender -b: no user interface
        return False
    image = bpy.data.images.get(name)
    if image is None:
        image = bpy.data.images.load(path, check_existing=False)
        image.name = name
    else:
        image.filepath = path
        image.reload()                  # the file has changed since
    area = _find_editor(image)
    if area is None:
        window, area = _new_window()
        if area is None:
            return False
        area.type = "IMAGE_EDITOR"
        area.spaces.active.image = image
        region = next(r for r in area.regions if r.type == "WINDOW")
        with bpy.context.temp_override(window=window, area=area, region=region):
            bpy.ops.image.view_all(fit_view=True)   # whole sheet visible
    area.tag_redraw()
    return True