import os
import tempfile
import unittest
from pathlib import Path

import bpy

from dis_render.core import config, project
from fixtures import STEP_931, TEMPLATE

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
        self.assertEqual(project.render_file_name(CFG["naming"], "922-S7-09-00003", "B-01", "Blue", "Front", ""),
                         "922-S7-09-00003_B-01_Blue_Front.png")          # CLAUDE.md convention

    def test_follows_a_changed_scheme(self):
        naming = {"render_file": "{camera}-{background}-{article}.png"}
        self.assertEqual(project.render_file_name(naming, "931-S7-09-00026", "B-01", "Grey", "ISO_Left", ""),
                         "ISO_Left-Grey-931-S7-09-00026.png")

    def test_format_suffix(self):
        """Nathan, 18.12.2026: 1:1 images next to the 16:9 ones get a suffix."""
        self.assertEqual(project.render_file_name(CFG["naming"], "922-S7-09-00003", "B-01", "Blue",
                                                  "Front", "_1x1"),
                         "922-S7-09-00003_B-01_Blue_Front_1x1.png")


class TestCheckIds(unittest.TestCase):
    naming = CFG["naming"]

    def test_valid(self):
        for article, revision in (("931-S7-09-00026", "B-01"), ("922-S7-10-00001", "A-01")):
            project.check_ids(self.naming, article, revision)          # no exception

    def test_invalid(self):
        for article, revision in (("931-S7-09-0026", "B-01"),         # one digit short
                                  ("931-S7-09-00026", "B01"),         # dash missing
                                  (" 931-S7-09-00026", "B-01"),       # leading blank
                                  ("931-S7-09-00026\n", "B-01"),      # "$" alone would let this pass
                                  ("931-S7-09-00026", "b-01")):
            with self.subTest(article=article, revision=revision):
                with self.assertRaises(ValueError):
                    project.check_ids(self.naming, article, revision)

    def test_messages_in_german_with_an_example(self):
        """Colleagues without Blender experience read these in the panel: no regex."""
        for article, revision, words in (("931-S7-09-0026", "B-01", ("Artikelnummer", "931-S7-09-00026")),
                                         ("931-S7-09-00026", "B01", ("Revision „B01“", "B-01"))):
            with self.subTest(article=article, revision=revision):
                with self.assertRaises(ValueError) as ctx:
                    project.check_ids(self.naming, article, revision)
                for word in words:
                    self.assertIn(word, str(ctx.exception))
                self.assertNotIn("\\d", str(ctx.exception))
        with self.assertRaises(ValueError) as ctx:
            project.project_paths(CFG, "C:/x", "931-S7-09-00026", "B-01", "Faraday Cup")
        self.assertIn("Kurzname „Faraday Cup“", str(ctx.exception))
        self.assertIn("FaradayCup_30mm", str(ctx.exception))


class TestFindCategoryFolder(unittest.TestCase):
    pattern = CFG["naming"]["category_folder_pattern"]

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        for name in ("931_Faraday_Cups", "922_Electrostatic_Deflectors", "Slit System"):
            os.mkdir(os.path.join(self.tmp.name, name))
        open(os.path.join(self.tmp.name, "933_notes.txt"), "w").close()   # a file, not a folder

    def tearDown(self):
        self.tmp.cleanup()

    def find(self, article):
        return project.find_category_folder(self.tmp.name, article, self.pattern)

    def test_by_class_number(self):
        self.assertEqual(self.find("931-S7-09-00026").name, "931_Faraday_Cups")
        self.assertEqual(self.find("922-S7-09-00003").name, "922_Electrostatic_Deflectors")

    def test_none_when_missing_or_only_a_file(self):
        self.assertIsNone(self.find("999-S7-09-00001"))
        self.assertIsNone(self.find("933-S7-09-00001"))

    def test_ambiguous(self):
        os.mkdir(os.path.join(self.tmp.name, "931_Old"))
        with self.assertRaises(ValueError):
            self.find("931-S7-09-00026")

    @unittest.skipUnless(os.path.isdir(CFG["paths"]["marketing_root"]), "marketing folder not found")
    def test_real_marketing_folder(self):
        folder = project.find_category_folder(CFG["paths"]["marketing_root"], "931-S7-09-00026", self.pattern)
        self.assertEqual(folder.name, "931_Faraday_Cups")


class TestRenderFileNames(unittest.TestCase):
    def test_every_camera_with_every_background(self):
        names = project.render_file_names(CFG, "931-S7-09-00026", "B-01")
        n = sum(c["enabled"] for c in CFG["cameras"]) * len(CFG["backgrounds"]) - 1
        self.assertEqual(len(names), n)                       # 8 × 5, no shadow from above
        self.assertEqual(len(set(names)), n)
        self.assertEqual(names[:2], ["931-S7-09-00026_B-01_Grey_Front.png",     # render order:
                                     "931-S7-09-00026_B-01_Bright_Front.png"])  # camera, then background
        self.assertFalse(any("_Back.png" in name for name in names))          # disabled camera

    def test_format_suffix_on_every_name(self):
        names = project.render_file_names(CFG, "931-S7-09-00026", "B-01", "_1x1")
        self.assertTrue(all(name.endswith("_1x1.png") for name in names))


class TestFindProjects(unittest.TestCase):
    """Project files two levels down: <category>/<project folder>/<article>_<revision>.blend."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        for rel in ("931_Faraday_Cups/931-S7-09-00026_B-01_FaradayCup_30mm/931-S7-09-00026_B-01.blend",
                    "922_Deflectors/922-S7-09-00003_B-01_Deflector_ISO-F100/922-S7-09-00003_B-01.blend",
                    "931_Faraday_Cups/931-S7-10-00001_A-01_X/931-S7-10-00001_A-01.blend",
                    # not projects of the scheme:
                    "931_Faraday_Cups/931-S7-09-00026_B-01_FaradayCup_30mm/931-S7-09-00026_B-01.blend1",
                    "931_Faraday_Cups/931-S7-09-00006_A-01_X/Faraday Cup 3W New Studio.blend",
                    "931_Faraday_Cups/931-S7-09-00011_A-01_X/931-S7-09-00011_A-01 Join.blend",
                    "931_Faraday_Cups/931-S7-09-00012_B01_X/931-S7-09-00012_B01.blend",
                    "931_Faraday_Cups/931-S7-09-00013_A-01.blend",                      # one level too high
                    "911_EBIS/Animation/Old/911-S7-09-00001_A-01.blend"):               # one level too deep
            path = self.root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"")

    def tearDown(self):
        self.tmp.cleanup()

    def test_scheme_and_order(self):
        found = project.find_projects(CFG, self.root)
        self.assertEqual([(f.article, f.revision) for f in found],                  # sorted by path
                         [("922-S7-09-00003", "B-01"), ("931-S7-09-00026", "B-01"), ("931-S7-10-00001", "A-01")])
        self.assertEqual(found[0].blend, self.root / "922_Deflectors" / "922-S7-09-00003_B-01_Deflector_ISO-F100"
                         / "922-S7-09-00003_B-01.blend")

    def test_follows_a_changed_scheme(self):
        cfg = dict(CFG, naming=dict(CFG["naming"], blend_file="{revision}_{article}.blend"))
        path = self.root / "933_Wien" / "P" / "C-01_933-S7-09-00016.blend"
        path.parent.mkdir(parents=True)
        path.write_bytes(b"")
        found = project.find_projects(cfg, self.root)
        self.assertEqual([(f.article, f.revision) for f in found], [("933-S7-09-00016", "C-01")])

    def test_pattern_has_no_wildcard_dot(self):
        pattern = project.blend_name_pattern(CFG["naming"])
        self.assertIsNone(pattern.fullmatch("931-S7-09-00026_B-01xblend"))          # "." is a real dot
        self.assertEqual(pattern.fullmatch("931-S7-09-00026_B-01.blend")["revision"], "B-01")

    def test_root_from_config(self):
        cfg = dict(CFG, paths=dict(CFG["paths"], marketing_root=str(self.root)))
        self.assertEqual(len(project.find_projects(cfg)), 3)

    def test_image_count(self):
        found = project.find_projects(CFG, self.root)[1]                            # 931-S7-09-00026_B-01
        output = found.blend.parent / CFG["folders"]["output"]
        n = len(project.render_file_names(CFG, found.article, found.revision))
        self.assertEqual(project.image_count(CFG, found), (0, n))                   # no output folder yet
        output.mkdir()
        for name in ("931-S7-09-00026_B-01_Grey_Front.png", "931-S7-09-00026_B-01_Blue_Top.png",
                     "931-S7-09-00026_B-01_FaradayCup_30mm_Grey_Front.png",          # old naming
                     "931-S7-09-00026_B-01_Grey_Back.png"):                         # disabled camera
            (output / name).write_bytes(b"")
        self.assertEqual(project.image_count(CFG, found), (2, n))

    @unittest.skipUnless(os.path.isdir(CFG["paths"]["marketing_root"]), "marketing folder not found")
    def test_real_marketing_folder(self):
        found = project.find_projects(CFG)
        self.assertIn(("931-S7-09-00026", "B-01"), [(f.article, f.revision) for f in found])
        self.assertTrue(all(f.blend.is_file() for f in found))


class TestProjectPaths(unittest.TestCase):
    def paths(self, short_name="FaradayCup_30mm", article="931-S7-09-00026", revision="B-01"):
        return project.project_paths(CFG, "D:/Marketing/931_Faraday_Cups", article, revision, short_name)

    def test_naming_scheme(self):
        p = self.paths()
        folder = Path("D:/Marketing/931_Faraday_Cups/931-S7-09-00026_B-01_FaradayCup_30mm")
        self.assertEqual(p.folder, folder)
        self.assertEqual(p.blend, folder / "931-S7-09-00026_B-01.blend")      # without short name
        self.assertEqual((p.output.name, p.objects.name, p.sequences.name),
                         ("Medien-Output", "Objekt-Files", "Render"))
        for sub in (p.blend, p.output, p.objects, p.sequences):
            self.assertEqual(sub.parent, folder)

    def test_existing_short_names_are_valid(self):
        for name in ("FaradayCup_30mm", "Einzel_Lens_ISO-F100", "FaradayCup_CF63-250mm_WaterCooled_200W",
                     "Deflector_ISO-F100"):
            self.paths(short_name=name)                                         # no exception

    def test_invalid_input(self):
        for kwargs in ({"short_name": "Faraday Cup"}, {"short_name": "Cup/30"}, {"short_name": ""},
                       {"short_name": "_lead"}, {"short_name": "Ablenkeinheit_ü"},
                       {"article": "931-S7-09-0026"}, {"revision": "B01"}):
            with self.subTest(**kwargs):
                with self.assertRaises(ValueError):
                    self.paths(**kwargs)

    @unittest.skipUnless(os.path.isdir(CFG["paths"]["marketing_root"]), "marketing folder not found")
    def test_matches_an_existing_project(self):
        p = project.project_paths(CFG, project.find_category_folder(
            CFG["paths"]["marketing_root"], "931-S7-09-00026", CFG["naming"]["category_folder_pattern"]),
            "931-S7-09-00026", "B-01", "FaradayCup_30mm")
        self.assertTrue(p.blend.is_file())
        self.assertTrue(p.output.is_dir())


@unittest.skipUnless(TEMPLATE.is_file() and STEP_931.is_file(), "template or 931 STEP not found")
class TestCreateProject(unittest.TestCase):
    """In a temporary marketing folder – never on the real drive."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.template_mtime = os.path.getmtime(TEMPLATE)
        category = Path(self.tmp.name) / "931_Faraday_Cups"           # does not exist yet
        self.paths = project.project_paths(CFG, category, "931-S7-09-00026", "B-01", "FaradayCup_30mm")

    def tearDown(self):
        bpy.ops.wm.read_homefile(use_empty=True)
        self.tmp.cleanup()

    def test_creates_folders_step_and_project_file(self):
        step = project.create_project(CFG, self.paths, STEP_931)
        self.assertEqual(Path(bpy.data.filepath), self.paths.blend)   # the open file is the project
        for folder in (self.paths.output, self.paths.objects, self.paths.sequences):
            self.assertTrue(folder.is_dir(), folder)
        self.assertEqual(step, self.paths.objects / STEP_931.name)
        self.assertEqual(step.stat().st_size, STEP_931.stat().st_size)
        self.assertNotIn("Test Monkey", bpy.data.objects)

    def test_saved_file_has_studio_without_placeholder(self):
        project.create_project(CFG, self.paths, STEP_931)
        bpy.ops.wm.read_homefile(use_empty=True)
        bpy.ops.wm.open_mainfile(filepath=str(self.paths.blend))
        self.assertNotIn("Test Monkey", bpy.data.objects)
        self.assertIn(CFG["template"]["cyclorama"], bpy.data.objects)
        for cam in CFG["cameras"]:
            self.assertIn(cam["object"], bpy.data.objects)

    def test_existing_project_is_protected(self):
        """Nathan, 27.11.2026: an existing project file is only replaced when asked to."""
        project.create_project(CFG, self.paths, STEP_931)
        with self.assertRaises(FileExistsError):
            project.create_project(CFG, self.paths, STEP_931)

    def test_overwrite_with_the_step_already_in_the_project(self):
        step = project.create_project(CFG, self.paths, STEP_931)
        project.create_project(CFG, self.paths, step, overwrite=True)  # copy onto itself is skipped
        self.assertEqual([p.name for p in self.paths.objects.iterdir()], [STEP_931.name])

    def test_template_never_written(self):
        project.create_project(CFG, self.paths, STEP_931)
        self.assertEqual(os.path.getmtime(TEMPLATE), self.template_mtime)


class TestProjectInfo(unittest.TestCase):
    def test_survives_save_and_reload(self):
        bpy.ops.wm.read_homefile(use_empty=True)
        self.assertIsNone(project.read_info(bpy.context.scene))     # not made by the tool
        project.store_info(bpy.context.scene, "931-S7-09-00026", "B-01", "FaradayCup_30mm")
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "info.blend")
            bpy.ops.wm.save_as_mainfile(filepath=path)
            bpy.ops.wm.read_homefile(use_empty=True)
            bpy.ops.wm.open_mainfile(filepath=path)
            info = project.read_info(bpy.context.scene)
            bpy.ops.wm.read_homefile(use_empty=True)
        self.assertEqual(info, {"article": "931-S7-09-00026", "revision": "B-01",
                                "short_name": "FaradayCup_30mm"})
        self.assertIs(type(info), dict)



class TestShortNames(unittest.TestCase):
    def test_from_the_catalog_description(self):
        for description, short in (("Faraday Cup, CF63 air cooled", "Faraday_Cup_CF63_air_cooled"),
                                   ("Wien Filter CF63 - 4 BNC-Pins", "Wien_Filter_CF63_4_BNC-Pins"),
                                   ("Source + Extraction Assembly, ECRIS-2.45 (GHz)",
                                    "Source_Extraction_Assembly_ECRIS-2_45_GHz"),
                                   ("TOF-RGA (ARIS)", "TOF-RGA_ARIS"),
                                   ("Deflector Assembly ISO-F100", "Deflector_Assembly_ISO-F100")):
            with self.subTest(description):
                self.assertEqual(project.short_name_from(description), short)
                self.assertRegex(short, CFG["naming"]["short_name_pattern"])        # usable as is

    def test_from_an_existing_project(self):
        with tempfile.TemporaryDirectory() as tmp:
            for rel in ("933_Wien/933-S7-09-00016_B-01_Wien_Filter_CF63/933-S7-09-00016_B-01.blend",
                        "933_Wien/933-S7-09-00016_B-05_Wien_Filter_CF63_new/933-S7-09-00016_B-05.blend",
                        "933_Wien/933-S7-09-00013_B-05_Other/933-S7-09-00013_B-05.blend",
                        "933_Wien/933-S7-09-00020 Wien Filter/933-S7-09-00020_A-06.blend"):   # folder off-scheme
                path = Path(tmp) / rel
                path.parent.mkdir(parents=True)
                path.write_bytes(b"")
            name = project.existing_short_name
            self.assertEqual(name(CFG, "933-S7-09-00016", tmp), "Wien_Filter_CF63_new")     # newest revision
            self.assertEqual(name(CFG, "933-S7-09-00013", tmp), "Other")
            self.assertIsNone(name(CFG, "933-S7-09-00020", tmp))
            self.assertIsNone(name(CFG, "931-S7-09-00009", tmp))
