"""Operators of the assistant, run like a script would (execute, no dialog)."""
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import bpy

import dis_render
import dis_render.ui.operators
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
            self.assertEqual(bpy.ops.dis_render.batch_render.idname(), "DIS_RENDER_OT_batch_render")
        finally:
            dis_render.unregister()
        self.assertFalse(hasattr(bpy.types, "DIS_RENDER_OT_new_project"))
        self.assertFalse(hasattr(bpy.types, "DISRENDER_PT_main"))


@unittest.skipUnless(TEMPLATE.is_file(), f"template not found: {TEMPLATE}")
class TestOutputFormat(unittest.TestCase):
    """Box "Bildformat" (Nathan, 18.12.2026): format menu and long edge as scene properties;
    the template's Test Monkey stands in for the product."""

    def setUp(self):
        bpy.ops.wm.open_mainfile(filepath=str(TEMPLATE), load_ui=False)
        dis_render.register()
        self.scene = bpy.context.scene
        self.camera = self.scene.objects["Frontansicht"]

    def tearDown(self):
        dis_render.unregister()
        bpy.ops.wm.read_homefile(use_empty=True)

    def resolution(self):
        return self.scene.render.resolution_x, self.scene.render.resolution_y

    def test_reads_the_template(self):
        self.assertEqual(self.scene.dis_render_format, "16:9")
        self.assertEqual(self.scene.dis_render_long_edge, 4000)

    def test_square_frames_the_cameras_again(self):
        cfg = config.get()
        pipeline.reframe(cfg, pipeline.product_root(cfg))
        wide = self.camera.data.shift_y, self.camera.data.lens
        self.scene.dis_render_format = "1:1"
        self.assertEqual(self.resolution(), (4000, 4000))
        square = self.camera.data.shift_y, self.camera.data.lens
        self.assertNotAlmostEqual(square[1], wide[1], places=3)
        pipeline.reframe(cfg, pipeline.product_root(cfg))       # already framed for 1:1
        self.assertAlmostEqual(self.camera.data.shift_y, square[0], places=6)
        self.assertAlmostEqual(self.camera.data.lens, square[1], places=4)
        self.scene.dis_render_format = "16:9"
        self.assertAlmostEqual(self.camera.data.lens, wide[1], places=4)

    def test_long_edge_keeps_the_format(self):
        self.scene.dis_render_long_edge = 3000
        self.assertEqual(self.resolution(), (3000, 1688))
        self.scene.dis_render_format = "1:1"
        self.assertEqual(self.resolution(), (3000, 3000))

    def test_without_product(self):
        for obj in list(bpy.data.collections[config.get()["template"]["product_collection"]].objects):
            bpy.data.objects.remove(obj)
        self.scene.dis_render_format = "1:1"
        self.assertEqual(self.resolution(), (4000, 4000))

    def test_resolution_set_by_hand(self):
        self.scene.render.resolution_x, self.scene.render.resolution_y = 1000, 800
        self.assertEqual(self.scene.dis_render_long_edge, 1000)
        self.scene.dis_render_long_edge = 2000
        self.assertEqual(self.resolution(), (2000, 1600))

    def test_box_texts(self):
        from unittest import mock
        from dis_render.ui import output_format
        self.scene.dis_render_format = "1:1"
        layout = mock.MagicMock()
        output_format.draw(layout, bpy.context)
        texts = [c.kwargs["text"] for c in layout.mock_calls if "text" in c.kwargs]
        self.assertEqual(texts, ["Bildformat", "4000 × 4000 Pixel"])


class TestCutBox(unittest.TestCase):
    """Box "Schnitt" (Nathan, 21.12.2026): shape, side and camera as scene properties,
    "Schnitt zeigen" in the viewport; the template's Test Monkey is the product."""

    def setUp(self):
        bpy.ops.wm.open_mainfile(filepath=str(TEMPLATE), load_ui=False)
        dis_render.register()
        from dis_render.core import cut
        self.cut, self.scene, self.cfg = cut, bpy.context.scene, config.get()

    def tearDown(self):
        dis_render.unregister()
        bpy.ops.wm.read_homefile(use_empty=True)

    def test_choosing_stores_the_cut(self):
        self.assertEqual(self.scene.dis_render_cut_shape, "none")
        self.assertFalse(bpy.ops.dis_render.show_cut.poll())       # nothing to show
        self.scene.dis_render_cut_shape = "half"
        self.assertEqual(self.cut.read(self.scene), {"shape": "half", "side": "left", "camera": "ISO_Left"})
        self.scene.dis_render_cut_side = "right"                   # the camera follows the side
        self.assertEqual(self.cut.read(self.scene)["camera"], "ISO_Right")
        self.scene.dis_render_cut_camera = "Front_Top"
        self.scene.dis_render_cut_shape = "quarter"                # keeps side and camera
        self.assertEqual(self.cut.read(self.scene), {"shape": "quarter", "side": "right", "camera": "Front_Top"})
        self.assertEqual((self.scene.dis_render_cut_side, self.scene.dis_render_cut_camera), ("right", "Front_Top"))
        self.assertFalse(self.cut.is_shown(self.cfg))              # only stored

    def test_show_and_change_while_shown(self):
        self.scene.dis_render_cut_shape = "half"
        self.assertEqual(bpy.ops.dis_render.show_cut(), {"FINISHED"})
        cutter = bpy.data.objects[self.cfg["cut"]["cutter_object"]]
        left = cutter.location.x
        self.scene.dis_render_cut_side = "right"                   # shown anew
        cutter = bpy.data.objects[self.cfg["cut"]["cutter_object"]]
        self.assertGreater(cutter.location.x, left)
        bpy.ops.dis_render.show_cut()                              # second click hides it
        self.assertFalse(self.cut.is_shown(self.cfg))
        bpy.ops.dis_render.show_cut()
        self.scene.dis_render_cut_shape = "none"                   # no cut: gone and forgotten
        self.assertFalse(self.cut.is_shown(self.cfg))
        self.assertIsNone(self.cut.read(self.scene))

    def test_turning_keeps_the_cut_shown(self):
        self.scene.dis_render_cut_shape = "half"
        bpy.ops.dis_render.show_cut()
        self.assertEqual(bpy.ops.dis_render.turn_product(axis="Z", degrees=90), {"FINISHED"})
        self.assertTrue(self.cut.is_shown(self.cfg))
        meshes = [o for o in bpy.data.collections[self.cfg["template"]["product_collection"]].all_objects
                  if o.type == "MESH"]
        self.assertTrue(all(o.modifiers.get(self.cfg["cut"]["modifier"]) for o in meshes))

    def test_box_texts(self):
        from unittest import mock
        from dis_render.ui import cut_box
        def texts():
            layout = mock.MagicMock()
            cut_box.draw(layout, bpy.context)
            return [c.kwargs["text"] for c in layout.mock_calls if "text" in c.kwargs]
        self.assertEqual(texts(), ["Schnitt"])
        self.scene.dis_render_cut_shape = "half"
        self.assertEqual(texts(), ["Schnitt", "Kamera", "Schnitt zeigen"])
        bpy.ops.dis_render.show_cut()
        self.assertEqual(texts()[-1], "Schnitt ausblenden")


class TestTurntableBox(unittest.TestCase):
    """Box "Turntable" (Nathan, 22.12.2026): camera and background per project, own format."""

    def setUp(self):
        bpy.ops.wm.open_mainfile(filepath=str(TEMPLATE), load_ui=False)
        dis_render.register()
        from dis_render.core import turntable
        self.turntable, self.scene = turntable, bpy.context.scene

    def tearDown(self):
        dis_render.unregister()
        bpy.ops.wm.read_homefile(use_empty=True)

    def values(self):
        s = self.scene
        return (s.dis_render_turntable_camera, s.dis_render_turntable_background, s.dis_render_turntable_format)

    def test_preview_button(self):
        """layout.prop with an unknown property only prints a warning: the button would be missing."""
        layout = mock.MagicMock()
        dis_render.ui.turntable_box.draw(layout, bpy.context)
        buttons = [c.args[0] for c in layout.mock_calls if c[0].endswith(".operator")]
        self.assertEqual(buttons, ["dis_render.turntable_preview"])

    def test_defaults_then_choice(self):
        self.assertEqual(self.values(), ("Front_Top", "Bright", "16:9"))
        self.assertNotIn(self.turntable.KEY, self.scene)            # looking stores nothing
        self.scene.dis_render_turntable_background = "Blue"
        self.scene.dis_render_turntable_format = "1:1"
        self.scene.dis_render_turntable_camera = "Front"
        self.assertEqual(self.values(), ("Front", "Blue", "1:1"))
        self.assertEqual(self.turntable.read(self.scene, config.get()["turntable"]),
                         {"camera": "Front", "background": "Blue", "format": "1:1"})

    def test_format_of_the_images_stays(self):
        before = (self.scene.render.resolution_x, self.scene.render.resolution_y)
        self.scene.dis_render_turntable_format = "1:1"
        self.assertEqual((self.scene.render.resolution_x, self.scene.render.resolution_y), before)

    def test_no_view_from_above_no_transparent(self):
        for prop, value in (("camera", "Top"), ("background", "Transparent")):
            with self.assertRaises(TypeError):
                setattr(self.scene, f"dis_render_turntable_{prop}", value)

    def test_a_choice_that_is_gone(self):
        self.turntable.store(self.scene, {"camera": "Back"})        # a camera that is off
        self.assertEqual(self.scene.dis_render_turntable_camera, "")


class TestImageWindow(unittest.TestCase):
    def test_without_windows(self):
        """Background Blender has no user interface: nothing to show, no error, no image loaded."""
        from dis_render.ui import image_window
        self.assertFalse(image_window.show_image("not_there.png", "Kontaktabzug"))
        self.assertNotIn("Kontaktabzug", bpy.data.images)

    def test_find_editor(self):
        """The search through windows -> areas, which show_image skips in background
        Blender. A background Blender still has one window with areas to search."""
        from dis_render.ui import image_window
        image = bpy.data.images.new("Kontaktabzug-Test", 4, 4)
        area = bpy.context.window_manager.windows[0].screen.areas[0]
        old_type = area.type
        try:
            self.assertIsNone(image_window._find_editor(image))
            area.type = "IMAGE_EDITOR"
            area.spaces.active.image = image
            self.assertEqual(image_window._find_editor(image), area)
        finally:
            area.type = old_type
            bpy.data.images.remove(image)

    def test_new_window_needs_a_user_interface(self):
        """Walks the areas to the 3D view, but background Blender cannot open a window."""
        from dis_render.ui import image_window
        wm = bpy.context.window_manager
        n = len(wm.windows)
        self.assertIn("VIEW_3D", [a.type for w in wm.windows for a in w.screen.areas])
        self.assertEqual(image_window._new_window(), (None, None))
        self.assertEqual(len(wm.windows), n)


class TestPanelTexts(unittest.TestCase):
    """draw() with a recording stand-in for the layout: which texts the panel shows."""

    def setUp(self):
        self.ops = dis_render.ui.operators
        self.saved = dict(self.ops._job)

    def tearDown(self):
        self.ops._job.update(self.saved)

    def texts(self, running, state, done, total, sheet=None, turntable=False):
        from unittest import mock
        from dis_render.core import job
        from dis_render.ui import panel
        self.ops._job.update(process=object() if running else None, sheet=sheet, turntable=turntable,
                             progress=job.Progress(state, done, total, ""))
        layout = mock.MagicMock()
        panel.DISRENDER_PT_main.draw(mock.Mock(layout=layout), bpy.context)
        return [c.kwargs["text"] for c in layout.mock_calls if "text" in c.kwargs]

    def test_contact_sheet_running(self):
        self.assertIn("Kontaktabzug: Vorbereitung …", self.texts(True, "starting", 0, 0, "x.png"))
        self.assertIn("Kontaktabzug: 3 von 8 Bildern", self.texts(True, "running", 3, 8, "x.png"))

    def test_render_running(self):
        self.assertIn("Vorbereitung …", self.texts(True, "starting", 0, 0))
        self.assertIn("3 von 32 Bildern", self.texts(True, "running", 3, 32))

    def test_done(self):
        texts = self.texts(False, "done", 8, 8, "x.png")
        self.assertIn("Kontaktabzug fertig", texts)
        self.assertNotIn("Ordner öffnen", texts)
        self.assertIn("Fertig: 32 Bilder", self.texts(False, "done", 32, 32))

    def test_turntable(self):
        self.assertIn("Turntable rendern", self.texts(False, "", 0, 0))
        self.assertIn("Turntable: 12 von 300 Bildern", self.texts(True, "running", 12, 300, turntable=True))
        self.assertIn("Vorschau: 3 von 8 Bildern", self.texts(True, "running", 3, 8, "x.png", turntable=True))
        self.assertIn("Vorschau fertig", self.texts(False, "done", 8, 8, "x.png", turntable=True))
        texts = self.texts(False, "done", 300, 300, turntable=True)
        self.assertIn("Turntable fertig", texts)

    def test_format_box_once_after_the_turn_buttons(self):
        texts = self.texts(False, "", 0, 0)
        self.assertEqual(texts.count("Bildformat"), 1)
        self.assertEqual(texts.index("Bildformat"), texts.index("Produkt drehen") + 7)

    def test_cut_render_button_only_with_a_cut(self):
        from dis_render.core import cut
        scene = bpy.context.scene
        self.assertNotIn("Schnitt rendern", self.texts(False, "", 0, 0))
        cut.store(scene, cut.settings_for(config.get()["cut"], "half", "left"))
        try:
            texts = self.texts(False, "", 0, 0)
        finally:
            cut.store(scene, None)
        self.assertIn("Schnitt rendern", texts)
        self.assertEqual(texts.index("Schnitt"), texts.index("Bildformat") + 2)

    def test_batch_box_also_while_rendering(self):
        self.assertIn("Stapel rendern …", self.texts(False, "done", 32, 32))
        self.assertIn("Stapel rendern …", self.texts(True, "running", 3, 32))    # no early return any more


class TestBatchTexts(unittest.TestCase):
    """The batch box in the panel, drawn into a recording stand-in for the layout."""

    def setUp(self):
        from dis_render.ui import batch
        self.batch = batch
        self.saved = dict(batch._batch)

    def tearDown(self):
        self.batch._batch.update(self.saved)

    def draw(self, pid=0, keep_running=False, **progress):
        from unittest import mock
        from dis_render.core import job
        p = job.Progress(**{"state": "running", "done": 0, "total": 0, "message": "", **progress})
        self.batch._batch.update(pid=pid, keep_running=keep_running, log="D:/x/batch.log", progress=p)
        layout = mock.MagicMock()
        self.batch.draw(layout)
        return layout

    def texts(self, **kwargs):
        return [c.kwargs["text"] for c in self.draw(**kwargs).mock_calls if "text" in c.kwargs]

    def test_running(self):
        layout = self.draw(pid=99, project=2, projects=3, name="922-S7-09-00003_B-01", done=8, total=32)
        texts = [c.kwargs["text"] for c in layout.mock_calls if "text" in c.kwargs]
        self.assertIn("Projekt 2 von 3:", texts)
        self.assertIn("922-S7-09-00003_B-01", texts)            # own line: the sidebar is narrow
        self.assertIn("8 von 32 Bildern", texts)
        self.assertNotIn("Stapel rendern …", texts)
        bar = [c for c in layout.mock_calls if c[0].endswith("progress")][0]
        self.assertAlmostEqual(bar.kwargs["factor"], (1 + 8 / 32) / 3)                # over the whole batch
        self.assertNotIn("Läuft auch ohne Blender weiter", texts)
        self.assertIn("Läuft auch ohne Blender weiter",
                      self.texts(pid=99, keep_running=True, project=1, projects=3))

    def test_starting(self):
        self.assertIn("Vorbereitung …", self.texts(pid=99))
        self.assertIn("Vorbereitung …", self.texts(pid=99, project=1, projects=3))    # first image not through

    def test_finished(self):
        texts = self.texts(state="done", project=3, projects=3)
        self.assertIn("Stapel rendern …", texts)
        self.assertIn("Stapel fertig: 3 von 3 Projekten", texts)
        self.assertNotIn("Protokoll öffnen", texts)
        texts = self.texts(state="done", project=3, projects=3, failed=1)
        self.assertIn("Stapel fertig: 2 von 3 Projekten", texts)
        self.assertIn("Protokoll öffnen", texts)

    def test_cancelled_and_error(self):
        self.assertIn("Stapel abgebrochen bei Projekt 2 von 3", self.texts(state="cancelled", project=2, projects=3))
        self.assertIn("Stapel abgebrochen", self.texts(state="cancelled"))
        texts = self.texts(state="error", message="KeyError: 'projects'")
        self.assertIn("Stapel-Fehler: KeyError: 'projects'", texts)
        self.assertIn("Protokoll öffnen", texts)

    def test_nothing_yet(self):
        self.batch._batch.update(pid=0, progress=None)
        from unittest import mock
        layout = mock.MagicMock()
        self.batch.draw(layout)
        self.assertEqual([c.kwargs["text"] for c in layout.mock_calls if "text" in c.kwargs],
                         ["Stapel", "Stapel rendern …"])


LIBRARY = config.package_path(config.load_config()["paths"]["material_library"])


@unittest.skipUnless(LIBRARY.is_file(), f"material library not found: {LIBRARY}")
class TestMaterialCheck(unittest.TestCase):
    """Box "Materialien" and its operators, on hand-made parts in the product collection
    (Nathan, 04.12.2026: check list + selected part, local view, render hint)."""
    WHITE = (0.973, 0.965, 1.0)

    def setUp(self):
        bpy.ops.wm.read_homefile(use_empty=True)
        dis_render.register()
        from dis_render.core import materials
        from dis_render.ui import material_check
        self.materials, self.mc = materials, material_check
        cfg = config.get()
        self.collection = bpy.data.collections.new(cfg["template"]["product_collection"])
        bpy.context.scene.collection.children.link(self.collection)
        self.bushes = [self.part("Split Bush top M2", [self.WHITE]) for _ in range(2)]
        self.magnet = self.part("Magnet NE1000", [])
        self.screw = self.part("ISO 4762 - M4 x 20", [(0.5, 0.5, 0.5)])
        library = materials.load_library(LIBRARY, cfg["materials"]["presets"])
        props = materials.propose(self.collection.all_objects,
                                  materials.load_rules(cfg["materials"]),
                                  cfg["materials"]["fallback"])
        materials.apply(props, library)

    def tearDown(self):
        dis_render.unregister()
        bpy.ops.wm.read_homefile(use_empty=True)

    def part(self, name, colors):
        mesh = bpy.data.meshes.new(name)
        for i, rgb in enumerate(colors):
            mat = bpy.data.materials.new(f"{name}_{i}")
            node = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
            node.inputs["Base Color"].default_value = (*rgb, 1.0)
            mesh.materials.append(mat)
        obj = bpy.data.objects.new(name, mesh)
        self.collection.objects.link(obj)
        return obj

    def texts(self, draw):
        from unittest import mock
        layout = mock.MagicMock()
        result = draw(layout)
        return result, [c.kwargs["text"] for c in layout.mock_calls if "text" in c.kwargs]

    def box(self):
        return self.texts(lambda layout: self.mc.draw(layout, bpy.context))

    def test_lists_the_parts_to_check(self):
        n, texts = self.box()
        self.assertEqual(n, 2)
        self.assertIn("Bitte prüfen (2):", texts)
        self.assertIn("Split Bush top M2 (x2)", texts)        # both bushes in one row
        self.assertIn("Originalfarbe", texts)                 # the bushes are still white
        self.assertIn("Magnet NE1000", texts)
        self.assertIn("Stainless Steel.001", texts)           # the magnet's provisional preset
        self.assertIn("Teil anklicken zum Ändern", texts)
        self.assertNotIn("Zurück zur Kamera", texts)          # not in the local view

    def test_choosing_a_material_checks_the_part(self):
        result = bpy.ops.dis_render.set_material(part="Split Bush top M2", slot=0,
                                                 material="Stainless Steel")
        self.assertEqual(result, {"FINISHED"})
        self.assertEqual([b.material_slots[0].material.name for b in self.bushes],
                         ["Stainless Steel"] * 2)
        bpy.ops.dis_render.set_material(part="Magnet NE1000", slot=0,
                                        material="Stainless Steel.001")   # confirm it
        n, texts = self.box()
        self.assertEqual(n, 0)
        self.assertIn("Alle Materialien geprüft", texts)

    def test_back_to_the_original_colour(self):
        original = self.materials.original_material(self.screw, 0)
        self.assertEqual(self.mc.choices(self.screw, 0)[-1],
                         (original.name, "Originalfarbe aus der .STEP-Datei"))
        bpy.ops.dis_render.set_material(part="ISO 4762 - M4 x 20", slot=0,
                                        material=original.name)
        self.assertIs(self.screw.material_slots[0].material, original)
        self.assertEqual(self.mc.material_text(self.screw, 0), "Originalfarbe")

    def test_no_original_choice_without_colour(self):
        self.assertEqual([name for name, _ in self.mc.choices(self.magnet, 0)],
                         config.get()["materials"]["presets"])

    def test_selected_part(self):
        bpy.context.view_layer.objects.active = self.screw
        _, texts = self.box()
        self.assertIn("Ausgewähltes Teil:", texts)
        self.assertIn("ISO 4762 - M4 x 20", texts)
        self.assertIn("Stainless Steel", texts)
        self.assertNotIn("Teil anklicken zum Ändern", texts)

    def test_unknown_material_changes_nothing(self):
        with self.assertRaises(RuntimeError):                 # report({"ERROR"}) in a script
            bpy.ops.dis_render.set_material(part="Magnet NE1000", slot=0, material="Gold")
        self.assertEqual(self.magnet.material_slots[0].material.name, "Stainless Steel.001")

    def test_preset_missing_in_the_library_is_a_message(self):
        presets = config.get()["materials"]["presets"]
        presets.append("Gold")
        try:
            with self.assertRaises(RuntimeError) as ctx:      # report({"ERROR"}) in a script
                bpy.ops.dis_render.set_material(part="Magnet NE1000", slot=0, material="Gold")
        finally:
            presets.remove("Gold")
        self.assertIn("Presets fehlen", str(ctx.exception))
        self.assertNotIn("Traceback", str(ctx.exception))
        self.assertEqual(self.magnet.material_slots[0].material.name, "Stainless Steel.001")

    def test_show_needs_a_3d_view(self):
        self.assertFalse(bpy.ops.dis_render.show_part.poll())     # background: no 3D view
        self.assertIsNone(self.mc.shown_part(bpy.context, list(self.collection.all_objects)))

    def test_hint_in_the_render_box(self):
        from unittest import mock
        from dis_render.ui import panel
        ops = dis_render.ui.operators
        saved = dict(ops._job)
        try:
            ops._job.update(process=None, progress=None)
            _, texts = self.texts(lambda layout: panel.DISRENDER_PT_main.draw(
                mock.Mock(layout=layout), bpy.context))
        finally:
            ops._job.update(saved)
        self.assertIn("2 Teile noch ungeprüft", texts)
        self.assertIn("Materialien", texts)

    def test_no_box_without_product(self):
        bpy.ops.wm.read_homefile(use_empty=True)
        n, texts = self.box()
        self.assertEqual((n, texts), (0, []))


class TestCatalogInDialog(unittest.TestCase):
    """The product menu of "Neues Projekt …" (DESIGN §9): catalog from the first readable
    file, the copy if the original cannot be reached; choosing a product fills the fields."""

    def setUp(self):
        from test_catalog import BODY, HEAD, write_catalog
        self.ops = dis_render.ui.operators
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.copy = self.root / "copy.xlsx"
        write_catalog(self.copy, HEAD + BODY)
        self.original = self.root / "server" / "original.xlsx"
        self.saved_env = os.environ.get(config.ENV_VAR)
        self.use([self.original, self.copy])

    def tearDown(self):
        if self.saved_env is None:
            os.environ.pop(config.ENV_VAR, None)
        else:
            os.environ[config.ENV_VAR] = self.saved_env
        config.get.cache_clear()
        self.ops._catalog.update(file=None, products=[], error="", items=[])
        self.tmp.cleanup()

    def use(self, catalogs):
        override = self.root / "config.toml"
        listed = ", ".join(f'"{Path(c).as_posix()}"' for c in catalogs)
        override.write_text(f'[paths]\nmarketing_root = "{self.root.as_posix()}"\ncatalog = [{listed}]\n',
                            encoding="utf-8")
        os.environ[config.ENV_VAR] = str(override)
        config.get.cache_clear()
        self.ops.load_catalog()

    def dialog_texts(self):
        from unittest import mock
        layout = mock.MagicMock()
        self.ops.DISRENDER_OT_new_project.draw(mock.Mock(layout=layout), bpy.context)
        return [c.kwargs["text"] for c in layout.mock_calls if "text" in c.kwargs]

    def test_menu_from_the_copy(self):
        self.assertEqual(self.ops._catalog["file"], self.copy)
        items = self.ops._product_items(None, bpy.context)
        self.assertEqual(items[0][0], self.ops.NO_PRODUCT)                       # typing stays possible
        self.assertEqual([i[1] for i in items if i[0] == ""],                     # category headings
                         ["902 - Ion Irradiation Facility", "931 - Faraday Cups"])
        self.assertIn(("931-S7-09-00009", "931-S7-09-00009   Faraday Cup, CF63 air cooled", "Revision C-01"),
                      items)
        self.assertIn("Revision fehlt im Katalog", [i[2] for i in items if i[0] == "931-S7-09-00002"])
        self.assertTrue(any("Original nicht erreichbar" in t for t in self.dialog_texts()))

    def test_original_reachable(self):
        self.original.parent.mkdir()
        self.original.write_bytes(self.copy.read_bytes())
        self.use([self.original, self.copy])
        self.assertEqual(self.ops._catalog["file"], self.original)
        self.assertFalse(any("Original" in t or "Katalog" in t for t in self.dialog_texts()))

    def test_no_catalog(self):
        self.use([self.original])
        self.assertEqual(self.ops._product_items(None, bpy.context), [self.ops._catalog["items"][0]])
        self.assertIn("Kein Produktkatalog erreichbar - bitte von Hand ausfüllen", self.dialog_texts())
        self.use([])
        self.assertIsNone(self.ops._catalog["file"])

    def test_unreadable_catalog(self):
        self.copy.write_bytes(b"not an xlsx")
        self.use([self.copy])
        self.assertEqual(self.ops._catalog["products"], [])
        self.assertTrue(any(t.startswith("Katalog nicht lesbar:") for t in self.dialog_texts()))

    def test_choosing_fills_the_fields(self):
        from types import SimpleNamespace
        props = SimpleNamespace(article="", revision="", short_name="")
        self.ops.fill_from_product(props, "931-S7-09-00009")
        self.assertEqual(vars(props), {"article": "931-S7-09-00009", "revision": "C-01",
                                       "short_name": "Faraday_Cup_CF63_air_cooled"})
        self.ops.fill_from_product(props, "931-S7-09-00002")                    # "UE": revision empty
        self.assertEqual((props.revision, props.short_name), ("", "Faraday_Cup_CF100"))
        blend = self.root / "931_Faraday_Cups" / "931-S7-09-00009_B-01_FC_CF63_air" / "931-S7-09-00009_B-01.blend"
        blend.parent.mkdir(parents=True)
        blend.write_bytes(b"")
        self.ops.fill_from_product(props, "931-S7-09-00009")                    # existing project's name
        self.assertEqual((props.revision, props.short_name), ("C-01", "FC_CF63_air"))
        self.ops.fill_from_product(props, self.ops.NO_PRODUCT)                  # "von Hand": no change
        self.assertEqual(props.article, "931-S7-09-00009")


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
        self.assertEqual(project.read_info(bpy.context.scene),        # stored for the render job
                         {"article": "931-S7-09-00026", "revision": "B-01", "short_name": "FaradayCup_30mm"})

    def test_new_revision_takes_over_the_sidecar(self):
        """Nathan, 18.12.2026: turn, material by hand and format of B-01 go to C-01 by
        themselves (sidecar written on saving, DESIGN D13)."""
        from dis_render.core import materials, sidecar
        cfg = config.get()
        self.assertEqual(self.run_op(), {"FINISHED"})
        bpy.ops.dis_render.turn_product(axis="Z", degrees=90)
        root = pipeline.product_root(cfg)
        part = materials.part_name(sorted((o for o in root.children_recursive if o.type == "MESH"),
                                          key=lambda o: o.name)[0])
        bpy.ops.dis_render.set_material(part=part, slot=0, material="Copper Dark")
        bpy.context.scene.dis_render_format = "1:1"
        bpy.context.scene.dis_render_cut_shape = "quarter"
        bpy.ops.wm.save_mainfile()
        saved = sidecar.read(sidecar.path_for(cfg, self.blend.parent, "931-S7-09-00026", "B-01"))
        self.assertEqual(saved["resolution"], [4000, 4000])
        self.assertEqual(saved["materials"], {part: {"0": "Copper Dark"}})
        orientation = root.matrix_world.to_3x3().normalized().to_quaternion()

        self.assertEqual(self.run_op(revision="C-01"), {"FINISHED"})
        scene = bpy.context.scene
        self.assertEqual((scene.render.resolution_x, scene.render.resolution_y), (4000, 4000))
        root = pipeline.product_root(cfg)
        turned = root.matrix_world.to_3x3().normalized().to_quaternion()
        self.assertLess(turned.rotation_difference(orientation).angle, 1e-5)
        objs = materials.part_objects(root.children_recursive, part)
        self.assertEqual({o.material_slots[0].material.name for o in objs}, {"Copper Dark"})
        self.assertNotIn(part, materials.to_check(root.children_recursive))
        self.assertEqual(scene.dis_render_cut_shape, "quarter")
        c01 = sidecar.path_for(cfg, Path(bpy.data.filepath).parent, "931-S7-09-00026", "C-01")
        self.assertEqual(sidecar.read(c01)["materials"], {part: {"0": "Copper Dark"}})

    def test_taken_text(self):
        from dis_render.core import sidecar
        ops = dis_render.ui.operators
        self.assertEqual(ops._taken_text(sidecar.Taken()), "")
        bpy.context.scene.render.resolution_x, bpy.context.scene.render.resolution_y = 4000, 4000
        self.assertEqual(ops._taken_text(sidecar.Taken(format=True, orientation=True, materials=3)),
                         "Format 4000 × 4000, Drehung, 3 Materialien")
        self.assertEqual(ops._taken_text(sidecar.Taken(cut=True)), "Schnitt")

    def test_existing_project_needs_the_checkbox(self):
        self.run_op()
        self.assertRefused("gibt es schon")
        self.assertEqual(self.run_op(overwrite=True), {"FINISHED"})

    def test_every_failure_is_a_message(self):
        """Importer missing, import failed, anything unexpected: a message in the status
        bar, no Python error box."""
        from unittest import mock
        for error, text in ((RuntimeError("STEP-Import fehlgeschlagen ({'CANCELLED'}): x"),
                             "STEP-Import fehlgeschlagen"),
                            (KeyError("Target Cameras"), "KeyError: 'Target Cameras'")):
            with self.subTest(error=error):
                with mock.patch("dis_render.core.pipeline.prepare_product", side_effect=error):
                    with self.assertRaises(RuntimeError) as ctx:      # report({"ERROR"}) in a script
                        self.run_op(overwrite=True)
                self.assertIn(text, str(ctx.exception))
                self.assertNotIn("Traceback", str(ctx.exception))

    def test_blanks_around_input_are_ignored(self):
        self.assertEqual(self.run_op(article=" 931-S7-09-00026 ", revision="B-01\n"), {"FINISHED"})

    def test_invalid_input_refused_without_leaving_folders(self):
        self.assertRefused("931-S7-09-0026", article="931-S7-09-0026")
        self.assertRefused("Faraday Cup", short_name="Faraday Cup")
        self.assertRefused("999", article="999-S7-09-00001")
        self.assertRefused("STEP-Datei nicht gefunden", step_file=os.path.join(self.tmp.name, "missing.step"))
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


@unittest.skipUnless(TEMPLATE.is_file() and STEP_931.is_file(), "template or 931 STEP not found")
class TestRenderOperators(unittest.TestCase):
    """Timers do not run in background Blender: the timer function is called by hand every second."""

    def setUp(self):
        dis_render.register()
        self.tmp = tempfile.TemporaryDirectory()
        cfg = config.load_config()
        self.paths = project.project_paths(cfg, Path(self.tmp.name) / "931_Faraday_Cups",
                                           "931-S7-09-00026", "B-01", "FaradayCup_30mm")
        pipeline.prepare_product(cfg, project.create_project(cfg, self.paths, STEP_931))
        project.store_info(bpy.context.scene, "931-S7-09-00026", "B-01", "FaradayCup_30mm")
        scene = bpy.context.scene
        scene.render.resolution_percentage, scene.cycles.samples = 2, 4      # tiny renders
        bpy.ops.wm.save_mainfile()
        self.state = dis_render.ui.operators._job
        self.poll_job = dis_render.ui.operators._poll_job

    def tearDown(self):
        if self.state["process"] is not None:
            self.state["process"].kill()
            self.state["process"].wait()
            self.state["process"] = None
        if bpy.app.timers.is_registered(self.poll_job):
            bpy.app.timers.unregister(self.poll_job)
        dis_render.unregister()
        bpy.ops.wm.read_homefile(use_empty=True)
        self.tmp.cleanup()

    def watch(self, timeout=300):
        start = time.monotonic()
        while self.poll_job() is not None:
            self.assertLess(time.monotonic() - start, timeout)
            time.sleep(1.0)
        return self.state["progress"]

    def test_only_in_a_saved_project(self):
        bpy.ops.wm.read_homefile(use_empty=True)
        self.assertFalse(bpy.ops.dis_render.render.poll())
        self.assertFalse(bpy.ops.dis_render.cancel_render.poll())

    def test_render_all_images(self):
        n = len(project.views(config.get()))
        (self.paths.folder / config.get()["render"]["log_file"]).write_text("done: 99 images\n")  # old run
        self.assertEqual(bpy.ops.dis_render.render(), {"FINISHED"})
        self.assertFalse(bpy.ops.dis_render.render.poll())          # one job at a time
        self.assertTrue(bpy.ops.dis_render.cancel_render.poll())
        self.assertEqual(self.state["progress"].state, "starting")  # not "done" from the old log
        p = self.watch()
        self.assertEqual((p.state, p.done, p.total), ("done", n, n))
        self.assertEqual(len(list(self.paths.output.iterdir())), n)
        self.assertTrue(bpy.ops.dis_render.render.poll())           # can render again

    def test_cut_only(self):
        """Nathan, 21.12.2026: "Schnitt rendern" makes only the cut views."""
        bpy.context.scene.dis_render_cut_shape = "half"
        n = len(config.get()["backgrounds"])
        self.assertEqual(bpy.ops.dis_render.render(cut_only=True), {"FINISHED"})
        p = self.watch()
        self.assertEqual((p.state, p.done, p.total), ("done", n, n))
        self.assertEqual([f.name for f in self.paths.output.iterdir()], ["Cut"])
        self.assertEqual(len(list((self.paths.output / "Cut").iterdir())), n)

    def test_turntable(self):
        """The button starts the turntable job; the images go into Render/, the videos into
        Medien-Output/."""
        small = Path(self.tmp.name) / "small.toml"
        small.write_text("[turntable]\nframes = 3\nshort_edge = 32\n", encoding="utf-8")
        with mock.patch.dict(os.environ, {config.ENV_VAR: str(small)}):     # for the second Blender
            self.assertEqual(bpy.ops.dis_render.render(turntable=True), {"FINISHED"})
            self.assertTrue(dis_render.ui.operators.is_turntable_job())
            p = self.watch()
        self.assertEqual((p.state, p.done, p.total), ("done", 3, 3))
        self.assertEqual(sorted(f.name for f in self.paths.output.iterdir()),
                         ["931-S7-09-00026_B-01_Bright_Front_Top_Rotation.mp4",
                          "931-S7-09-00026_B-01_Bright_Front_Top_Rotation_compressed.mp4"])
        images = self.paths.folder / "Render" / "Bright_Front_Top"
        self.assertEqual(sorted(f.name for f in images.iterdir()), ["0001.png", "0002.png", "0003.png"])

    def test_turntable_preview(self):
        """A few angles as one image in the project folder, nothing delivered."""
        small = Path(self.tmp.name) / "small.toml"
        small.write_text("[turntable]\npreview_images = 3\npreview_short_edge = 32\n", encoding="utf-8")
        with mock.patch.dict(os.environ, {config.ENV_VAR: str(small)}):
            self.assertEqual(bpy.ops.dis_render.turntable_preview(), {"FINISHED"})
            p = self.watch()
        self.assertEqual((p.state, p.done, p.total), ("done", 3, 3))
        self.assertTrue((self.paths.folder / "931-S7-09-00026_B-01_Rotation_Preview.png").is_file())
        self.assertFalse(self.paths.output.exists() and any(self.paths.output.iterdir()))
        self.assertFalse((self.paths.folder / "Render" / "Bright_Front_Top").exists())

    def test_contact_sheet(self):
        """Nathan, 04.12.2026: Grey, all cameras, one PNG in the project folder."""
        ops = dis_render.ui.operators
        n = sum(c["enabled"] for c in config.get()["cameras"])
        sheet = self.paths.folder / "931-S7-09-00026_B-01_Contact_Sheet.png"
        self.assertEqual(ops.contact_sheet_file(bpy.context.scene), sheet)
        self.assertFalse(bpy.ops.dis_render.show_contact_sheet.poll())    # nothing to show yet
        self.assertEqual(bpy.ops.dis_render.contact_sheet(), {"FINISHED"})
        self.assertTrue(ops.is_contact_sheet_job())
        self.assertFalse(bpy.ops.dis_render.contact_sheet.poll())         # one job at a time
        self.assertFalse(bpy.ops.dis_render.render.poll())
        p = self.watch()
        self.assertEqual((p.state, p.done, p.total), ("done", n, n))
        self.assertTrue(sheet.is_file())
        self.assertFalse(self.paths.output.exists() and any(self.paths.output.iterdir()))   # nothing delivered
        self.assertTrue(bpy.ops.dis_render.show_contact_sheet.poll())
        with self.assertRaises(RuntimeError):                             # background Blender: no window
            bpy.ops.dis_render.show_contact_sheet()
        bpy.ops.dis_render.render()                                       # a normal job afterwards ...
        self.assertFalse(ops.is_contact_sheet_job())                      # ... is no contact sheet

    def test_contact_sheet_file_needs_a_project(self):
        bpy.ops.wm.read_homefile(use_empty=True)
        self.assertIsNone(dis_render.ui.operators.contact_sheet_file(bpy.context.scene))
        self.assertFalse(bpy.ops.dis_render.contact_sheet.poll())
        self.assertFalse(bpy.ops.dis_render.show_contact_sheet.poll())

    def test_cancel(self):
        bpy.ops.dis_render.render()
        time.sleep(4)
        self.assertEqual(bpy.ops.dis_render.cancel_render(), {"FINISHED"})
        p = self.watch()
        self.assertEqual((p.state, p.message), ("cancelled", "Abgebrochen"))



@unittest.skipUnless(TEMPLATE.is_file(), f"template not found: {TEMPLATE}")
class TestBatchOperators(unittest.TestCase):
    """Stapel rendern with the template saved as a project. Timers do not run in background
    Blender: the timer function is called by hand. The dialog's list is filled by invoke - here
    the rows are passed like the dialog would."""

    def setUp(self):
        from dis_render.ui import batch
        self.batch, self.saved = batch, dict(batch._batch)
        dis_render.register()
        self.tmp = tempfile.TemporaryDirectory()
        folder = Path(self.tmp.name) / "931_Faraday_Cups" / "931-S7-09-00026_B-01_Test"
        folder.mkdir(parents=True)
        self.blend = folder / "931-S7-09-00026_B-01.blend"
        self.output = folder / config.get()["folders"]["output"]
        bpy.ops.wm.open_mainfile(filepath=str(TEMPLATE), load_ui=False)
        scene = bpy.context.scene
        scene.render.resolution_percentage, scene.cycles.samples = 2, 4      # tiny renders
        project.store_info(scene, "931-S7-09-00026", "B-01", "Test")
        bpy.ops.wm.save_as_mainfile(filepath=str(self.blend))
        self.row = {"name": folder.name, "blend": str(self.blend), "article": "931-S7-09-00026",
                    "revision": "B-01", "images": "0/32", "selected": True}

    def tearDown(self):
        from dis_render.core import job
        pid = self.batch._batch["pid"]
        if pid:
            job.stop(pid)
            for _ in range(20):
                if not job.process_alive(pid):
                    break
                time.sleep(0.5)
        log = job.batch_folder() / config.get()["render"]["batch_log_file"]
        for _ in range(20):         # Windows: a stopped Blender may hold its log a moment, too
            try:
                log.unlink(missing_ok=True)
                break
            except PermissionError:
                time.sleep(0.5)
        ops = dis_render.ui.operators
        if ops._job["process"] is not None:
            ops._job["process"].kill()
            ops._job["process"].wait()
            ops._job["process"] = None
        dis_render.unregister()
        self.batch._batch.update(self.saved)
        bpy.ops.wm.read_homefile(use_empty=True)
        for _ in range(20):         # Windows: a stopped Blender may hold its last image a moment
            try:
                self.tmp.cleanup()
                break
            except PermissionError:
                time.sleep(0.5)

    def start(self, rows=None, **options):
        self.assertEqual(bpy.ops.dis_render.batch_render(projects=rows or [self.row], **options), {"FINISHED"})
        self.assertTrue(self.batch.running())

    def watch(self, timeout=300):
        start = time.monotonic()
        while self.batch._poll_batch() is not None:
            self.assertLess(time.monotonic() - start, timeout)
            time.sleep(1.0)
        self.assertFalse(self.batch.running())
        return self.batch._batch["progress"]

    def test_renders_the_ticked_projects(self):
        n = len(project.views(config.get()))
        self.assertTrue(bpy.ops.dis_render.batch_render.poll())
        bpy.context.scene.render.resolution_percentage = 3          # not saved yet ...
        self.start()
        self.assertFalse(bpy.ops.dis_render.render.poll())          # one big render at a time
        self.assertFalse(bpy.ops.dis_render.batch_render.poll())
        self.assertTrue(bpy.ops.dis_render.contact_sheet.poll())    # allowed during a batch (Nathan)
        self.assertTrue(bpy.ops.dis_render.cancel_batch.poll())
        p = self.watch()
        self.assertEqual((p.state, p.project, p.projects, p.failed, p.done, p.total),
                         ("done", 1, 1, 0, n, n))
        images = sorted(self.output.iterdir())
        self.assertEqual(len(images), n)
        img = bpy.data.images.load(str(images[0]), check_existing=False)
        self.assertEqual(tuple(img.size), (4000 * 3 // 100, 2250 * 3 // 100))   # ... saved before the batch
        bpy.data.images.remove(img)
        self.assertTrue(bpy.ops.dis_render.render.poll())
        self.assertTrue(bpy.ops.dis_render.batch_render.poll())

    def test_neither_images_nor_turntables(self):
        with self.assertRaisesRegex(RuntimeError, "Turntables rendern"):
            bpy.ops.dis_render.batch_render(projects=[self.row], images=False)
        self.assertFalse(self.batch.running())

    def test_ticks_reach_the_job(self):
        from dis_render.core import job
        with mock.patch.object(job, "start") as start, mock.patch.object(self.batch, "_watch"):
            bpy.ops.dis_render.batch_render(projects=[self.row], turntables=True)
        data = start.call_args.args[1]
        self.assertEqual((data["images"], data["turntables"], data["overwrite"]), (True, True, True))

    def test_nothing_ticked(self):
        with self.assertRaises(RuntimeError):                       # ERROR report
            bpy.ops.dis_render.batch_render(projects=[dict(self.row, selected=False)])
        self.assertFalse(self.batch.running())

    def test_no_batch_during_a_render(self):
        bpy.ops.dis_render.render()
        self.assertFalse(bpy.ops.dis_render.batch_render.poll())

    def test_cancel(self):
        self.start([self.row, self.row])
        time.sleep(4)
        self.assertEqual(bpy.ops.dis_render.cancel_batch(), {"FINISHED"})
        p = self.watch()
        self.assertEqual(p.state, "cancelled")
        self.assertLess(len(list(self.output.iterdir())) if self.output.exists() else 0, 64)

    def test_closing_blender_ends_the_batch(self):
        self.start()
        self.batch._stop_at_exit()                                  # what atexit calls
        self.assertEqual(self.watch(timeout=20).state, "cancelled")

    def test_keep_running_outlives_blender_and_is_found_again(self):
        from dis_render.core import job
        self.start(keep_running=True)
        pid = self.batch._batch["pid"]
        self.batch._stop_at_exit()
        time.sleep(2)
        self.assertTrue(job.process_alive(pid))                     # still rendering
        dis_render.unregister()                                     # "restart"
        self.batch._batch.update(pid=0, log=None, keep_running=False, progress=None)
        dis_render.register()
        self.assertTrue(self.batch.running())
        self.assertEqual((self.batch._batch["pid"], self.batch._batch["keep_running"]), (pid, True))
        self.assertEqual(self.watch().state, "done")

    def test_restart_shows_the_last_batch(self):
        import subprocess
        import sys
        from dis_render.core import job
        ended = subprocess.Popen([sys.executable, "-c", "pass"])
        ended.wait(timeout=30)
        log = job.batch_folder() / config.get()["render"]["batch_log_file"]
        head = f"pid: {ended.pid}\nproject [1/2] D:/x/931-S7-09-00026_B-01.blend\n[3/32] a.png\n"
        for text, state in ((head, "cancelled"), (head + "done: 2 projects, 64 images, 0 failed\n", "done")):
            log.write_text(text, encoding="utf-8")
            dis_render.unregister()
            self.batch._batch.update(pid=0, log=None, keep_running=False, progress=None)
            dis_render.register()
            self.assertFalse(self.batch.running())
            self.assertEqual(self.batch._batch["progress"].state, state)

