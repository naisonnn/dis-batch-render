import re
import unittest

import bpy
import numpy as np
from mathutils import Matrix, Vector

from dis_render.core import config, importer
from fixtures import STEP_922, STEP_931, TEMPLATE

CFG = config.load_config()
PROJECT_931 = STEP_931.parent.parent / "931-S7-09-00026_B-01-new.blend"   # Nathan's finished project
SUFFIX = re.compile(r"(\.\d{3})+$")


def sharp_flags(mesh):
    flags = np.zeros(len(mesh.edges), dtype=bool)
    if "sharp_edge" in mesh.attributes:
        mesh.attributes["sharp_edge"].data.foreach_get("value", flags)
    return flags


def world_bounds(meshes):
    deps = bpy.context.evaluated_depsgraph_get()
    lo = Vector((float("inf"),) * 3)
    hi = Vector((float("-inf"),) * 3)
    for obj in meshes:
        ev = obj.evaluated_get(deps)
        for v in ev.data.vertices:
            w = ev.matrix_world @ v.co
            lo = Vector(map(min, lo, w))
            hi = Vector(map(max, hi, w))
    return lo, hi


@unittest.skipUnless(TEMPLATE.is_file(), f"template not found: {TEMPLATE}")
class TestImportIntoTemplate(unittest.TestCase):
    def setUp(self):
        bpy.ops.wm.open_mainfile(filepath=str(TEMPLATE), load_ui=False)
        self.objekt = bpy.data.collections[CFG["template"]["product_collection"]]

    @unittest.skipUnless(STEP_931.is_file(), f"STEP not found: {STEP_931}")
    def test_931(self):
        module = CFG["importer"]["module"]
        importer.ensure_enabled(module)
        prefs = bpy.context.preferences.addons[module].preferences
        prefs.tol_linear = 0.05      # sentinels: must be overridden during import …
        prefs.shade_smooth = False   # … and restored afterwards
        active_before = bpy.context.view_layer.active_layer_collection.name

        res = importer.import_step(STEP_931, CFG["importer"], collection=self.objekt)

        self.assertEqual(res.root.name, "931-S7-09-00026 - Faraday Cup, 30mm")
        self.assertEqual(res.root.type, "EMPTY")
        self.assertEqual(len(res.meshes), 27)
        self.assertEqual(len(res.objects), 28)
        for obj in res.objects:
            self.assertEqual([c.name for c in obj.users_collection], [self.objekt.name], obj.name)
        for obj in res.meshes:
            self.assertIs(obj.parent, res.root)
            self.assertIn("step_node_path", obj.keys())
            self.assertEqual(len(obj.data.uv_layers), 0)
        # shade_smooth=True from config was in effect (sentinel would give flat faces)
        self.assertTrue(any(p.use_smooth for p in res.meshes[0].data.polygons))
        # preferences and active collection restored
        self.assertAlmostEqual(prefs.tol_linear, 0.05, places=5)
        self.assertFalse(prefs.shade_smooth)
        self.assertEqual(bpy.context.view_layer.active_layer_collection.name, active_before)
        # metres; up_axis Z + rotation_deg "90" reproduces Nathan's finished 931 project
        # (tools/detect_up_axis.py: 12/12 parts exact). Bounds instead of dimensions,
        # because "-90" gives the same dimensions but mirrored X/Y ranges.
        lo, hi = world_bounds(res.meshes)
        for got, expected in zip(lo, (-0.0360, -0.0452, -0.0360)):
            self.assertAlmostEqual(got, expected, delta=0.001)
        for got, expected in zip(hi, (0.0430, 0.0473, 0.0509)):
            self.assertAlmostEqual(got, expected, delta=0.001)

    @unittest.skipUnless(STEP_931.is_file() and PROJECT_931.is_file(), "931 STEP or project not found")
    def test_931_sharp_edges_like_nathans_project(self):
        """Edges steeper than sharp_edge_angle (30°) are sharp – edge by edge as in Nathan's
        hand-made project (DESIGN §15), so flat faces do not look dented."""
        res = importer.import_step(STEP_931, CFG["importer"], collection=self.objekt)
        ours = {SUFFIX.sub("", o.data.name): sharp_flags(o.data) for o in res.meshes}
        self.assertTrue(all(flags.any() for flags in ours.values()))       # every part has sharp edges
        with bpy.data.libraries.load(str(PROJECT_931)) as (data_from, data_to):
            data_to.meshes = list(data_from.meshes)
        compared = 0
        for mesh in data_to.meshes:
            name = SUFFIX.sub("", mesh.name)
            if name in ours and len(ours[name]) == len(mesh.edges):
                np.testing.assert_array_equal(ours[name], sharp_flags(mesh), err_msg=name)
                compared += 1
        self.assertGreaterEqual(compared, 10)

    @unittest.skipUnless(STEP_922.is_file(), f"STEP not found: {STEP_922}")
    def test_922_flat_default_colour(self):
        res = importer.import_step(STEP_922, CFG["importer"], collection=self.objekt)
        self.assertEqual(len(res.meshes), 148)
        materials = {s.material for o in res.meshes for s in o.material_slots}
        self.assertEqual(len(materials), 1)  # SolidWorks default colour on every part
        self.assertTrue(all(o.parent is res.root for o in res.meshes))
        # thin side along Y, broad side towards the front camera (as in Nathan's project)
        lo, hi = world_bounds(res.meshes)
        dims = hi - lo
        self.assertAlmostEqual(dims.y, 0.070, delta=0.001)
        self.assertAlmostEqual(dims.x, 0.242, delta=0.001)

    def test_missing_file(self):
        with self.assertRaises(FileNotFoundError):
            importer.import_step("D:/does/not/exist.step", CFG["importer"])


class TestSingleRoot(unittest.TestCase):
    def test_creates_empty_and_keeps_transforms(self):
        col = bpy.data.collections.new("root_test")
        bpy.context.scene.collection.children.link(col)
        a = bpy.data.objects.new("a", bpy.data.meshes.new("a"))
        b = bpy.data.objects.new("b", bpy.data.meshes.new("b"))
        a.matrix_world = Matrix.Translation((1, 2, 3))
        b.matrix_world = Matrix.Rotation(0.5, 4, "Z")
        for obj in (a, b):
            col.objects.link(obj)
        objs = [a, b]

        root = importer._ensure_single_root(objs, "product", col)

        self.assertEqual(root.type, "EMPTY")
        self.assertIn(root, objs)
        self.assertIs(a.parent, root)
        self.assertIs(b.parent, root)
        bpy.context.view_layer.update()
        self.assertTrue(a.matrix_world.translation == Vector((1, 2, 3)))
