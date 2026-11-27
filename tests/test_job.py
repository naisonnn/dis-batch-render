import json
import os
import re
import tempfile
import unittest

import bpy

from dis_render.core import config, job
from fixtures import TEMPLATE

CFG = config.load_config()
N_IMAGES = sum(c["enabled"] for c in CFG["cameras"]) * len(CFG["backgrounds"])   # 8 × 4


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

    def test_failure_gives_exit_code_1(self):
        process, data = self.start(article=None, revision=None, out_dir=None)
        self.assertEqual(process.returncode, 1)
        self.assertTrue(any(l.startswith("error: ") for l in read_log(data)))
