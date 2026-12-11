"""core/contact_sheet.py: grid layout, labels, transparency (DESIGN §10, Kontaktabzug)."""
import os
import tempfile
import unittest
from unittest import mock

import bpy
import numpy as np

from dis_render.core import contact_sheet

BACKGROUND = 0.12           # sheet colour between the tiles and in the label bands
TOL = 0.6 / 255             # 8-bit rounding


def write_tile(path, rgba):
    """rgba: (h, w, 4), row 0 = top; written as 8-bit PNG with straight alpha."""
    h, w = rgba.shape[:2]
    img = bpy.data.images.new("tile", w, h, alpha=True)
    img.pixels.foreach_set(np.ascontiguousarray(rgba[::-1], dtype=np.float32).ravel())
    img.filepath_raw = path
    img.file_format = "PNG"
    img.save()
    bpy.data.images.remove(img)


def read_sheet(path):
    """(h, w, 4), row 0 = top."""
    img = bpy.data.images.load(path, check_existing=False)
    img.colorspace_settings.name = "Non-Color"
    w, h = img.size
    px = np.empty(w * h * 4, dtype=np.float32)
    img.pixels.foreach_get(px)
    bpy.data.images.remove(img)
    return px.reshape(h, w, 4)[::-1].astype(np.float64)


def colour(i):
    return (0.1 + 0.1 * i, 0.5, 0.9 - 0.1 * i)


class TestCompose(unittest.TestCase):
    def setUp(self):
        bpy.ops.wm.read_homefile(use_empty=True)
        self.tmp = tempfile.TemporaryDirectory()
        self.out = os.path.join(self.tmp.name, "sheet.png")

    def tearDown(self):
        self.tmp.cleanup()

    def tiles(self, n, w=100, h=50, prefix="tile"):
        tiles = []
        for i in range(n):
            rgba = np.ones((h, w, 4))
            rgba[:, :, :3] = colour(i)
            path = os.path.join(self.tmp.name, f"{prefix}_{i}.png")
            write_tile(path, rgba)
            tiles.append((f"Kamera_{i}", path))
        return tiles

    @staticmethod
    def layout(w, h, columns, i):
        """Expected top left corner of tile i (row 0 = top), gap and band."""
        gap, band = max(4, w // 100), max(16, h // 8)
        row, col = divmod(i, columns)
        return gap + col * (w + gap), gap + row * (band + h + gap) + band, gap, band

    def test_size_and_tile_positions(self):
        contact_sheet.compose(self.tiles(8), self.out)
        sheet = read_sheet(self.out)
        # 100 x 50 tiles: gap 4, band 16 -> 4 x (100 + 4) + 4 wide, 2 x (16 + 50 + 4) + 4 high
        self.assertEqual(sheet.shape[:2], (144, 420))
        for i in range(8):
            x, y, gap, band = self.layout(100, 50, 4, i)
            np.testing.assert_allclose(sheet[y:y + 50, x:x + 100, :3], np.broadcast_to(colour(i), (50, 100, 3)),
                                       atol=TOL, err_msg=f"tile {i}")
            np.testing.assert_allclose(sheet[y:y + 50, x - gap:x, :3], BACKGROUND, atol=TOL)  # gap to the left
        np.testing.assert_allclose(sheet[..., 3], 1.0)                                   # opaque sheet

    def test_seven_tiles_still_two_rows(self):
        contact_sheet.compose(self.tiles(7), self.out)
        sheet = read_sheet(self.out)
        self.assertEqual(sheet.shape[:2], (144, 420))
        x, y, _, _ = self.layout(100, 50, 4, 7)                                          # the empty cell
        np.testing.assert_allclose(sheet[y:y + 50, x:x + 100, :3], BACKGROUND, atol=TOL)

    def test_columns(self):
        contact_sheet.compose(self.tiles(4), self.out, columns=2)
        sheet = read_sheet(self.out)
        self.assertEqual(sheet.shape[:2], (144, 2 * 104 + 4))
        x, y, _, _ = self.layout(100, 50, 2, 3)
        np.testing.assert_allclose(sheet[y + 25, x + 50, :3], colour(3), atol=TOL)

    def test_labels_only_in_the_bands(self):
        tiles = self.tiles(8, w=320, h=160)                                              # band 20 px, font 12
        with mock.patch.object(contact_sheet, "_draw_labels"):
            contact_sheet.compose(tiles, self.out)
        plain = read_sheet(self.out)
        contact_sheet.compose(tiles, self.out)
        labelled = read_sheet(self.out)
        changed = np.abs(labelled - plain).max(axis=2) > TOL
        for i in range(8):
            x, y, gap, band = self.layout(320, 160, 4, i)
            text = labelled[y - band:y, x:x + 320, 0] > 0.5                              # white text on 0.12
            self.assertGreater(text.sum(), 20, f"no label above tile {i}")
            changed[y - band:y, x:x + 320] = False
        self.assertFalse(changed.any(), "labels drawn outside their bands")

    def test_labels_in_display_order(self):
        tiles = self.tiles(3)
        with mock.patch.object(contact_sheet, "_draw_labels") as draw:
            contact_sheet.compose(tiles, self.out)
        path, labels, size = draw.call_args.args
        self.assertEqual(path, self.out)
        self.assertEqual([text for text, _, _ in labels], ["Kamera_0", "Kamera_1", "Kamera_2"])
        height = read_sheet(self.out).shape[0]
        for i, (_, x, y) in enumerate(labels):
            tx, ty, _, band = self.layout(100, 50, 4, i)
            self.assertTrue(tx <= x < tx + band, i)                                      # left edge of the tile
            self.assertTrue(height - ty < y < height - ty + band, i)                     # inside the band (from below)
        self.assertAlmostEqual(size, 16 * 0.6)

    def test_transparent_pixels_shown_on_grey(self):
        rgba = np.ones((50, 100, 4))
        rgba[:, :50, 3] = 0.0                                                           # left half fully transparent
        rgba[:, 50:, 3] = 0.5                                                           # right half: white at 50 %
        path = os.path.join(self.tmp.name, "alpha.png")
        write_tile(path, rgba)
        contact_sheet.compose([("Transparent", path)], self.out)
        sheet = read_sheet(self.out)
        x, y, _, _ = self.layout(100, 50, 4, 0)
        np.testing.assert_allclose(sheet[y:y + 50, x:x + 50, :3], 0.5, atol=TOL)
        np.testing.assert_allclose(sheet[y:y + 50, x + 50:x + 100, :3], 0.75, atol=1.5 / 255)

    def test_tiles_of_different_size(self):
        tiles = self.tiles(2) + self.tiles(1, w=80, prefix="narrow")
        with self.assertRaises(ValueError):
            contact_sheet.compose(tiles, self.out)

    def test_no_image_datablocks_left(self):
        before = set(bpy.data.images.keys())
        contact_sheet.compose(self.tiles(3), self.out)
        self.assertEqual(set(bpy.data.images.keys()), before)
