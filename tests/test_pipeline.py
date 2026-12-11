import tempfile
import unittest
from pathlib import Path

import bpy

from dis_render.core import config, pipeline, placement, project
from fixtures import STEP_931, TEMPLATE

CFG = config.load_config()


@unittest.skipUnless(TEMPLATE.is_file() and STEP_931.is_file(), "template or 931 STEP not found")
class TestPrepareProduct(unittest.TestCase):
    """A fresh project in a temporary folder, the 931 set up once for all tests."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        paths = project.project_paths(CFG, Path(cls.tmp.name) / "931_Faraday_Cups",
                                      "931-S7-09-00026", "B-01", "FaradayCup_30mm")
        cls.step = project.create_project(CFG, paths, STEP_931)
        cls.result = pipeline.prepare_product(CFG, cls.step)

    @classmethod
    def tearDownClass(cls):
        bpy.ops.wm.read_homefile(use_empty=True)
        cls.tmp.cleanup()

    def collection(self):
        return bpy.data.collections[CFG["template"]["product_collection"]]

    def test_result(self):
        r = self.result
        self.assertEqual((r.parts, r.assigned, r.uncertain), (27, 38, []))
        self.assertEqual(r.root, "931-S7-09-00026 - Faraday Cup, 30mm")
        self.assertIsInstance(r.root, str)                 # names, no Blender references
        self.assertGreater(r.import_seconds, 0)

    def test_nothing_selected_afterwards(self):
        """Else the panel's "Ausgewähltes Teil" would show some screw right away."""
        self.assertEqual([o.name for o in self.collection().all_objects if o.select_get()], [])
        self.assertIsNone(bpy.context.view_layer.objects.active)

    def test_product_in_the_collection_on_the_floor(self):
        root = bpy.data.objects[self.result.root]
        self.assertIn(root, list(self.collection().objects))
        lo, hi = placement.world_bounds([root, *root.children_recursive])
        floor = placement.floor_height(bpy.data.objects[CFG["template"]["cyclorama"]])
        self.assertAlmostEqual(lo.z, floor, places=4)
        self.assertAlmostEqual(max(hi - lo), CFG["framing"]["target_size"], places=4)

    def test_cameras_framed(self):
        front = bpy.data.objects[CFG["framing"]["reference_camera"]].data
        self.assertNotAlmostEqual(front.lens, 80.0, places=1)        # template value changed
        self.assertNotEqual(front.shift_y, 0.0)

    def test_only_presets_left(self):
        used = {s.material.name for o in self.collection().all_objects if o.type == "MESH"
                for s in o.material_slots}
        self.assertTrue(used <= set(CFG["materials"]["presets"]), used)

    def test_second_import_refused(self):
        with self.assertRaises(ValueError):
            pipeline.prepare_product(CFG, self.step)


@unittest.skipUnless(TEMPLATE.is_file() and STEP_931.is_file(), "template or 931 STEP not found")
class TestTurnProduct(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        paths = project.project_paths(CFG, Path(self.tmp.name) / "931_Faraday_Cups",
                                      "931-S7-09-00026", "B-01", "FaradayCup_30mm")
        self.step = project.create_project(CFG, paths, STEP_931)

    def tearDown(self):
        bpy.ops.wm.read_homefile(use_empty=True)
        self.tmp.cleanup()

    def state(self):
        root = pipeline.product_root(CFG)
        lo, hi = placement.world_bounds([root, *root.children_recursive])
        front = bpy.data.objects[CFG["framing"]["reference_camera"]].data
        return [round(x, 4) for x in hi - lo], round(lo.z, 4), round(front.lens, 3)

    def test_product_root(self):
        with self.assertRaises(ValueError):                   # nothing imported yet
            pipeline.product_root(CFG)
        result = pipeline.prepare_product(CFG, self.step)
        self.assertEqual(pipeline.product_root(CFG).name, result.root)
        stray = bpy.data.objects.new("Stray", None)
        bpy.data.collections[CFG["template"]["product_collection"]].objects.link(stray)
        with self.assertRaises(ValueError):                   # two parentless objects
            pipeline.product_root(CFG)

    def test_turn_swaps_dimensions_and_reframes(self):
        pipeline.prepare_product(CFG, self.step)
        (dx, dy, dz), bottom, lens = self.state()
        pipeline.turn_product(CFG, "Z")
        (tx, ty, tz), turned_bottom, turned_lens = self.state()
        self.assertEqual((tx, ty, tz), (dy, dx, dz))         # X and Y swapped
        self.assertEqual(turned_bottom, bottom)              # still on the floor
        self.assertNotEqual(turned_lens, lens)               # cameras framed again

    def test_turn_back_restores(self):
        pipeline.prepare_product(CFG, self.step)
        start = self.state()
        pipeline.turn_product(CFG, "X")
        pipeline.turn_product(CFG, "Z", -90)
        pipeline.turn_product(CFG, "Z", 90)
        pipeline.turn_product(CFG, "X", -90)
        self.assertEqual(self.state(), start)
        for _ in range(4):
            pipeline.turn_product(CFG, "Y")
        self.assertEqual(self.state(), start)
