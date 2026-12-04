"""Contact sheet: all views of a product in one labelled image, to check orientation,
framing and materials before the final render (DESIGN D14)."""

# === imports ===
import math

import blf
import bpy
import imbuf
import numpy as np


# === read a PNG as RGB (row 0 = top); transparent pixels are shown on grey ===
def _load_rgb(path: str, backdrop: float = 0.5) -> np.ndarray:
    image = bpy.data.images.load(path, check_existing=False)
    image.colorspace_settings.name = "Non-Color"    # stored values as they are
    w, h = image.size
    px = np.empty(w * h * 4, dtype=np.float32)
    image.pixels.foreach_get(px)
    bpy.data.images.remove(image)
    px = px.reshape(h, w, 4)[::-1]          # Blender stores the bottom row first
    alpha = px[:, :, 3:4]
    return px[:, :, :3] * alpha + backdrop * (1.0 - alpha)


# === write an RGB array (row 0 = top) as PNG ===
def _save_rgb(rgb: np.ndarray, path: str) -> None:
    h, w = rgb.shape[:2]
    rgba = np.ones((h, w, 4), dtype=np.float32)
    rgba[:, :, :3] = rgb[::-1]                      # back to bottom row first
    image = bpy.data.images.new("contact_sheet", w, h)
    image.pixels.foreach_set(rgba.ravel())
    image.filepath_raw = path
    image.file_format = "PNG"
    image.save()
    bpy.data.images.remove(image)


# === write texts into a PNG with Blender's own font ===
def _draw_labels(path: str, labels: list[tuple[str, int, int]], size: float) -> None:
    """labels: (text, x, y) in pixels, measured from the bottom left corner"""
    buffer = imbuf.load(path)
    font = 0                                        # Blender's built-in font
    with blf.bind_imbuf(font, buffer):
        blf.size(font, size)
        blf.color(font, 1.0, 1.0, 1.0, 1.0)
        for text, x, y in labels:
            blf.position(font, x, y, 0)
            blf.draw_buffer(font, text)
    imbuf.write(buffer, filepath=path)


# === the contact sheet itself ===
def compose(tiles: list[tuple[str, str]], path: str, columns: int = 4) -> None:
    """tiles: (label, PNG path) in display order, all of the same size. Writes one
    PNG with `columns` tiles per row, each with its label in a dark band above it."""
    images = [_load_rgb(p) for _, p in tiles]
    th, tw = images[0].shape[:2]
    if any(img.shape[:2] != (th, tw) for img in images):
        raise ValueError("Contact sheet tiles differ in size")
    gap = max(4, tw // 100)
    band = max(16, th // 8)                         # height of the label band above tile
    rows = math.ceil(len(images) / columns)
    cell_h, cell_w = band + th + gap, tw + gap
    sheet = np.full((rows * cell_h + gap, columns * cell_w + gap, 3), 0.12, 
                    dtype=np.float32)
    labels = []
    for i, ((label, _), rgb) in enumerate(zip(tiles, images)):
        row, col = divmod(i, columns)
        x, y = gap + col * cell_w, gap + row * cell_h + band    # top left corner of tile
        sheet[y:y + th, x:x + tw] = rgb
        labels.append((label, x + band // 4, sheet.shape[0] - y + band // 4))
    _save_rgb(sheet, path)
    _draw_labels(path, labels, band * 0.6)