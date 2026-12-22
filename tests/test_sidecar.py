"""Sidecar per project (DESIGN D13; Nathan, 18.12.2026: a new revision takes over the
orientation, image format and materials chosen by hand automatically)."""
import json
import math
import os
import tempfile
import unittest
from pathlib import Path

import bpy
from mathutils import Matrix

from dis_render.core import config, materials, pipeline, project, sidecar
from fixtures import TEMPLATE

CFG = config.load_config()
LIBRARY = config.package_path(CFG["paths"]["material_library"])
ARTICLE = "931-S7-09-00026"


class TestFiles(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.folder = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_next_to_the_project_file(self):
        self.assertEqual(sidecar.path_for(CFG, self.folder, ARTICLE, "B-01"),
                         self.folder / "931-S7-09-00026_B-01.json")

    def test_round_trip(self):
        path = self.folder / "a.json"
        data = {"version": 1, "materials": {"Bush 1:1": {"0": "Copper"}}, "resolution": [4000, 4000]}
        sidecar.write(path, data)
        self.assertEqual(sidecar.read(path), data)

    def test_missing_and_broken(self):
        self.assertIsNone(sidecar.read(self.folder / "none.json"))
        (self.folder / "broken.json").write_text("{", encoding="utf-8")
        with self.assertRaises(ValueError):
            sidecar.read(self.folder / "broken.json")


class TestFindPrevious(unittest.TestCase):
    """Project files are only looked for by name - empty files will do."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def project(self, article, revision, data=None, text=None):
        folder = self.root / f"{article[:3]}_Category" / f"{article}_{revision}_Short"
        folder.mkdir(parents=True)
        found = project.ProjectFile(folder / f"{article}_{revision}.blend", article, revision)
        found.blend.write_bytes(b"")
        path = sidecar.path_for(CFG, folder, article, revision)
        if data is not None:
            sidecar.write(path, data)
        if text is not None:
            path.write_text(text, encoding="utf-8")
        return found

    def test_newest_readable_revision(self):
        self.project(ARTICLE, "A-01", {"revision": "A-01"})
        self.project(ARTICLE, "B-01", {"revision": "B-01"})
        self.project(ARTICLE, "C-01")                              # no sidecar (old project)
        self.project(ARTICLE, "D-01", text="{")                    # broken
        self.project("931-S7-09-00027", "E-01", {"revision": "E-01"})   # other article
        found, data = sidecar.find_previous(CFG, ARTICLE, self.root)
        self.assertEqual((found.revision, data), ("B-01", {"revision": "B-01"}))

    def test_none(self):
        self.project(ARTICLE, "B-01")
        self.assertIsNone(sidecar.find_previous(CFG, ARTICLE, self.root))
        self.assertIsNone(sidecar.find_previous(CFG, "922-S7-09-00003", self.root))

    def test_format_suffix_for_the_batch(self):
        square = self.project(ARTICLE, "A-01", {"resolution": [2000, 2000]})
        wide = self.project(ARTICLE, "B-01", {"resolution": [4000, 2250]})
        hand = self.project(ARTICLE, "C-01", {"resolution": [1000, 800]})
        none = self.project(ARTICLE, "D-01")
        broken = self.project(ARTICLE, "E-01", text="{")
        self.assertEqual([sidecar.format_suffix(CFG, f) for f in (square, wide, hand, none, broken)],
                         ["_1x1", "", "_5x4", "", ""])

    def test_image_count_of_a_square_project(self):
        found = self.project(ARTICLE, "A-01", {"resolution": [2000, 2000]})
        output = found.blend.parent / CFG["folders"]["output"]
        output.mkdir()
        (output / f"{ARTICLE}_A-01_Grey_Front_1x1.png").write_bytes(b"")
        (output / f"{ARTICLE}_A-01_Grey_Side.png").write_bytes(b"")          # 16:9 image
        done, total = project.image_count(CFG, found, sidecar.format_suffix(CFG, found))
        self.assertEqual(done, 1)


@unittest.skipUnless(LIBRARY.is_file(), f"material library not found: {LIBRARY}")
class TestChoices(unittest.TestCase):
    """Materials chosen by hand are remembered per part and slot (custom property
    dis_render_choice); rule results are not."""

    def setUp(self):
        bpy.ops.wm.read_homefile(use_empty=True)
        self.library = materials.load_library(LIBRARY, CFG["materials"]["presets"])
        self.bushes = [self.part("Split Bush top M2", [(0.973, 0.965, 1.0)]) for _ in range(2)]
        self.screw = self.part("ISO 4762 - M4 x 20", [(0.5, 0.5, 0.5)])
        self.objects = [*self.bushes, self.screw]
        props = materials.propose(self.objects, materials.load_rules(CFG["materials"]),
                                  CFG["materials"]["fallback"])
        materials.apply(props, self.library)

    def tearDown(self):
        bpy.ops.wm.read_homefile(use_empty=True)

    def part(self, name, colors):
        mesh = bpy.data.meshes.new(name)
        for i, rgb in enumerate(colors):
            mat = bpy.data.materials.new(f"{name}_{i}")
            node = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
            node.inputs["Base Color"].default_value = (*rgb, 1.0)
            mesh.materials.append(mat)
        obj = bpy.data.objects.new(name, mesh)
        bpy.context.scene.collection.objects.link(obj)
        return obj

    def test_rules_are_no_choice(self):
        self.assertEqual(materials.choices(self.objects), {})

    def test_preset_and_original(self):
        materials.assign(self.bushes, 0, self.library["Copper"])
        self.assertEqual(materials.choices(self.objects), {"Split Bush top M2": {"0": "Copper"}})
        materials.assign([self.screw], 0, materials.original_material(self.screw, 0))
        self.assertEqual(materials.choices(self.objects),
                         {"ISO 4762 - M4 x 20": {"0": ""}, "Split Bush top M2": {"0": "Copper"}})

    def test_apply_choices(self):
        choices = {"Split Bush top M2": {"0": "Copper Dark"},
                   "ISO 4762 - M4 x 20": {"0": "", "3": "Copper"},      # slot 3: not there
                   "Gone in this revision": {"0": "Copper"}}
        self.assertEqual(materials.apply_choices(self.objects, choices, self.library), 2)
        self.assertEqual({o.material_slots[0].material.name for o in self.bushes}, {"Copper Dark"})
        self.assertEqual(self.screw.material_slots[0].material.name, "ISO 4762 - M4 x 20_0")
        self.assertEqual(materials.to_check(self.objects), {})             # checked by hand
        self.assertEqual(materials.choices(self.objects)["Split Bush top M2"], {"0": "Copper Dark"})

    def test_unknown_preset_skipped(self):
        choices = {"Split Bush top M2": {"0": "Gold"}}
        self.assertEqual(materials.apply_choices(self.objects, choices, self.library), 0)


@unittest.skipUnless(TEMPLATE.is_file(), f"template not found: {TEMPLATE}")
class TestCollectAndApply(unittest.TestCase):
    """The template's Test Monkey stands in for the product (the one root in OBJEKT)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        bpy.ops.wm.open_mainfile(filepath=str(TEMPLATE), load_ui=False)
        self.scene = bpy.context.scene
        project.store_info(self.scene, ARTICLE, "B-01", "FaradayCup_30mm")
        self.root = pipeline.product_root(CFG)

    def tearDown(self):
        bpy.ops.wm.read_homefile(use_empty=True)
        self.tmp.cleanup()

    def test_collect(self):
        pipeline.turn_product(CFG, "Z", 90)
        data = sidecar.collect(CFG, self.scene)
        self.assertEqual((data["version"], data["article"], data["revision"], data["short_name"]),
                         (sidecar.VERSION, ARTICLE, "B-01", "FaradayCup_30mm"))
        self.assertEqual(data["resolution"], [4000, 2250])
        self.assertEqual(data["materials"], {})
        rotation = self.root.matrix_world.to_3x3().normalized()
        self.assertTrue(all(math.isclose(data["orientation"][i][j], rotation[i][j], abs_tol=1e-5)
                            for i in range(3) for j in range(3)))
        json.dumps(data)                                    # plain JSON, no Blender types

    def test_apply_turns_and_frames_again(self):
        turned = (Matrix.Rotation(math.radians(180), 3, "Z")
                  @ self.root.matrix_world.to_3x3().normalized())
        data = {"resolution": [3000, 3000], "orientation": [list(row) for row in turned]}
        camera = bpy.data.objects["Frontansicht"].data
        taken = sidecar.apply(CFG, data)
        self.assertEqual((taken.format, taken.orientation, taken.materials), (True, True, 0))
        self.assertEqual((self.scene.render.resolution_x, self.scene.render.resolution_y), (3000, 3000))
        rotation = self.root.matrix_world.to_3x3().normalized()
        self.assertLess(rotation.to_quaternion().rotation_difference(turned.to_quaternion()).angle, 1e-5)
        lens = camera.lens
        pipeline.reframe(CFG, self.root)                    # already framed for the new state
        self.assertAlmostEqual(camera.lens, lens, places=4)

    def test_apply_the_same_state_takes_nothing(self):
        taken = sidecar.apply(CFG, sidecar.collect(CFG, self.scene))
        self.assertEqual((taken.format, taken.orientation, taken.materials), (False, False, 0))

    def test_turntable_is_kept_and_taken_over(self):
        from dis_render.core import turntable
        self.assertNotIn("turntable", sidecar.collect(CFG, self.scene))        # only the defaults
        settings = {"camera": "Front", "background": "Blue", "format": "16:9"}
        turntable.store(self.scene, settings)
        data = json.loads(json.dumps(sidecar.collect(CFG, self.scene)))
        self.assertEqual(data["turntable"], settings)
        del self.scene[turntable.KEY]
        taken = sidecar.apply(CFG, data)
        self.assertTrue(taken.turntable)
        self.assertEqual(turntable.read(self.scene, CFG["turntable"]), settings)
        del self.scene[turntable.KEY]

    def test_cut_is_kept_and_taken_over(self):
        from dis_render.core import cut
        settings = cut.settings_for(CFG["cut"], "quarter", "right")
        cut.store(self.scene, settings)
        data = sidecar.collect(CFG, self.scene)
        self.assertEqual(data["cut"], settings)
        cut.store(self.scene, None)
        self.assertNotIn("cut", sidecar.collect(CFG, self.scene))
        taken = sidecar.apply(CFG, data)
        self.assertTrue(taken.cut)
        self.assertEqual(cut.read(self.scene), settings)
        self.assertFalse(cut.is_shown(CFG))                # only stored, not shown

    def test_on_save_only_for_projects_of_the_tool(self):
        blend = Path(self.tmp.name) / f"{ARTICLE}_B-01.blend"
        json_file = sidecar.path_for(CFG, self.tmp.name, ARTICLE, "B-01")
        bpy.app.handlers.save_post.append(sidecar.on_save)
        try:
            bpy.ops.wm.save_as_mainfile(filepath=str(blend))
            self.assertEqual(sidecar.read(json_file)["resolution"], [4000, 2250])
            json_file.unlink()
            del self.scene[project.INFO_KEY]                # like an old project built by hand
            bpy.ops.wm.save_mainfile()
            self.assertFalse(json_file.exists())
        finally:
            bpy.app.handlers.save_post.remove(sidecar.on_save)
