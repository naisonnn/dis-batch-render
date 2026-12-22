import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import bpy

from dis_render.core import config, job
from fixtures import TEMPLATE

CFG = config.load_config()
N_CAMERAS = sum(c["enabled"] for c in CFG["cameras"])                            # 8
N_IMAGES = N_CAMERAS * len(CFG["backgrounds"]) - 1                                # 8 × 5, no shadow from above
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


def make_projects(folder, ids):
    """Save the template as project files <folder>/<article>_<revision>_Test/<article>_<revision>.blend;
    returns their entries for a batch job."""
    bpy.ops.wm.open_mainfile(filepath=str(TEMPLATE), load_ui=False)
    projects = []
    for article, revision in ids:
        project_dir = os.path.join(folder, f"{article}_{revision}_Test")
        os.makedirs(project_dir)
        blend = os.path.join(project_dir, f"{article}_{revision}.blend")
        bpy.ops.wm.save_as_mainfile(filepath=blend, copy=True)
        projects.append({"blend": blend, "article": article, "revision": revision,
                         "out_dir": os.path.join(project_dir, "Medien-Output")})
    return projects


def write_batch(folder, projects, **fields):
    """Batch job, tiny and only Grey: N_CAMERAS images per project."""
    data = {"projects": projects, "log": os.path.join(folder, "batch.log"), "background": "Grey",
            "resolution_percent": 2, "samples": 4, **fields}
    path = os.path.join(folder, "batch_job.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f)
    return path, data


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
        self.assertEqual(lines[0], f"pid: {os.getpid()}")                # this process renders
        self.assertTrue(lines[1].startswith("file: "))
        self.assertTrue(lines[2].startswith("device: "))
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
        lines = [l for l in read_log(data) if l.strip()]
        self.assertIn("Traceback (most recent call last):", lines)     # details for the log
        self.assertEqual(lines[-1], "error: KeyError: 'revision'")     # one readable last line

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

    def test_contact_sheet_with_a_cut_tile(self):
        """Nathan, 21.12.2026: a project with a cut gets a tile "<camera> Cut" at the end."""
        from dis_render.core import cut
        cut.store(bpy.context.scene, cut.settings_for(CFG["cut"], "half", "left"))
        path, data = write_job(self.tmp.name, **contact_sheet_fields(self.tmp.name))
        job.main([path])
        progress = [l for l in read_log(data) if re.match(r"\[\d+/\d+\] ", l)]
        self.assertEqual(len(progress), N_CAMERAS + 1)
        self.assertTrue(progress[-1].endswith("_Grey_ISO_Left_Cut.png"))
        width, height = image_size(data["contact_sheet"])
        self.assertEqual(width, SHEET_SIZE[0])
        self.assertGreater(height, SHEET_SIZE[1])                  # a third row for the ninth tile

    def test_cut_only(self):
        from dis_render.core import cut
        cut.store(bpy.context.scene, cut.settings_for(CFG["cut"], "half", "front"))
        path, data = write_job(self.tmp.name, cut_only=True, background="Grey")
        job.main([path])
        self.assertEqual(os.listdir(data["out_dir"]), ["Cut"])
        self.assertEqual(os.listdir(os.path.join(data["out_dir"], "Cut")),
                         ["931-S7-09-00026_B-01_Grey_ISO_Left_Cut.png"])
        self.assertEqual(read_log(data)[-1], "done: 1 images")

    def test_background_filter_without_contact_sheet(self):
        path, data = write_job(self.tmp.name, background="Bright")
        job.main([path])
        names = os.listdir(data["out_dir"])
        self.assertEqual(len(names), N_CAMERAS)
        self.assertTrue(all("_Bright_" in n for n in names))
        self.assertTrue(bpy.context.scene.render.use_persistent_data)    # default from the config

    def test_persistent_data_off_when_the_job_says_so(self):
        path, data = write_job(self.tmp.name, background="Bright", persistent_data=False)
        job.main([path])
        self.assertEqual(len(os.listdir(data["out_dir"])), N_CAMERAS)
        self.assertFalse(bpy.context.scene.render.use_persistent_data)

    def test_unknown_background_is_an_error(self):
        path, data = write_job(self.tmp.name, **contact_sheet_fields(self.tmp.name, background="Pink"))
        with self.assertRaises(ValueError):
            job.main([path])
        self.assertEqual(read_log(data)[-1], "error: Unbekannter Hintergrund „Pink“")
        self.assertFalse(os.path.exists(data["contact_sheet"]))


@unittest.skipUnless(TEMPLATE.is_file(), f"template not found: {TEMPLATE}")
class TestBatchInProcess(unittest.TestCase):
    """main() with a project list: opens each file in turn (Nathan, 11.12.2026)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.projects = make_projects(self.tmp.name, [("931-S7-09-00026", "B-01"), ("922-S7-09-00003", "B-01")])

    def tearDown(self):
        bpy.ops.wm.read_homefile(use_empty=True)                  # release the project files
        self.tmp.cleanup()

    def test_every_project_and_on_after_a_failure(self):
        missing = dict(self.projects[0], blend=os.path.join(self.tmp.name, "gone", "931-S7-09-00001_A-01.blend"))
        path, data = write_batch(self.tmp.name, [self.projects[0], missing, self.projects[1]])
        job.main([path])                                          # a failing project is no failure of the batch
        for p in self.projects:
            names = sorted(os.listdir(p["out_dir"]))
            self.assertEqual(len(names), N_CAMERAS)
            self.assertTrue(all(n.startswith(f"{p['article']}_{p['revision']}_Grey_") for n in names))
        lines = read_log(data)
        self.assertEqual(lines[0], f"pid: {os.getpid()}")
        self.assertEqual([l for l in lines if l.startswith("project [")],
                         [f"project [1/3] {self.projects[0]['blend']}", f"project [2/3] {missing['blend']}",
                          f"project [3/3] {self.projects[1]['blend']}"])
        errors = [l for l in lines if l.startswith("project error:")]
        self.assertEqual(len(errors), 1)
        self.assertIn("gone", errors[0])                          # says which file
        self.assertFalse(errors[0].startswith("project error: RuntimeError"))   # no Python type
        self.assertEqual(lines[-1], f"done: 3 projects, {2 * N_CAMERAS} images, 1 failed")
        p = job.read_progress(data["log"])
        self.assertEqual((p.state, p.project, p.projects, p.name, p.failed, p.done, p.total),
                         ("done", 3, 3, "922-S7-09-00003_B-01", 1, N_CAMERAS, N_CAMERAS))
        self.assertEqual(bpy.data.filepath, self.projects[1]["blend"])           # last file is open
        self.assertEqual(bpy.context.scene.render.resolution_percentage, 2)      # overrides in every file

    def test_skip_existing(self):
        path, data = write_batch(self.tmp.name, self.projects[:1], overwrite=False)
        os.makedirs(self.projects[0]["out_dir"])
        keep = os.path.join(self.projects[0]["out_dir"], "931-S7-09-00026_B-01_Grey_Front.png")
        with open(keep, "wb") as f:
            f.write(b"old")
        job.main([path])
        with open(keep, "rb") as f:
            self.assertEqual(f.read(), b"old")
        self.assertEqual(read_log(data)[-1], f"done: 1 projects, {N_CAMERAS - 1} images, 0 failed")

    def test_turntables_only(self):
        """Nathan, 22.12.2026: turntables of several projects one after another; the ones that
        are there already can be skipped."""
        small = os.path.join(self.tmp.name, "small.toml")
        with open(small, "w", encoding="utf-8") as f:
            f.write("[turntable]\nframes = 2\nshort_edge = 32\n")
        projects = self.projects
        fields = {"images": False, "turntables": True, "background": "Bright"}
        with mock.patch.dict(os.environ, {config.ENV_VAR: small}):
            path, data = write_batch(self.tmp.name, projects, **fields)
            job.main([path])
            self.assertEqual(read_log(data)[-1], "done: 2 projects, 0 images, 0 failed")
            for p in projects:
                self.assertEqual(sorted(os.listdir(p["out_dir"])),
                                 [f"{p['article']}_{p['revision']}_Bright_Front_Top_Rotation{s}.mp4"
                                  for s in ("", "_compressed")])
            progress = job.read_progress(data["log"])
            self.assertEqual((progress.turntable, progress.done, progress.total), (True, 2, 2))
            path, data = write_batch(self.tmp.name, projects, overwrite=False, **fields)
            job.main([path])
        self.assertEqual(read_log(data).count("turntable: exists, skipped"), 2)

    def test_project_files_stay_unchanged(self):
        before = [os.path.getmtime(p["blend"]) for p in self.projects]
        path, _ = write_batch(self.tmp.name, self.projects)
        job.main([path])
        self.assertEqual([os.path.getmtime(p["blend"]) for p in self.projects], before)   # never saved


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

    def test_batch_in_a_second_process_without_a_file(self):
        projects = make_projects(self.tmp.name, [("931-S7-09-00026", "B-01")])
        path, data = write_batch(self.tmp.name, projects)
        process = job.start(None, data, os.path.join(self.tmp.name, "start_batch.json"))
        self.assertIsNone(process.poll())
        process.wait(timeout=600)
        self.assertEqual(process.returncode, 0)
        self.assertEqual(len(os.listdir(projects[0]["out_dir"])), N_CAMERAS)
        p = job.read_progress(data["log"])
        self.assertEqual((p.state, p.pid, p.projects, p.failed), ("done", process.pid, 1, 0))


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

    def test_batch(self):
        head = ("pid: 4242\nproject [1/3] D:/M/931/P/931-S7-09-00026_B-01.blend\ndevice: OPTIX\n[1/8] a.png\n"
                "[8/8] h.png\nproject [2/3] D:/M/922/P/922-S7-09-00003_B-01.blend\n"
                "project error: KeyError: 'Target Cameras'\nproject [3/3] D:/M/933/P/933-S7-09-00016_B-01.blend\n"
                "device: OPTIX\n")
        self.progress(head)
        p = job.read_progress(self.log)
        self.assertEqual((p.state, p.pid, p.project, p.projects, p.name, p.failed, p.done, p.total),
                         ("running", 4242, 3, 3, "933-S7-09-00016_B-01", 1, 0, 0))   # images from 0 again
        self.progress(head + "[2/8] b.png\ndone: 3 projects, 10 images, 1 failed\n")
        p = job.read_progress(self.log)
        self.assertEqual((p.state, p.project, p.failed, p.done, p.total), ("done", 3, 1, 2, 8))

    def test_single_job_is_no_batch(self):
        self.progress("pid: 7\nfile: x\n[1/32] a.png\n")
        p = job.read_progress(self.log)
        self.assertEqual((p.pid, p.project, p.projects, p.name, p.failed), (7, 0, 0, "", 0))

    def test_error_message_without_the_traceback(self):
        state, done, total, message = self.progress(
            "[3/32] c.png\nTraceback (most recent call last):\n  File \"x\", line 1\n"
            "ValueError: Unbekannter Hintergrund „Pink“\nerror: Unbekannter Hintergrund „Pink“\n")
        self.assertEqual((state, done, total, message), ("error", 3, 32, "Unbekannter Hintergrund „Pink“"))


class TestErrorText(unittest.TestCase):
    """Our messages as they are, unexpected errors with their type."""

    def test_own_messages(self):
        for error in (ValueError("Revision „B1“ ist ungültig"), FileNotFoundError("STEP-Datei nicht gefunden: x"),
                      RuntimeError("STEP-Import fehlgeschlagen")):
            with self.subTest(error=error):
                self.assertEqual(job.error_text(error), str(error))

    def test_unexpected_errors_keep_their_type(self):
        self.assertEqual(job.error_text(KeyError("revision")), "KeyError: 'revision'")
        self.assertEqual(job.error_text(AttributeError("x")), "AttributeError: x")
        self.assertEqual(job.error_text(ValueError()), "ValueError: ")


class TestProcess(unittest.TestCase):
    def test_alive_and_stop(self):
        self.assertTrue(job.process_alive(os.getpid()))
        process = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        try:
            self.assertTrue(job.process_alive(process.pid))
            job.stop(process.pid)
            process.wait(timeout=10)
            self.assertFalse(job.process_alive(process.pid))
        finally:
            if process.poll() is None:
                process.kill()

    def test_stop_an_ended_process(self):
        process = subprocess.Popen([sys.executable, "-c", "pass"])
        process.wait(timeout=30)
        self.assertFalse(job.process_alive(process.pid))
        job.stop(process.pid)                                     # nothing to do, no error

    def test_batch_folder_outside_an_extension(self):
        folder = job.batch_folder()                               # tests do not run as installed extension
        self.assertEqual(folder, Path(tempfile.gettempdir()) / "dis_render")
        self.assertTrue(folder.is_dir())
