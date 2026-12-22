"""Transparent images with the product's shadow on the floor (DESIGN §10; Nathan, 22.12.2026:
in addition to the plain ones, not in the view from above)."""
import copy
import os
import tempfile
import unittest

import bpy
import numpy as np

from dis_render.core import config, pipeline, project, render
from fixtures import TEMPLATE

CFG = config.load_config()
SHADOW = next(b for b in CFG["backgrounds"] if b.get("shadow"))


def pixels(path):
    img = bpy.data.images.load(path, check_existing=False)
    img.colorspace_settings.name = "Non-Color"
    w, h = img.size
    px = np.array(img.pixels[:], dtype=np.float32).reshape(h, w, 4)
    bpy.data.images.remove(img)
    return px


class TestViews(unittest.TestCase):
    def test_not_in_the_view_from_above(self):
        views = [(c["suffix"], b["name"]) for c, b in project.views(CFG)]
        self.assertIn(("Front", "Transparent_Shadow"), views)
        self.assertIn(("Top", "Transparent"), views)
        self.assertNotIn(("Top", "Transparent_Shadow"), views)
        self.assertEqual(len(views), 8 * 5 - 1)
        self.assertEqual(len(project.render_file_names(CFG, "931-S7-09-00026", "B-01")), len(views))

    def test_same_exposure_as_transparent(self):
        plain = next(b for b in CFG["backgrounds"] if b["name"] == "Transparent")
        self.assertEqual(SHADOW["auto_exposure"], plain["auto_exposure"])

    def test_fade_stays_off_the_product(self):
        across, up = SHADOW["edge_fade"]
        self.assertLessEqual(across, (1 - CFG["framing"]["width_max"]) / 2)
        self.assertLess(up, CFG["framing"]["bottom"])


class TestFadeEdges(unittest.TestCase):
    def test_runs_out_at_the_edges(self):
        with tempfile.TemporaryDirectory() as tmp:
            src, dst = os.path.join(tmp, "a.png"), os.path.join(tmp, "b.png")
            img = bpy.data.images.new("plain", 100, 50, alpha=True)
            img.pixels = [0.2, 0.4, 0.6, 1.0] * 5000
            img.filepath_raw, img.file_format = src, "PNG"
            img.save()
            bpy.data.images.remove(img)
            render.fade_edges(src, dst, [0.15, 0.08])
            px = pixels(dst)
        self.assertEqual(max(px[0, :, 3].max(), px[-1, :, 3].max(), px[:, 0, 3].max(), px[:, -1, 3].max()), 0)
        self.assertTrue((px[4:46, 15:85, 3] == 1).all())
        self.assertTrue((np.diff(px[25, :16, 3]) >= 0).all())
        np.testing.assert_allclose(px[25, 50, :3], (0.2, 0.4, 0.6), atol=0.005)


@unittest.skipUnless(TEMPLATE.is_file(), f"template not found: {TEMPLATE}")
class TestRenderShadow(unittest.TestCase):
    """The Test Monkey, small, persistent data on as in the render job."""

    def setUp(self):
        bpy.ops.wm.open_mainfile(filepath=str(TEMPLATE), load_ui=False)
        self.scene = bpy.context.scene
        render.setup_device(self.scene, CFG["render"])
        self.scene.render.resolution_percentage, self.scene.cycles.samples = 5, 32
        self.scene.render.use_persistent_data = True
        pipeline.reframe(CFG, pipeline.product_root(CFG))
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        bpy.ops.wm.read_homefile(use_empty=True)
        self.tmp.cleanup()

    def shot(self, name, camera="Hauptkamera", exposure=3.0):
        path = os.path.join(self.tmp.name, "x.png")
        background = next(b for b in CFG["backgrounds"] if b["name"] == name)
        render.render_view(self.scene, self.scene.objects[camera], CFG["template"], background, path, exposure)
        return pixels(path)

    def test_same_product_plus_a_shadow(self):
        plain, shadow, again = self.shot("Transparent"), self.shot("Transparent_Shadow"), self.shot("Transparent")
        product, outside = plain[..., 3] > 0.99, plain[..., 3] < 0.01
        self.assertLess(np.abs(plain - shadow)[product].mean(), 0.01)
        self.assertGreater(shadow[outside][:, 3].max(), 0.2)                # a shadow ...
        self.assertLess(shadow[-12:, :, 3].max(), 0.1)                      # ... on the floor, no big spot above
        self.assertEqual(shadow[0, :, 3].max(), 0)
        self.assertLess(np.abs(plain - again).mean(), 0.002)                # nothing left behind

    def test_other_backgrounds_unchanged(self):
        before = self.shot("Bright", exposure=0)
        self.shot("Transparent_Shadow")
        self.assertLess(np.abs(before - self.shot("Bright", exposure=0)).mean(), 0.002)
        cyclorama = self.scene.objects[CFG["template"]["cyclorama"]]
        self.assertFalse(cyclorama.is_shadow_catcher)
        self.assertTrue(cyclorama.visible_diffuse and cyclorama.visible_glossy and cyclorama.visible_transmission)

    def test_render_all_names(self):
        cfg = copy.deepcopy(CFG)
        for cam in cfg["cameras"]:
            cam["enabled"] = cam["suffix"] in ("Front", "Top")
        cfg["backgrounds"] = [b for b in cfg["backgrounds"] if "auto_exposure" in b]
        self.scene.render.resolution_percentage, self.scene.cycles.samples = 2, 4
        written = render.render_all(self.scene, cfg, self.tmp.name, "931-S7-09-00026", "B-01", log=lambda line: None)
        self.assertEqual([os.path.basename(p)[21:] for p in written],
                         ["Transparent_Front.png", "Transparent_Shadow_Front.png", "Transparent_Top.png"])


if __name__ == "__main__":
    unittest.main()
