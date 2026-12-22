"""Turntables (DESIGN §17; Nathan, 22.12.2026: softly forwards and backwards as in his videos,
one background and one camera per project, a full and a small MP4)."""
import copy
import math
import os
import tempfile
import unittest

import bpy
import numpy as np
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Matrix, Vector

from dis_render.core import config, cut, job, pipeline, placement, render, turntable
from fixtures import TEMPLATE

CFG = config.load_config()


def pixels(path):
    img = bpy.data.images.load(path, check_existing=False)
    img.colorspace_settings.name = "Non-Color"
    w, h = img.size
    px = np.array(img.pixels[:], dtype=np.float32).reshape(h, w, 4)
    bpy.data.images.remove(img)
    return px


def write_png(path, rgba, size=16):
    img = bpy.data.images.new("plain", size, size, alpha=True)
    img.pixels = list(rgba) * (size * size)
    img.filepath_raw, img.file_format = path, "PNG"
    img.save()
    bpy.data.images.remove(img)


class TestAngle(unittest.TestCase):
    def test_one_soft_turn(self):
        angles = [math.degrees(turntable.angle(i, 300)) for i in range(1, 301)]
        self.assertEqual(angles[0], 0)
        self.assertAlmostEqual(angles[-1], 360)
        steps = np.diff(angles)
        self.assertTrue((steps > 0).all())                      # never backwards
        self.assertLess(steps[0], 0.05)                         # starts and stops softly
        self.assertLess(steps[-1], 0.05)
        self.assertAlmostEqual(max(steps), 1.8, places=1)       # Nathan's files: 1.8° in the middle

    def test_same_curve_as_nathans_keyframes(self):
        """His turntables: rotation keyframes 0° and 360° with Blender's default handles."""
        bpy.ops.wm.read_homefile(use_empty=True)
        obj = bpy.data.objects.new("turning", None)
        bpy.context.scene.collection.objects.link(obj)
        for image, value in ((1, 0.0), (300, 2 * math.pi)):
            obj.rotation_euler.z = value
            obj.keyframe_insert("rotation_euler", index=2, frame=image)
        for image in (1, 30, 75, 150, 226, 299, 300):
            bpy.context.scene.frame_set(image)
            self.assertAlmostEqual(obj.rotation_euler.z, turntable.angle(image, 300), places=3)


class TestSweptPoints(unittest.TestCase):
    def test_holds_every_angle(self):
        rng = np.random.default_rng(1)
        points = rng.uniform((-0.2, -0.05, 0.0), (0.1, 0.1, 0.4), (5000, 3))
        swept = turntable.swept_points(points)
        r = np.hypot(points[:, 0], points[:, 1]).max()
        self.assertAlmostEqual(np.hypot(swept[:, 0], swept[:, 1]).max(), r)
        self.assertAlmostEqual(swept[:, 0].max(), r, places=3)
        self.assertAlmostEqual(swept[:, 1].min(), -r, places=3)
        self.assertEqual((swept[:, 2].min(), swept[:, 2].max()), (points[:, 2].min(), points[:, 2].max()))

    def test_radius_belongs_to_its_height(self):
        """A plate on a thin rod: the rod must not count as wide as the plate."""
        points = np.array([(0.2, 0, 0.0), (-0.2, 0, 0.0), (0.01, 0, 0.0), (0.01, 0, 0.4)])
        swept = turntable.swept_points(points)
        top = swept[swept[:, 2] > 0.39]
        self.assertAlmostEqual(np.hypot(top[:, 0], top[:, 1]).max(), 0.01)

    def test_flat_product(self):
        swept = turntable.swept_points(np.array([(0.1, 0, 0.0), (0, 0.2, 0.0)]))
        self.assertTrue(np.isfinite(swept).all())


class TestSettings(unittest.TestCase):
    def setUp(self):
        bpy.ops.wm.read_homefile(use_empty=True)
        self.scene = bpy.context.scene

    def test_defaults_until_stored(self):
        defaults = {"camera": "Front_Top", "background": "Bright", "format": "16:9"}
        self.assertEqual(turntable.read(self.scene, CFG["turntable"]), defaults)
        turntable.store(self.scene, {**defaults, "background": "Blue"})
        self.assertEqual(turntable.read(self.scene, CFG["turntable"])["background"], "Blue")

    def test_cameras(self):
        suffixes = [c["suffix"] for c in turntable.cameras(CFG)]
        self.assertIn("Front_Top", suffixes)
        self.assertNotIn("Top", suffixes)                       # turning seen from above
        self.assertNotIn("Back", suffixes)                      # off

    def test_image_size_is_even(self):
        formats = {f["name"]: f for f in CFG["output"]["formats"]}
        self.assertEqual(turntable.image_size(formats["1:1"], 1080), (1080, 1080))
        self.assertEqual(turntable.image_size(formats["16:9"], 1080), (1920, 1080))
        self.assertEqual(turntable.image_size({"ratio": [5, 4]}, 1078)[0] % 2, 0)


class TestEncode(unittest.TestCase):
    """Eight plain images of growing brightness: which one a video frame shows is its grey."""

    def setUp(self):
        bpy.ops.wm.read_homefile(use_empty=True)
        self.tmp = tempfile.TemporaryDirectory()
        self.greys = [0.1 + 0.1 * i for i in range(8)]
        self.files = [os.path.join(self.tmp.name, f"{i + 1:04d}.png") for i in range(8)]
        for path, grey in zip(self.files, self.greys):
            write_png(path, (grey, grey, grey, 0.9))            # alpha must not darken it

    def tearDown(self):
        bpy.ops.wm.read_homefile(use_empty=True)
        self.tmp.cleanup()

    def shown(self, path):
        """Number of the image (from 1) each video frame shows, and the largest error."""
        scene = bpy.context.scene
        strip = scene.sequence_editor_create().strips.new_movie("m", path, 1, 1)
        scene.render.resolution_x = scene.render.resolution_y = 16
        scene.render.resolution_percentage = 100
        scene.view_settings.view_transform = "Standard"
        scene.render.image_settings.file_format = "PNG"
        scene.render.filepath = os.path.join(self.tmp.name, "frame.png")
        numbers, error = [], 0
        for f in range(1, strip.frame_duration + 1):
            scene.frame_set(f)
            bpy.ops.render.render(write_still=True)
            grey = pixels(scene.render.filepath)[..., :3].mean()
            n = int(np.argmin([abs(grey - g) for g in self.greys]))
            numbers.append(n + 1)
            error = max(error, abs(grey - self.greys[n]))
        return numbers, error

    def test_forwards_and_backwards(self):
        path = os.path.join(self.tmp.name, "full.mp4")
        turntable.encode(self.files, path, {"fps": 60, "bitrate": 20000}, 60)
        numbers, error = self.shown(path)
        self.assertEqual(numbers, [1, 2, 3, 4, 5, 6, 7, 8, 8, 7, 6, 5, 4, 3, 2, 1])
        self.assertLess(error, 0.02)                            # same colours as the PNGs
        self.assertEqual([s.name for s in bpy.data.scenes], ["Scene"])      # helper scene gone

    def test_half_the_frames_same_length(self):
        path = os.path.join(self.tmp.name, "small.mp4")
        turntable.encode(self.files, path, {"fps": 30, "bitrate": 1600}, 60)
        self.assertEqual(self.shown(path)[0], [1, 3, 5, 7, 8, 6, 4, 2])
        self.assertEqual(round(bpy.data.movieclips.load(path).fps), 30)


@unittest.skipUnless(TEMPLATE.is_file(), f"template not found: {TEMPLATE}")
class TestRender(unittest.TestCase):
    """The template's Test Monkey as product, tiny images."""

    def setUp(self):
        bpy.ops.wm.open_mainfile(filepath=str(TEMPLATE), load_ui=False)
        self.tmp = tempfile.TemporaryDirectory()
        self.scene = bpy.context.scene
        render.setup_device(self.scene, CFG["render"])
        self.scene.cycles.samples = 4
        self.scene.render.use_persistent_data = True            # as in the render job
        self.cfg = copy.deepcopy(CFG)
        self.cfg["turntable"].update(frames=5, short_edge=48)
        self.root = pipeline.product_root(self.cfg)
        pipeline.reframe(self.cfg, self.root)
        self.log = []

    def tearDown(self):
        bpy.ops.wm.read_homefile(use_empty=True)
        self.tmp.cleanup()

    def state(self):
        camera = self.scene.objects["Hauptkamera"].data
        r = self.scene.render
        return ([round(v, 6) for row in self.root.matrix_world for v in row], self.scene.camera.name,
                r.resolution_x, r.resolution_y, r.resolution_percentage, camera.lens, camera.shift_x,
                camera.shift_y, self.scene.objects[self.cfg["template"]["background_spot_target"]].location.x,
                self.scene.view_settings.exposure)

    def sequence(self, **settings):
        settings = {"camera": "Front_Top", "background": "Bright", "format": "1:1", **settings}
        return turntable.render_sequence(self.scene, self.cfg, settings, os.path.join(self.tmp.name, "seq"),
                                         self.log.append)

    def test_turns_and_puts_everything_back(self):
        self.scene.render.resolution_percentage = 50            # set by hand: no effect
        before = self.state()
        files = self.sequence()
        self.assertEqual(self.state(), before)
        self.assertEqual([os.path.basename(f) for f in files], [f"{i:04d}.png" for i in range(1, 6)])
        self.assertEqual(self.log[-1], "[5/5] 0005.png")
        images = [pixels(f)[..., :3] for f in files]
        self.assertEqual(images[0].shape, (48, 48, 3))
        self.assertLess(np.abs(images[0] - images[4]).mean(), 0.005)        # full turn: same image
        for a, b in ((0, 1), (1, 2), (2, 3), (0, 2)):           # Cycles sees every turn
            self.assertGreater(np.abs(images[a] - images[b]).mean(), 0.01)

    def test_steady_background(self):
        """The background spot stands inside the product (22.12.2026: its light on the blue
        background went from 0.46 to 0.66 during the turn). A screen on one side of the
        spot, turned away and into its light, must not change the background."""
        me = bpy.data.meshes.new("screen")
        me.from_pydata([(-0.2, 0.1, -0.3), (0.2, 0.1, -0.3), (0.2, 0.1, 0.1), (-0.2, 0.1, 0.1)], [],
                       [(0, 1, 2, 3)])
        screen = bpy.data.objects.new("screen", me)
        bpy.data.collections[self.cfg["template"]["product_collection"]].objects.link(screen)
        screen.parent = self.root
        screen.matrix_world = Matrix()
        self.cfg["turntable"].update(frames=3)                  # 0, 180 and 360 degrees
        self.scene.cycles.samples = 32
        light = self.scene.objects[self.cfg["template"]["background_spot"]]
        a, b, _ = [pixels(f)[42:46, 18:30, :3].mean() for f in self.sequence(camera="Front", background="Blue")]
        self.assertAlmostEqual(a, b, delta=0.05)                # without the fix: 0.24 and 0.63
        self.assertIsNone(light.light_linking.blocker_collection)       # as in the template again

    def test_product_stays_in_the_image(self):
        """Every vertex at 36 angles: inside the space from the config, and it is used."""
        t = self.cfg["turntable"]
        points = placement.world_points([self.root])
        for name, fmt in (("Hauptkamera", "1:1"), ("Frontansicht links", "16:9"), ("ISO-Ansicht rechts", "1:1")):
            r = self.scene.render
            entry = next(f for f in self.cfg["output"]["formats"] if f["name"] == fmt)
            r.resolution_x, r.resolution_y = turntable.image_size(entry, 1080)
            camera = self.scene.objects[name]
            width, height = turntable.frame(self.scene, camera, self.root, t)
            bpy.context.view_layer.update()
            seen = []
            for degrees in range(0, 360, 10):
                turned = points @ np.array(Matrix.Rotation(math.radians(degrees), 3, "Z")).T
                seen += [world_to_camera_view(self.scene, camera, Vector(p))[:2] for p in turned]
            lo, hi = np.min(seen, axis=0), np.max(seen, axis=0)
            self.assertGreaterEqual(lo[0], 0.5 - t["width_max"] / 2 - 0.002, name)
            self.assertLessEqual(hi[0], 0.5 + t["width_max"] / 2 + 0.002, name)
            self.assertGreaterEqual(lo[1], 0.5 - t["height_max"] / 2 - 0.002, name)
            self.assertLessEqual(hi[1], 0.5 + t["height_max"] / 2 + 0.002, name)
            self.assertTrue(math.isclose(width, t["width_max"], abs_tol=1e-6)
                            or math.isclose(height, t["height_max"], abs_tol=1e-6))
            self.assertAlmostEqual(hi[0] - lo[0], width, delta=0.02)
            self.assertAlmostEqual(hi[1] - lo[1], height, delta=0.02)

    def test_a_cut_shown_in_the_viewport_is_no_turntable(self):
        cut.apply(self.cfg, cut.settings_for(self.cfg["cut"], "half", "left"))
        self.cfg["turntable"]["frames"] = 2
        self.sequence()
        self.assertFalse(cut.is_shown(self.cfg))

    def test_preview(self):
        """Nathan, 22.12.2026: a few angles as one image before the long render."""
        self.cfg["turntable"].update(preview_images=4, preview_short_edge=32)
        path = os.path.join(self.tmp.name, "preview.png")
        before = self.state()
        turntable.render_preview(self.scene, self.cfg, path, self.log.append)
        self.assertEqual(self.state(), before)
        self.assertTrue(os.path.isfile(path))
        self.assertIn("[4/4] 0004.png", self.log)
        w = pixels(path).shape[1]
        self.assertGreater(w, 4 * 56)                           # 16:9: 56 x 32 per angle

    def render_all(self, **kwargs):
        self.log.clear()
        return turntable.render_turntable(self.scene, self.cfg, self.tmp.name, "922-S7-09-00003", "B-01",
                                          self.log.append, **kwargs)

    def interrupt_after(self, images):
        def log(line):
            if line.startswith(f"[{images}/"):
                raise KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt):
            turntable.render_turntable(self.scene, self.cfg, self.tmp.name, "922-S7-09-00003", "B-01", log)

    def rendered(self):
        return [line.split()[0] for line in self.log if line.startswith("[")]

    def test_goes_on_after_an_interruption(self):
        self.interrupt_after(3)
        self.assertEqual(len(self.render_all()), 2)
        self.assertEqual(self.rendered(), ["[3/5]", "[4/5]", "[5/5]"])      # the last one again
        folder = os.path.join(self.tmp.name, "Render", "Bright_Front_Top")
        self.assertEqual(len(os.listdir(folder)), 5)            # no trace of the interruption
        self.render_all()                                       # finished: anew
        self.assertEqual(len(self.rendered()), 5)

    def test_starts_anew_after_a_change(self):
        self.interrupt_after(3)
        pipeline.turn_product(self.cfg, "Z", 90)
        self.render_all()
        self.assertEqual(len(self.rendered()), 5)

    def test_images_of_an_earlier_turntable_do_not_count(self):
        self.render_all()
        folder = os.path.join(self.tmp.name, "Render", "Bright_Front_Top")
        for name in os.listdir(folder):
            os.utime(os.path.join(folder, name), (1, 1))        # long ago
        self.interrupt_after(2)
        self.render_all()
        self.assertEqual(self.rendered(), ["[2/5]", "[3/5]", "[4/5]", "[5/5]"])

    def test_videos_there_already(self):
        self.render_all()
        self.assertEqual(self.render_all(overwrite=False), [])
        self.assertEqual(self.rendered(), [])

    def test_old_videos_do_not_hide_an_interrupted_turntable(self):
        self.render_all()
        self.interrupt_after(3)
        self.assertEqual(len(self.render_all(overwrite=False)), 2)
        self.assertEqual(self.rendered(), ["[3/5]", "[4/5]", "[5/5]"])

    def test_unknown_choice(self):
        for key, value, text in (("camera", "Top", "Kamera „Top“"), ("background", "Pink", "Hintergrund „Pink“"),
                                 ("format", "4:3", "Bildformat „4:3“")):
            with self.assertRaisesRegex(ValueError, text):
                self.sequence(**{key: value})

    def test_folders_and_names(self):
        self.cfg["turntable"]["frames"] = 3
        turntable.store(self.scene, {"camera": "Front", "background": "Grey", "format": "16:9"})
        videos = turntable.render_turntable(self.scene, self.cfg, self.tmp.name, "922-S7-09-00003", "B-01",
                                            self.log.append)
        output = os.path.join(self.tmp.name, "Medien-Output")
        self.assertEqual(videos, [os.path.join(output, f"922-S7-09-00003_B-01_Grey_Front_Rotation{s}.mp4")
                                  for s in ("", "_compressed")])
        self.assertTrue(all(os.path.getsize(v) > 0 for v in videos))
        self.assertEqual(os.listdir(os.path.join(self.tmp.name, "Render")), ["Grey_Front"])
        self.assertEqual(len(os.listdir(os.path.join(self.tmp.name, "Render", "Grey_Front"))), 3)
        self.assertEqual(self.log[-1], "video: 922-S7-09-00003_B-01_Grey_Front_Rotation_compressed.mp4")


if __name__ == "__main__":
    unittest.main()
