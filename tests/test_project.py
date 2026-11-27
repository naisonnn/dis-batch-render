import os
import unittest

import bpy

from dis_render.core import config, project
from fixtures import TEMPLATE

CFG = config.load_config()


@unittest.skipUnless(TEMPLATE.is_file(), f"template not found: {TEMPLATE}")
class TestRemovePlaceholdersInTemplate(unittest.TestCase):
    def setUp(self):
        self.mtime = os.path.getmtime(TEMPLATE)
        bpy.ops.wm.open_mainfile(filepath=str(TEMPLATE), load_ui=False)

    def test_test_monkey_with_mesh_and_material(self):
        removed = project.remove_placeholders(CFG["template"]["placeholder_objects"])
        self.assertEqual(removed, ["Test Monkey"])
        self.assertNotIn("Test Monkey", bpy.data.objects)
        self.assertNotIn("Test Monkey", bpy.data.meshes)
        self.assertNotIn("Testcolor Monkey Orange", bpy.data.materials)
        self.assertEqual(len(bpy.data.collections[CFG["template"]["product_collection"]].objects), 0)

    def test_second_call_and_unknown_names(self):
        project.remove_placeholders(["Test Monkey"])
        self.assertEqual(project.remove_placeholders(["Test Monkey", "Not There"]), [])

    def test_template_file_untouched(self):
        project.remove_placeholders(CFG["template"]["placeholder_objects"])
        self.assertEqual(os.path.getmtime(TEMPLATE), self.mtime)


class TestRemovePlaceholdersSharedData(unittest.TestCase):
    def setUp(self):
        bpy.ops.wm.read_homefile(use_empty=True)
        self.shared_mat = bpy.data.materials.new("shared")
        self.own_mat = bpy.data.materials.new("own")
        mesh = bpy.data.meshes.new("placeholder_mesh")
        mesh.materials.append(self.own_mat)
        mesh.materials.append(self.shared_mat)
        self.placeholder = self.link(bpy.data.objects.new("Placeholder", mesh))
        other_mesh = bpy.data.meshes.new("other_mesh")
        other_mesh.materials.append(self.shared_mat)
        self.other = self.link(bpy.data.objects.new("Other", other_mesh))

    @staticmethod
    def link(obj):
        bpy.context.scene.collection.objects.link(obj)
        return obj

    def test_keeps_what_others_still_use(self):
        self.assertEqual(project.remove_placeholders(["Placeholder"]), ["Placeholder"])
        self.assertNotIn("placeholder_mesh", bpy.data.meshes)
        self.assertNotIn("own", bpy.data.materials)
        self.assertIn("shared", bpy.data.materials)          # still on "Other"
        self.assertIs(self.other.material_slots[0].material, self.shared_mat)

    def test_shared_mesh_stays(self):
        twin = self.link(bpy.data.objects.new("Twin", self.placeholder.data))
        project.remove_placeholders(["Placeholder"])
        self.assertIn("placeholder_mesh", bpy.data.meshes)    # twin still uses it
        self.assertIs(twin.data.materials[0], self.own_mat)

    def test_empty_placeholder(self):
        """Objects without data (Empties) are removed and reported as well."""
        self.link(bpy.data.objects.new("Empty Placeholder", None))
        self.assertEqual(project.remove_placeholders(["Empty Placeholder"]), ["Empty Placeholder"])
        self.assertNotIn("Empty Placeholder", bpy.data.objects)


class TestRenderFileName(unittest.TestCase):
    def test_scheme_from_config(self):
        self.assertEqual(project.render_file_name(CFG["naming"], "922-S7-09-00003", "B-01", "Blue", "Front"),
                         "922-S7-09-00003_B-01_Blue_Front.png")          # CLAUDE.md convention

    def test_follows_a_changed_scheme(self):
        naming = {"render_file": "{camera}-{background}-{article}.png"}
        self.assertEqual(project.render_file_name(naming, "931-S7-09-00026", "B-01", "Grey", "ISO_Left"),
                         "ISO_Left-Grey-931-S7-09-00026.png")
