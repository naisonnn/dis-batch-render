"""Setup of a PC: per-machine config file, the checks and the box in the panel (v1.0, 22.12.2026)."""
import os
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest import mock

import bpy

import dis_render
import dis_render.ui.setup_box
from dis_render.core import config, importer, setup


class TempFolder(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name)
        self.file = self.folder / "config.toml"
        patcher = mock.patch.object(config, "user_config_file", return_value=self.file)
        patcher.start()
        self.addCleanup(config.get.cache_clear)
        self.addCleanup(patcher.stop)
        config.get.cache_clear()


class TestSaveUserConfig(TempFolder):
    def read(self):
        return tomllib.loads(self.file.read_text(encoding="utf-8"))

    def test_new_file(self):
        self.assertEqual(config.get()["paths"]["rendering_root"], "")
        self.assertEqual(config.save_user_config({"paths": {"rendering_root": "E:/Bilder & Töne"}}), self.file)
        self.assertEqual(config.get()["paths"]["rendering_root"], "E:/Bilder & Töne")       # at once
        self.assertEqual(config.get()["paths"]["template"], "assets/STUDIO_DIS.blend")
        self.assertEqual([p.name for p in self.folder.iterdir()], ["config.toml"])

    def test_keeps_the_rest(self):
        self.file.write_text('top = 1\n[paths]\ncatalog = ["Y:/a.xlsx"]\nrendering_root = "D:/x"\n'
                             '[render]\npersistent_data = false\n[cut.names]\n"a b" = 0.5\n'
                             '[[backgrounds]]\nname = "Grey"\nindex = 0\n', encoding="utf-8")
        before = self.read()
        config.save_user_config({"paths": {"rendering_root": 'E:\\Neu "1"'}})
        before["paths"]["rendering_root"] = 'E:\\Neu "1"'
        self.assertEqual(self.read(), before)

    def test_every_value_of_the_defaults_survives(self):
        with config.DEFAULTS_FILE.open("rb") as f:
            defaults = tomllib.load(f)
        config.save_user_config(defaults)
        self.assertEqual(self.read(), defaults)

    def test_not_installed(self):
        with mock.patch.object(config, "user_config_file", return_value=None):
            with self.assertRaisesRegex(RuntimeError, "installierten Add-on"):
                config.save_user_config({})


class TestChecks(TempFolder):
    def setUp(self):
        super().setUp()
        self.cfg = config.load_config()
        self.cfg["paths"]["rendering_root"] = str(self.folder)

    def test_importer(self):
        for available, installed, key, level in ((True, True, "importer", "ok"), (False, True, "importer_off", "error"),
                                                 (False, False, "importer", "error")):
            with mock.patch.object(importer, "is_available", return_value=available), \
                    mock.patch.object(importer, "is_installed", return_value=installed):
                check = setup.check_importer(self.cfg)
            self.assertEqual((check.key, check.level), (key, level))

    def test_is_installed(self):
        self.assertTrue(importer.is_installed("cycles"))
        self.assertFalse(importer.is_installed("bl_ext.nowhere.step_importer"))

    def test_folder(self):
        self.assertEqual(setup.check_folder(self.cfg).level, "ok")
        self.assertEqual(list(self.folder.iterdir()), [])                   # nothing left behind
        with mock.patch.object(setup.tempfile, "TemporaryFile", side_effect=PermissionError):
            self.assertIn("Schreibrecht", setup.check_folder(self.cfg).text)
        self.cfg["paths"]["rendering_root"] = ""                            # new PC
        self.assertEqual(setup.check_folder(self.cfg).text, "Rendering-Ordner fehlt noch")
        self.cfg["paths"]["rendering_root"] = str(self.folder / "gone")
        self.assertEqual(setup.check_folder(self.cfg).level, "error")

    def test_require_folder(self):
        self.assertEqual(setup.require_folder(self.cfg), str(self.folder))
        self.cfg["paths"]["rendering_root"] = ""
        with self.assertRaisesRegex(ValueError, "fehlt noch .* „Einrichtung …“"):
            setup.require_folder(self.cfg)

    def test_gpu(self):
        self.assertEqual(setup.check_gpu(self.cfg).key, "gpu")              # the real one, whatever it is
        self.cfg["render"]["device_order"] = ["CPU"]
        self.assertEqual(setup.check_gpu(self.cfg).level, "warning")

    def test_catalog(self):
        self.cfg["paths"]["catalog"] = []
        self.assertEqual(setup.check_catalog(self.cfg).level, "ok")
        copy = self.folder / "copy.xlsx"
        self.cfg["paths"]["catalog"] = [str(self.folder / "gone.xlsx"), str(copy)]
        self.assertEqual(setup.check_catalog(self.cfg).level, "warning")
        copy.write_bytes(b"")
        self.assertEqual(setup.check_catalog(self.cfg).text, "Produktkatalog: copy.xlsx")


class TestBox(TempFolder):
    def setUp(self):
        super().setUp()
        dis_render.register()
        self.addCleanup(dis_render.unregister)
        self.box = dis_render.ui.setup_box

    def draw(self, *checks):
        self.box._state["checks"] = [setup.Check(*c) for c in checks] or None
        layout = mock.MagicMock()
        self.box.draw(layout)
        labels = [c.kwargs["text"] for c in layout.mock_calls if c[0].endswith(".label") or c[0] == "label"]
        return labels, [c.args[0] for c in layout.mock_calls if c.args and c[0].endswith("operator")]

    def test_first_draw_only_asks_for_the_check(self):
        with mock.patch.object(setup, "check_all") as check:
            labels, buttons = self.draw()
        check.assert_not_called()
        self.assertEqual((labels, buttons), (["Einrichtung wird geprüft …"], []))
        self.assertTrue(bpy.app.timers.is_registered(self.box.refresh))

    def test_all_ready_is_one_line(self):
        self.assertEqual(self.draw(("folder", "ok", "x"), ("gpu", "ok", "y")),
                         (["Einrichtung: bereit"], ["dis_render.setup"]))

    def test_problems_with_the_right_button(self):
        labels, buttons = self.draw(("importer", "error", "fehlt"), ("folder", "ok", "x"))
        self.assertEqual((labels, buttons), (["fehlt"], ["wm.url_open", "dis_render.setup", "dis_render.check_setup"]))
        self.assertEqual(self.draw(("importer_off", "error", "aus"))[1][0], "dis_render.enable_importer")
        self.assertEqual(self.draw(("gpu", "warning", "langsam"))[1], ["dis_render.setup", "dis_render.check_setup"])

    def test_dialog_saves(self):
        copy = self.folder / "Katalog Kopie.xlsx"
        self.assertEqual(bpy.ops.dis_render.setup(rendering_root=str(self.folder), catalog="", catalog_copy=str(copy)),
                         {"FINISHED"})
        paths = config.get()["paths"]
        self.assertEqual((paths["rendering_root"], paths["catalog"]), (self.folder.as_posix(), [copy.as_posix()]))
        self.assertEqual({c.key: c.level for c in self.box._state["checks"]}["catalog"], "warning")   # checked again

    def test_dialog_refuses_a_missing_folder(self):
        for root in ("", str(self.folder / "gone")):
            with self.assertRaisesRegex(RuntimeError, "Diesen Ordner gibt es nicht"):
                bpy.ops.dis_render.setup(rendering_root=root)
        self.assertFalse(self.file.exists())

    def test_without_a_folder_the_buttons_lead_to_the_setup(self):        # new PC
        with self.assertRaisesRegex(RuntimeError, "„Einrichtung …“"):
            bpy.ops.dis_render.new_project(article="931-S7-09-00026", revision="B-01", short_name="X")
        operator = mock.MagicMock()
        self.assertEqual(dis_render.ui.batch.DISRENDER_OT_batch_render.invoke(operator, bpy.context, None),
                         {"CANCELLED"})
        self.assertIn("„Einrichtung …“", operator.report.call_args.args[1])

    def test_enable_importer_missing(self):
        with mock.patch.object(importer, "ensure_enabled", side_effect=importer.ImporterUnavailable("nicht gefunden")):
            with self.assertRaisesRegex(RuntimeError, "nicht gefunden"):
                bpy.ops.dis_render.enable_importer()


if __name__ == "__main__":
    unittest.main()
