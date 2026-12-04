"""Operators of the assistant, run like a script would (execute, no dialog)."""
import os
import tempfile
import unittest
from pathlib import Path

import bpy

import dis_render
from dis_render.core import config, pipeline, placement, project
from fixtures import STEP_931, TEMPLATE


class TestRegistration(unittest.TestCase):
    def test_operator_and_panel(self):
        # Blender names a registered operator after bl_idname: dis_render.new_project
        # -> DIS_RENDER_OT_new_project (not after the Python class name)
        dis_render.register()
        try:
            self.assertTrue(hasattr(bpy.types, "DIS_RENDER_OT_new_project"))
            self.assertEqual(bpy.ops.dis_render.new_project.idname(), "DIS_RENDER_OT_new_project")
            self.assertTrue(hasattr(bpy.types, "DISRENDER_PT_main"))
        finally:
            dis_render.unregister()
        self.assertFalse(hasattr(bpy.types, "DIS_RENDER_OT_new_project"))
        self.assertFalse(hasattr(bpy.types, "DISRENDER_PT_main"))


@unittest.skipUnless(TEMPLATE.is_file() and STEP_931.is_file(), "template or 931 STEP not found")
class TestNewProjectOperator(unittest.TestCase):
    """The marketing root is redirected to a temporary folder via DIS_RENDER_CONFIG."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        (root / "931_Faraday_Cups").mkdir()
        override = root / "config.toml"
        override.write_text(f'[paths]\nmarketing_root = "{root.as_posix()}"\n', encoding="utf-8")
        self.saved_env = os.environ.get(config.ENV_VAR)
        os.environ[config.ENV_VAR] = str(override)
        config.get.cache_clear()
        dis_render.register()
        self.args = dict(article="931-S7-09-00026", revision="B-01", short_name="FaradayCup_30mm",
                         step_file=str(STEP_931))
        self.blend = (root / "931_Faraday_Cups" / "931-S7-09-00026_B-01_FaradayCup_30mm"
                      / "931-S7-09-00026_B-01.blend")

    def tearDown(self):
        dis_render.unregister()
        if self.saved_env is None:
            os.environ.pop(config.ENV_VAR, None)
        else:
            os.environ[config.ENV_VAR] = self.saved_env
        config.get.cache_clear()
        bpy.ops.wm.read_homefile(use_empty=True)
        self.tmp.cleanup()

    def run_op(self, **changes):
        return bpy.ops.dis_render.new_project(**dict(self.args, **changes))

    def assertRefused(self, text, **changes):
        with self.assertRaises(RuntimeError) as ctx:         # report({"ERROR"}) in a script
            self.run_op(**changes)
        self.assertIn(text, str(ctx.exception))

    def test_creates_and_prepares_the_project(self):
        self.assertEqual(self.run_op(), {"FINISHED"})
        self.assertEqual(Path(bpy.data.filepath), self.blend)
        parts = [o for o in bpy.data.collections[config.get()["template"]["product_collection"]].all_objects
                 if o.type == "MESH"]
        self.assertEqual(len(parts), 27)
        bpy.ops.wm.read_homefile(use_empty=True)
        bpy.ops.wm.open_mainfile(filepath=str(self.blend))     # saved after preparing
        self.assertIn("931-S7-09-00026 - Faraday Cup, 30mm", bpy.data.objects)

    def test_existing_project_needs_the_checkbox(self):
        self.run_op()
        self.assertRefused("gibt es schon")
        self.assertEqual(self.run_op(overwrite=True), {"FINISHED"})

    def test_blanks_around_input_are_ignored(self):
        self.assertEqual(self.run_op(article=" 931-S7-09-00026 ", revision="B-01\n"), {"FINISHED"})

    def test_invalid_input_refused_without_leaving_folders(self):
        self.assertRefused("931-S7-09-0026", article="931-S7-09-0026")
        self.assertRefused("Faraday Cup", short_name="Faraday Cup")
        self.assertRefused("999", article="999-S7-09-00001")
        self.assertRefused("not found", step_file=os.path.join(self.tmp.name, "missing.step"))
        self.assertEqual(list((Path(self.tmp.name) / "931_Faraday_Cups").iterdir()), [])


@unittest.skipUnless(TEMPLATE.is_file() and STEP_931.is_file(), "template or 931 STEP not found")
class TestTurnOperator(unittest.TestCase):
    def setUp(self):
        dis_render.register()
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = config.load_config()

    def tearDown(self):
        dis_render.unregister()
        bpy.ops.wm.read_homefile(use_empty=True)
        self.tmp.cleanup()

    def prepared_project(self):
        paths = project.project_paths(self.cfg, Path(self.tmp.name) / "931_Faraday_Cups",
                                      "931-S7-09-00026", "B-01", "FaradayCup_30mm")
        pipeline.prepare_product(self.cfg, project.create_project(self.cfg, paths, STEP_931))
        return pipeline.product_root(self.cfg)

    def test_disabled_without_product(self):
        bpy.ops.wm.read_homefile(use_empty=True)              # an ordinary Blender file
        self.assertFalse(bpy.ops.dis_render.turn_product.poll())
        self.assertFalse(bpy.ops.dis_render.turn_product.poll())   # still cheap and quiet

    def test_buttons_turn_and_reframe(self):
        root = self.prepared_project()
        self.assertTrue(bpy.ops.dis_render.turn_product.poll())

        def dims():
            lo, hi = placement.world_bounds([root, *root.children_recursive])
            return [round(x, 4) for x in hi - lo], round(lo.z, 4)

        (dx, dy, dz), bottom = dims()
        self.assertEqual(bpy.ops.dis_render.turn_product(axis="Z", degrees=90), {"FINISHED"})
        self.assertEqual(dims(), ([dy, dx, dz], bottom))
        bpy.ops.dis_render.turn_product(axis="Z", degrees=-90)
        self.assertEqual(dims(), ([dx, dy, dz], bottom))
