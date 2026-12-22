"""Cut views (DESIGN §16; Nathan, 21.12.2026: half and quarter cut per project, one camera,
all parts, Medien-Output/Cut/, rendered with "Alle Bilder rendern" and on their own)."""
import copy
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import bpy
import numpy as np
from mathutils import Vector

from dis_render.core import config, cut, pipeline, placement, project, render, sidecar
from fixtures import STEP_NO_COLOURS, TEMPLATE

CFG = config.load_config()
LO, HI = (-0.2, -0.1, -0.3), (0.2, 0.1, 0.1)       # centre (0, 0, -0.1), largest size 0.4


class TestBox(unittest.TestCase):
    def corners(self, shape, side, offset=0.0):
        a, b = cut.box(LO, HI, shape, cut.side(CFG["cut"], side)["axis"], offset)
        return tuple(round(v, 6) for v in a), tuple(round(v, 6) for v in b)

    def test_half_left(self):
        self.assertEqual(self.corners("half", "left"), ((-0.6, -0.5, -0.7), (0.0, 0.5, 0.5)))

    def test_half_right_and_front(self):
        self.assertEqual(self.corners("half", "right"), ((0.0, -0.5, -0.7), (0.6, 0.5, 0.5)))
        self.assertEqual(self.corners("half", "front"), ((-0.6, -0.5, -0.7), (0.6, 0.0, 0.5)))

    def test_quarter_only_the_upper_half(self):
        self.assertEqual(self.corners("quarter", "right"), ((0.0, -0.5, -0.1), (0.6, 0.5, 0.5)))

    def test_offset_into_the_removed_side(self):
        (ax, _, az), (bx, _, _) = self.corners("quarter", "left", 0.001)
        self.assertEqual((bx, az), (-0.001, -0.099))


class TestSettings(unittest.TestCase):
    def setUp(self):
        bpy.ops.wm.read_homefile(use_empty=True)
        self.scene = bpy.context.scene

    def test_camera_of_the_side(self):
        self.assertEqual(cut.settings_for(CFG["cut"], "half", "left"),
                         {"shape": "half", "side": "left", "camera": "ISO_Left"})
        self.assertEqual(cut.settings_for(CFG["cut"], "quarter", "right", "Front_Top")["camera"], "Front_Top")

    def test_unknown_shape_or_side(self):
        with self.assertRaisesRegex(ValueError, "Schnittform „third“"):
            cut.settings_for(CFG["cut"], "third", "left")
        with self.assertRaisesRegex(ValueError, "Schnittseite „up“"):
            cut.settings_for(CFG["cut"], "half", "up")

    def test_store_and_read(self):
        self.assertIsNone(cut.read(self.scene))
        settings = cut.settings_for(CFG["cut"], "half", "front")
        cut.store(self.scene, settings)
        self.assertEqual(cut.read(self.scene), settings)
        cut.store(self.scene, None)
        self.assertIsNone(cut.read(self.scene))
        cut.store(self.scene, None)                                 # twice is fine


@unittest.skipUnless(TEMPLATE.is_file(), f"template not found: {TEMPLATE}")
class TestApplyAndRemove(unittest.TestCase):
    """On the template's Test Monkey in the product collection."""

    def setUp(self):
        bpy.ops.wm.open_mainfile(filepath=str(TEMPLATE), load_ui=False)
        self.collection = bpy.data.collections[CFG["template"]["product_collection"]]
        self.meshes = [o for o in self.collection.all_objects if o.type == "MESH"]
        self.lo, self.hi = map(Vector, placement.world_bounds(self.meshes))

    def evaluated_points(self):
        dg = bpy.context.evaluated_depsgraph_get()
        return np.concatenate([placement.world_vertices(o, dg) for o in self.meshes])

    def test_half_left_keeps_the_right_side(self):
        self.assertEqual(cut.apply(CFG, cut.settings_for(CFG["cut"], "half", "left")), [])
        centre = (self.lo + self.hi) / 2
        points = self.evaluated_points()
        self.assertGreaterEqual(points[:, 0].min(), centre.x - CFG["cut"]["offset"] - 1e-6)
        self.assertAlmostEqual(points[:, 0].max(), self.hi.x, places=5)
        self.assertTrue(cut.is_shown(CFG))
        cutter = bpy.data.objects[CFG["cut"]["cutter_object"]]
        self.assertTrue(cutter.hide_render)
        self.assertNotIn(cutter.name, self.collection.all_objects)   # no part of the product

    def test_quarter_keeps_the_lower_half_of_that_side(self):
        cut.apply(CFG, cut.settings_for(CFG["cut"], "quarter", "right"))
        centre = (self.lo + self.hi) / 2
        points = self.evaluated_points()
        right_and_high = (points[:, 0] > centre.x + 1e-3) & (points[:, 2] > centre.z + 1e-3)
        self.assertFalse(right_and_high.any())
        self.assertTrue((points[:, 0] > centre.x + 1e-3).any())          # lower right stays
        left = points[:, 0] < centre.x - 1e-3
        self.assertGreater(points[left, 2].max(), centre.z + 0.2 * (self.hi.z - centre.z))  # upper left stays

    def test_remove_leaves_nothing_behind(self):
        meshes_before = len(bpy.data.meshes)
        cut.apply(CFG, cut.settings_for(CFG["cut"], "half", "front"))
        cut.apply(CFG, cut.settings_for(CFG["cut"], "half", "left"))      # again: replaces
        self.assertEqual(sum(len(o.modifiers) for o in self.meshes), len(self.meshes))
        self.assertTrue(cut.remove(CFG))
        self.assertFalse(cut.remove(CFG))
        self.assertFalse(cut.is_shown(CFG))
        self.assertEqual(sum(len(o.modifiers) for o in self.meshes), 0)
        self.assertEqual(len(bpy.data.meshes), meshes_before)
        np.testing.assert_allclose(placement.world_bounds(self.meshes), (self.lo, self.hi), atol=1e-6)

    def test_next_solver_for_a_part_not_cut_cleanly(self):
        calls = []

        def first_try_fails(points, before, a, b):
            calls.append(1)
            return len(calls) > len(self.meshes)

        with mock.patch.object(cut, "_clean", side_effect=first_try_fails):
            self.assertEqual(cut.apply(CFG, cut.settings_for(CFG["cut"], "half", "left")), [])
        second = CFG["cut"]["solvers"][1]
        for obj in self.meshes:
            mod = obj.modifiers[CFG["cut"]["modifier"]]
            self.assertEqual([mod.solver, mod.use_hole_tolerant], second)

    def test_part_left_whole_when_no_solver_cuts_it_cleanly(self):
        with mock.patch.object(cut, "_clean", return_value=False):
            whole = cut.apply(CFG, cut.settings_for(CFG["cut"], "half", "left"))
        self.assertEqual(sorted(whole), sorted(o.name for o in self.meshes))
        self.assertFalse(any(o.modifiers for o in self.meshes))
        np.testing.assert_allclose(placement.world_bounds(self.meshes), (self.lo, self.hi), atol=1e-6)
        self.assertTrue(cut.remove(CFG))                           # the cutter is still cleaned up

    def test_clean(self):
        before = np.array([[0, 0, 0], [1, 1, 1]], dtype=float)
        a, b = Vector((-2, -2, -2)), Vector((0.5, 2, 2))
        self.assertTrue(cut._clean(np.array([[0.5, 0, 0], [1, 1, 1]]), before, a, b))
        self.assertTrue(cut._clean(np.empty((0, 3)), before, a, b))           # all of it taken away
        self.assertFalse(cut._clean(np.array([[0.2, 0.5, 0.5], [1, 1, 1]]), before, a, b))   # left inside
        self.assertFalse(cut._clean(np.array([[-2, 0, 0], [1, 1, 1]]), before, a, b))        # grew

    def test_suspended_shows_it_again(self):
        settings = cut.settings_for(CFG["cut"], "half", "left")
        cut.store(bpy.context.scene, settings)
        cut.apply(CFG, settings)
        with cut.suspended(CFG):
            self.assertFalse(cut.is_shown(CFG))
            np.testing.assert_allclose(placement.world_bounds(self.meshes), (self.lo, self.hi), atol=1e-6)
        self.assertTrue(cut.is_shown(CFG))
        cut.remove(CFG)
        with cut.suspended(CFG):                                   # not shown: stays off
            pass
        self.assertFalse(cut.is_shown(CFG))

    def test_framing_ignores_a_shown_cut(self):
        cameras = [bpy.data.objects[c["object"]] for c in CFG["cameras"] if c["enabled"]]
        root = pipeline.product_root(CFG)
        pipeline.reframe(CFG, root)
        framed = [(c.data.lens, c.data.ortho_scale, c.data.shift_x, c.data.shift_y) for c in cameras]
        settings = cut.settings_for(CFG["cut"], "quarter", "right")
        cut.store(bpy.context.scene, settings)
        cut.apply(CFG, settings)
        pipeline.reframe(CFG, root)
        np.testing.assert_allclose([(c.data.lens, c.data.ortho_scale, c.data.shift_x, c.data.shift_y)
                                    for c in cameras], framed, atol=1e-6)
        self.assertTrue(cut.is_shown(CFG))


@unittest.skipUnless(TEMPLATE.is_file() and STEP_NO_COLOURS.is_file(), "template or 931-00009 STEP not found")
class TestPartsNotClosed(unittest.TestCase):
    """Field test 21.12.2026: bought-in parts that are not closed (here the linear
    feedthrough of 931-00009) made the EXACT solver keep the cutter box - a huge dark box
    filled the cut view of 7 of 28 products."""

    def test_no_part_grows(self):
        bpy.ops.wm.open_mainfile(filepath=str(TEMPLATE), load_ui=False)
        project.remove_placeholders(CFG["template"]["placeholder_objects"])
        pipeline.prepare_product(CFG, STEP_NO_COLOURS)
        meshes = [o for o in bpy.data.collections[CFG["template"]["product_collection"]].all_objects
                  if o.type == "MESH"]
        lo, hi = placement.world_bounds(meshes)
        self.assertEqual(cut.apply(CFG, cut.settings_for(CFG["cut"], "half", "left")), [])
        cut_lo, cut_hi = placement.world_bounds(meshes)
        self.assertTrue(all(cut_lo[i] >= lo[i] - 1e-4 and cut_hi[i] <= hi[i] + 1e-4 for i in range(3)))
        self.assertAlmostEqual(cut_lo.x, (lo.x + hi.x) / 2, delta=2e-3)
        feedthrough = next(o for o in meshes if o.name.startswith("Linear Feedthrough"))
        self.assertNotEqual(feedthrough.modifiers[CFG["cut"]["modifier"]].solver
                            + str(feedthrough.modifiers[CFG["cut"]["modifier"]].use_hole_tolerant),
                            "EXACTFalse")


class TestNames(unittest.TestCase):
    def test_cut_views_at_the_end_in_their_folder(self):
        names = project.render_file_names(CFG, "922-S7-09-00003", "B-01", "_1x1", "ISO_Left")
        normal = project.render_file_names(CFG, "922-S7-09-00003", "B-01", "_1x1")
        self.assertEqual(names[:len(normal)], normal)
        self.assertEqual(names[len(normal):], [f"Cut/922-S7-09-00003_B-01_{b['name']}_ISO_Left_Cut_1x1.png"
                                               for b in CFG["backgrounds"]])

    def test_image_count_with_cut(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "922_X" / "922-S7-09-00003_B-01_Deflector"
            (folder / "Medien-Output" / "Cut").mkdir(parents=True)
            found = project.ProjectFile(folder / "922-S7-09-00003_B-01.blend", "922-S7-09-00003", "B-01")
            (folder / "Medien-Output" / "Cut" / "922-S7-09-00003_B-01_Grey_ISO_Left_Cut.png").write_bytes(b"")
            done, total = project.image_count(CFG, found, "", "ISO_Left")
            self.assertEqual((done, total - len(project.render_file_names(CFG, "a", "b"))),
                             (1, len(CFG["backgrounds"])))
            sidecar.write(sidecar.path_for(CFG, folder, found.article, found.revision),
                          {"cut": {"shape": "half", "side": "left", "camera": "ISO_Left"}})
            self.assertEqual(sidecar.cut_camera(CFG, found), "ISO_Left")
            sidecar.write(sidecar.path_for(CFG, folder, found.article, found.revision), {})
            self.assertEqual(sidecar.cut_camera(CFG, found), "")


@unittest.skipUnless(TEMPLATE.is_file(), f"template not found: {TEMPLATE}")
class TestRenderCut(unittest.TestCase):
    """render_all with a cut: 1 camera x 2 backgrounds of the Test Monkey, tiny renders,
    persistent data on (Cycles must see the cut added between two images)."""
    ARTICLE, REVISION = "931-S7-09-00026", "B-01"

    @classmethod
    def setUpClass(cls):
        bpy.ops.wm.open_mainfile(filepath=str(TEMPLATE), load_ui=False)
        cls.scene = bpy.context.scene
        render.setup_device(cls.scene, CFG["render"])
        cls.scene.render.resolution_percentage, cls.scene.cycles.samples = 4, 8
        cls.scene.render.use_persistent_data = True
        cls.cfg = copy.deepcopy(CFG)
        for cam in cls.cfg["cameras"]:
            cam["enabled"] = cam["object"] == "ISO-Ansicht links"
        cls.cfg["backgrounds"] = [b for b in cls.cfg["backgrounds"] if b["name"] in ("Grey", "Bright")]

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = os.path.join(self.tmp.name, "Medien-Output")
        self.log = []
        cut.store(self.scene, cut.settings_for(self.cfg["cut"], "half", "left"))

    def tearDown(self):
        cut.store(self.scene, None)
        self.tmp.cleanup()

    def run_all(self, **kwargs):
        return render.render_all(self.scene, self.cfg, self.out, self.ARTICLE, self.REVISION,
                                 log=self.log.append, **kwargs)

    def pixels(self, path):
        img = bpy.data.images.load(path)
        px = np.array(img.pixels[:])
        bpy.data.images.remove(img)
        return px

    def test_cut_views_after_the_normal_images(self):
        written = self.run_all()
        names = [os.path.relpath(p, self.out).replace(os.sep, "/") for p in written]
        self.assertEqual(names, project.render_file_names(self.cfg, self.ARTICLE, self.REVISION, "", "ISO_Left"))
        self.assertEqual(self.log[-1], f"[4/4] {self.ARTICLE}_{self.REVISION}_Bright_ISO_Left_Cut.png")
        normal, cut_view = self.pixels(written[0]), self.pixels(written[2])     # Grey, same camera
        self.assertGreater(np.abs(normal - cut_view).max(), 0.2)               # the cut is seen
        self.assertFalse(cut.is_shown(self.cfg))                               # taken away again

    def test_cut_only(self):
        written = self.run_all(cut_only=True)
        self.assertEqual([os.path.basename(p) for p in written],
                         [f"{self.ARTICLE}_{self.REVISION}_{b}_ISO_Left_Cut.png" for b in ("Grey", "Bright")])
        self.assertEqual(os.listdir(self.out), ["Cut"])

    def test_a_cut_shown_in_the_viewport_is_no_normal_image(self):
        cut.apply(self.cfg, cut.read(self.scene))
        cut_first = self.run_all()
        cut.store(self.scene, None)
        reference = render.render_all(self.scene, self.cfg, os.path.join(self.tmp.name, "ref"),
                                      self.ARTICLE, self.REVISION, log=self.log.append)
        np.testing.assert_allclose(self.pixels(cut_first[0]), self.pixels(reference[0]), atol=0.02)

    def test_no_cut_no_cut_views(self):
        cut.store(self.scene, None)
        self.assertEqual(len(self.run_all()), 2)
        self.assertEqual(self.run_all(cut_only=True), [])
