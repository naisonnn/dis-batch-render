import json
import os
import re
import tempfile
import unittest

import bpy

from dis_render.core import config, job
from fixtures import TEMPLATE

CFG = config.load_config()
N_CAMERAS = sum(c["enabled"] for c in CFG["cameras"])                            # 8
N_IMAGES = N_CAMERAS * len(CFG["backgrounds"])                                    # 8 × 4
SHEET_SIZE = (4 * (80 + 4) + 4, 2 * (16 + 45 + 4) + 4)   # 2 % of 4000 × 2250: 80 × 45 tiles, gap 4, band 16


def write_job(folder, **fields):
    data = {"article": "931-S7-09-00026", "revision": "B-01",
            "out_dir": os.path.join(folder, "Medien-Output"), "log": os.path.join(folder, "render.log"),
            "resolution_percent": 2, "samples": 4}
    data.update(fields)
    path = os.path.join(folder, "job.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f)
    return path, data


def read_log(data):
    with open(data["log"], encoding="utf-8") as f:
        return f.read().splitlines()


def image_size(path):
    img = bpy.data.images.load(path, check_existing=False)
    size = tuple(img.size)
    bpy.data.images.remove(img)
    return size


def contact_sheet_fields(folder, **fields):
    return {"contact_sheet": os.path.join(folder, "931-S7-09-00026_B-01_Contact_Sheet.png"),
            "background": "Grey", "persistent_data": True, **fields}


@unittest.skipUnless(TEMPLATE.is_file(), f"template not found: {TEMPLATE}")
class TestJobMainInProcess(unittest.TestCase):
    """main() on the open file – the Test Monkey of the template is the product."""

    def setUp(self):
        bpy.ops.wm.open_mainfile(filepath=str(TEMPLATE), load_ui=False)
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.tmp.cleanup()

    def test_renders_all_and_logs_progress(self):
        path, data = write_job(self.tmp.name)
        job.main([path])
        self.assertEqual(len(os.listdir(data["out_dir"])), N_IMAGES)
        lines = read_log(data)
        self.assertTrue(lines[0].startswith("file: "))
        self.assertTrue(lines[1].startswith("device: "))
        progress = [l for l in lines if re.match(r"\[\d+/\d+\] ", l)]
        self.assertEqual(len(progress), N_IMAGES)
        self.assertEqual(progress[-1].split()[0], f"[{N_IMAGES}/{N_IMAGES}]")
        self.assertEqual(lines[-1], f"done: {N_IMAGES} images")

    def test_overrides_and_overwrite_flag(self):
        path, data = write_job(self.tmp.name, overwrite=False)
        os.makedirs(data["out_dir"])
        keep = os.path.join(data["out_dir"], "931-S7-09-00026_B-01_Grey_Front.png")
        with open(keep, "wb") as f:
            f.write(b"old")
        job.main([path])
        self.assertEqual(bpy.context.scene.render.resolution_percentage, 2)
        self.assertEqual(bpy.context.scene.cycles.samples, 4)
        with open(keep, "rb") as f:
            self.assertEqual(f.read(), b"old")                       # overwrite=False from the job
        self.assertEqual(read_log(data)[-1], f"done: {N_IMAGES - 1} images")

    def test_error_is_logged_and_raised(self):
        path, data = write_job(self.tmp.name)
        with open(path, "w", encoding="utf-8") as f:
            json.dump({k: v for k, v in data.items() if k != "revision"}, f)
        with self.assertRaises(KeyError):
            job.main([path])
        lines = [l for l in read_log(data) if l.strip()]          # the traceback ends with "\n"
        self.assertTrue(any(l.startswith("error: Traceback") for l in lines))
        self.assertIn("KeyError: 'revision'", lines[-1])

    def test_contact_sheet(self):
        path, data = write_job(self.tmp.name, **contact_sheet_fields(self.tmp.name))
        job.main([path])
        self.assertEqual(image_size(data["contact_sheet"]), SHEET_SIZE)
        self.assertFalse(os.path.exists(data["out_dir"]))          # single images only in a temporary folder
        lines = read_log(data)
        progress = [l for l in lines if re.match(r"\[\d+/\d+\] ", l)]
        self.assertEqual(len(progress), N_CAMERAS)
        self.assertTrue(all("_Grey_" in l for l in progress))
        self.assertEqual(lines[-2:], [f"sheet: {data['contact_sheet']}", f"done: {N_CAMERAS} images"])
        self.assertTrue(bpy.context.scene.render.use_persistent_data)

    def test_background_filter_without_contact_sheet(self):
        path, data = write_job(self.tmp.name, background="Bright")
        job.main([path])
        names = os.listdir(data["out_dir"])
        self.assertEqual(len(names), N_CAMERAS)
        self.assertTrue(all("_Bright_" in n for n in names))
        self.assertFalse(bpy.context.scene.render.use_persistent_data)   # off unless the job asks

    def test_unknown_background_is_an_error(self):
        path, data = write_job(self.tmp.name, **contact_sheet_fields(self.tmp.name, background="Pink"))
        with self.assertRaises(ValueError):
            job.main([path])
        self.assertIn("Unknown background 'Pink'", [l for l in read_log(data) if l.strip()][-1])
        self.assertFalse(os.path.exists(data["contact_sheet"]))


@unittest.skipUnless(TEMPLATE.is_file(), f"template not found: {TEMPLATE}")
class TestJobStart(unittest.TestCase):
    """A real second Blender process, as the add-on will start it."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        bpy.ops.wm.open_mainfile(filepath=str(TEMPLATE), load_ui=False)
        self.blend = os.path.join(self.tmp.name, "931-S7-09-00026_B-01.blend")
        bpy.ops.wm.save_as_mainfile(filepath=self.blend)          # a project file to render

    def tearDown(self):
        bpy.ops.wm.read_homefile(use_empty=True)                  # release the saved file
        self.tmp.cleanup()

    def start(self, **fields):
        _, data = write_job(self.tmp.name, **fields)
        job_path = os.path.join(self.tmp.name, "start.json")
        process = job.start(self.blend, data, job_path)
        self.assertIsNone(process.poll())                         # returns while it renders
        process.wait(timeout=600)
        with open(job_path, encoding="utf-8") as f:
            self.assertEqual(json.load(f), data)                  # job file written as given
        return process, data

    def test_renders_in_a_second_process(self):
        process, data = self.start()
        self.assertEqual(process.returncode, 0)
        self.assertEqual(len(os.listdir(data["out_dir"])), N_IMAGES)
        self.assertEqual(read_log(data)[-1], f"done: {N_IMAGES} images")
        p = job.read_progress(data["log"])
        self.assertEqual((p.state, p.done, p.total), ("done", N_IMAGES, N_IMAGES))

    def test_contact_sheet_in_a_second_process(self):
        process, data = self.start(**contact_sheet_fields(self.tmp.name))
        self.assertEqual(process.returncode, 0)
        self.assertEqual(image_size(data["contact_sheet"]), SHEET_SIZE)
        self.assertFalse(os.path.exists(data["out_dir"]))
        p = job.read_progress(data["log"])
        self.assertEqual((p.state, p.done, p.total), ("done", N_CAMERAS, N_CAMERAS))

    def test_failure_gives_exit_code_1(self):
        process, data = self.start(article=None, revision=None, out_dir=None)
        self.assertEqual(process.returncode, 1)
        self.assertTrue(any(l.startswith("error: ") for l in read_log(data)))


class TestReadProgress(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.log = os.path.join(self.tmp.name, "render.log")

    def tearDown(self):
        self.tmp.cleanup()

    def progress(self, text):
        with open(self.log, "w", encoding="utf-8") as f:
            f.write(text)
        p = job.read_progress(self.log)
        return p.state, p.done, p.total, p.message

    def test_no_log_yet(self):
        p = job.read_progress(self.log)
        self.assertEqual((p.state, p.done, p.total), ("starting", 0, 0))

    def test_phases(self):
        self.assertEqual(self.progress("file: x\ndevice: OPTIX\nTransparent: exposure +3.17 EV\n"),
                         ("running", 0, 0, "Transparent: exposure +3.17 EV"))
        self.assertEqual(self.progress("file: x\n[1/32] a.png\n[2/32] exists, skipped: b.png\n")[:3],
                         ("running", 2, 32))
        self.assertEqual(self.progress("[31/32] y.png\n[32/32] z.png\ndone: 32 images\n"),
                         ("done", 32, 32, "done: 32 images"))

    def test_error_message_is_the_exception(self):
        state, done, total, message = self.progress(
            "[3/32] c.png\nerror: Traceback (most recent call last):\n  File \"x\", line 1\nKeyError: 'revision'\n\n")
        self.assertEqual((state, done, total, message), ("error", 3, 32, "KeyError: 'revision'"))
