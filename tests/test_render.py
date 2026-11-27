import copy
import os
import tempfile
import unittest

import bpy
import numpy as np

from dis_render.core import config, render
from fixtures import TEMPLATE

CFG = config.load_config()


class TestSetupDevice(unittest.TestCase):
    """Works on every PC: checks consistency, not which GPU is present."""

    def setUp(self):
        bpy.ops.wm.read_homefile(use_empty=True)
        self.scene = bpy.context.scene

    def test_config_order(self):
        device = render.setup_device(self.scene, CFG["render"])
        self.assertIn(device, CFG["render"]["device_order"])
        self.assertEqual(self.scene.cycles.device, "CPU" if device == "CPU" else "GPU")
        self.assertEqual(self.scene.cycles.denoiser,
                         "OPTIX" if device == "OPTIX" else "OPENIMAGEDENOISE")
        if device != "CPU":
            prefs = bpy.context.preferences.addons["cycles"].preferences
            used = [d.type for d in prefs.devices if d.use]
            self.assertTrue(used)
            self.assertEqual(set(used), {device})            # CPU not used alongside the GPU

    def test_cpu_only(self):
        device = render.setup_device(self.scene, {"device_order": ["CPU"],
                                                  "denoiser_order": ["OPTIX", "OPENIMAGEDENOISE"]})
        self.assertEqual((device, self.scene.cycles.device, self.scene.cycles.denoiser),
                         ("CPU", "CPU", "OPENIMAGEDENOISE"))  # OptiX denoiser needs an OptiX device

    def test_unknown_backend_falls_through(self):
        device = render.setup_device(self.scene, {"device_order": ["NOPE", "CPU"],
                                                  "denoiser_order": ["OPENIMAGEDENOISE"]})
        self.assertEqual(device, "CPU")


@unittest.skipUnless(TEMPLATE.is_file(), f"template not found: {TEMPLATE}")
class TestSetBackground(unittest.TestCase):
    def setUp(self):
        bpy.ops.wm.open_mainfile(filepath=str(TEMPLATE), load_ui=False)
        t = CFG["template"]
        self.mod = bpy.data.objects[t["cyclorama"]].modifiers[t["background_modifier"]]

    def test_all_backgrounds(self):
        for b in CFG["backgrounds"]:
            render.set_background(CFG["template"], CFG["backgrounds"], b["name"])
            self.assertEqual(getattr(self.mod.properties.inputs, CFG["template"]["background_socket"]).value,
                             b["index"], b["name"])

    def test_unknown_name(self):
        with self.assertRaises(ValueError) as ctx:
            render.set_background(CFG["template"], CFG["backgrounds"], "Pink")
        self.assertIn("Pink", str(ctx.exception))


def srgb_to_linear(c):
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def linear_to_srgb(c):
    c = np.clip(c, 0, 1)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055)


def write_png(path, rgba, float_buffer):
    """float_buffer=True writes a 16-bit PNG, False an 8-bit one (raw values, no colour conversion).
    New float images count as premultiplied when saved – keep alpha at 1 there."""
    h, w = rgba.shape[:2]
    img = bpy.data.images.new("src", w, h, alpha=True, float_buffer=float_buffer)
    img.colorspace_settings.name = "Non-Color"
    img.pixels.foreach_set(rgba.astype(np.float32).ravel())
    img.filepath_raw = path
    img.file_format = "PNG"
    img.save()
    bpy.data.images.remove(img)


def read_png(path):
    """(raw RGBA values, bit depth from the PNG header)."""
    img = bpy.data.images.load(path, check_existing=False)
    img.colorspace_settings.name = "Non-Color"
    w, h = img.size
    px = np.empty(w * h * 4, dtype=np.float32)
    img.pixels.foreach_get(px)
    bpy.data.images.remove(img)
    with open(path, "rb") as f:
        depth = f.read(25)[24]
    return px.reshape(h, w, 4).astype(np.float64), depth


class TestPostExpose(unittest.TestCase):
    def setUp(self):
        bpy.ops.wm.read_homefile(use_empty=True)
        self.tmp = tempfile.TemporaryDirectory()
        self.src = os.path.join(self.tmp.name, "src.png")
        self.dst = os.path.join(self.tmp.name, "dst.png")
        ramp = np.linspace(0, 1, 64)
        self.rgba = np.stack([ramp, ramp[::-1], np.full(64, 0.5), np.ones(64)], axis=1)[None]   # 64 x 1

    def tearDown(self):
        self.tmp.cleanup()

    def test_16bit_in_8bit_out_matches_model(self):
        write_png(self.src, self.rgba, float_buffer=True)
        self.assertEqual(read_png(self.src)[1], 16)
        render.post_expose(self.src, self.dst, 1.70)
        out, depth = read_png(self.dst)
        self.assertEqual(depth, 8)
        expected = linear_to_srgb(srgb_to_linear(self.rgba[..., :3]) * 2 ** 1.70)
        np.testing.assert_allclose(out[..., :3], expected, atol=0.6 / 255)

    def test_known_value(self):
        write_png(self.src, np.array([[[0.5, 0.5, 0.5, 1.0]]]), float_buffer=True)
        render.post_expose(self.src, self.dst, 1.70)
        self.assertAlmostEqual(read_png(self.dst)[0][0, 0, 0], 0.852, delta=1 / 255)   # mid grey → 0.852

    def test_zero_ev_keeps_the_image(self):
        write_png(self.src, self.rgba, float_buffer=True)
        render.post_expose(self.src, self.dst, 0.0)
        np.testing.assert_allclose(read_png(self.dst)[0], self.rgba, atol=0.6 / 255)

    def test_alpha_untouched_and_highlights_clip(self):
        rgba = np.array([[[0.9, 0.2, 0.0, 0.3], [0.1, 0.1, 0.1, 0.7]]])
        write_png(self.src, rgba, float_buffer=False)                    # 8-bit source with alpha
        render.post_expose(self.src, self.dst, 3.0)
        out = read_png(self.dst)[0]
        np.testing.assert_allclose(out[..., 3], rgba[..., 3], atol=0.6 / 255)
        self.assertAlmostEqual(out[0, 0, 0], 1.0, delta=0.6 / 255)        # 0.9 × 8 → clipped white


def emission_plane_scene(linear_value):
    """Tiny scene: orthographic camera looking at an emission plane that covers the middle of
    the frame; the rest is transparent (film transparent), Standard view transform."""
    bpy.ops.wm.read_homefile(use_empty=True)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.render.film_transparent = True
    scene.render.resolution_x, scene.render.resolution_y = 64, 36
    scene.view_settings.view_transform = "Standard"
    mesh = bpy.data.meshes.new("plane")
    mesh.from_pydata([(-0.5, -0.3, 0), (0.5, -0.3, 0), (0.5, 0.3, 0), (-0.5, 0.3, 0)], [], [(0, 1, 2, 3)])
    plane = bpy.data.objects.new("plane", mesh)
    scene.collection.objects.link(plane)
    mat = bpy.data.materials.new("emit")
    nt = mat.node_tree
    nt.nodes.clear()
    emit = nt.nodes.new("ShaderNodeEmission")
    emit.inputs["Color"].default_value = (linear_value, linear_value, linear_value, 1)
    nt.links.new(emit.outputs["Emission"], nt.nodes.new("ShaderNodeOutputMaterial").inputs["Surface"])
    mesh.materials.append(mat)
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    cam.data.type, cam.data.ortho_scale = "ORTHO", 2.0
    cam.location = (0, 0, 2)
    scene.collection.objects.link(cam)
    scene.camera = cam
    return scene


class TestAutoExposure(unittest.TestCase):
    def test_reaches_target_analytically(self):
        # emission 0.05 (linear); Standard view: brightness(ev) = sRGB(0.05 * 2**ev)
        scene = emission_plane_scene(0.05)
        ev = render.auto_exposure(scene, 0.54, percent=100, samples=4)
        expected = np.log2(srgb_to_linear(np.array(0.54)) / 0.05)          # ≈ 2.32 EV
        self.assertAlmostEqual(ev, float(expected), delta=0.05)

    def test_scene_left_unchanged(self):
        scene = emission_plane_scene(0.05)
        scene.render.resolution_percentage, scene.cycles.samples = 77, 99
        scene.view_settings.exposure = 0.3
        settings = scene.render.image_settings
        settings.file_format, settings.color_depth = "OPEN_EXR", "32"
        render.auto_exposure(scene, 0.54, percent=100, samples=4)
        self.assertEqual((scene.render.resolution_percentage, scene.cycles.samples), (77, 99))
        self.assertAlmostEqual(scene.view_settings.exposure, 0.3)
        self.assertEqual((settings.file_format, settings.color_depth), ("OPEN_EXR", "32"))

    def test_no_product_pixels(self):
        scene = emission_plane_scene(0.05)
        bpy.data.objects.remove(bpy.data.objects["plane"])
        with self.assertRaises(ValueError):
            render.auto_exposure(scene, 0.54, percent=100, samples=4)


@unittest.skipUnless(TEMPLATE.is_file(), f"template not found: {TEMPLATE}")
class TestRenderView(unittest.TestCase):
    """Tiny renders of the template's Test Monkey (still there: the template is only opened)."""

    @classmethod
    def setUpClass(cls):
        bpy.ops.wm.open_mainfile(filepath=str(TEMPLATE), load_ui=False)
        cls.scene = bpy.context.scene
        render.setup_device(cls.scene, CFG["render"])
        cls.scene.render.resolution_percentage, cls.scene.cycles.samples = 4, 8
        cls.camera = cls.scene.objects["Frontansicht"]
        cls.backgrounds = {b["name"]: b for b in CFG["backgrounds"]}

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.tmp.cleanup()

    def render(self, background, name, exposure=0.0):
        path = os.path.join(self.tmp.name, name)
        render.render_view(self.scene, self.camera, CFG["template"], background, path, exposure)
        return read_png(path)

    def test_writes_8bit_rgba_to_the_exact_path(self):
        render.render_view(self.scene, self.camera, CFG["template"], self.backgrounds["Bright"],
                           os.path.join(self.tmp.name, "a_b.png"))
        self.assertEqual(os.listdir(self.tmp.name), ["a_b.png"])
        with open(os.path.join(self.tmp.name, "a_b.png"), "rb") as f:
            head = f.read(26)
        self.assertEqual((head[24], head[25]), (8, 6))                   # 8 bit, RGBA

    def test_post_exposure_applied(self):
        grey = self.backgrounds["Grey"]
        plain = {k: v for k, v in grey.items() if k != "post_exposure"}
        exposed, depth = self.render(grey, "exposed.png")
        raw, _ = self.render(plain, "raw.png")
        self.assertEqual(depth, 8)
        expected = linear_to_srgb(srgb_to_linear(raw[..., :3]) * 2 ** grey["post_exposure"])
        self.assertLess(np.abs(exposed[..., :3] - expected).mean(), 2 / 255)
        self.assertGreater(exposed[..., :3].mean(), raw[..., :3].mean() + 0.05)

    def test_exposure_parameter(self):
        transparent = self.backgrounds["Transparent"]
        dark, _ = self.render(transparent, "dark.png", exposure=0.0)
        bright, _ = self.render(transparent, "bright.png", exposure=2.0)
        opaque = dark[..., 3] > 0.99
        self.assertTrue(opaque.any())                                    # the monkey
        self.assertLess(opaque.mean(), 0.5)                              # background transparent
        self.assertGreater(bright[opaque][:, :3].mean(), dark[opaque][:, :3].mean() + 0.1)


@unittest.skipUnless(TEMPLATE.is_file(), f"template not found: {TEMPLATE}")
class TestRenderAll(unittest.TestCase):
    """2 cameras x 2 backgrounds of the template's Test Monkey, tiny renders."""

    ARTICLE, REVISION = "931-S7-09-00026", "B-01"

    @classmethod
    def setUpClass(cls):
        bpy.ops.wm.open_mainfile(filepath=str(TEMPLATE), load_ui=False)
        cls.scene = bpy.context.scene
        render.setup_device(cls.scene, CFG["render"])
        cls.scene.render.resolution_percentage, cls.scene.cycles.samples = 4, 8
        cls.cfg = copy.deepcopy(CFG)
        for cam in cls.cfg["cameras"]:
            cam["enabled"] = cam["object"] in ("Frontansicht", "Seitenkamera")
        cls.cfg["backgrounds"] = [b for b in cls.cfg["backgrounds"] if b["name"] in ("Grey", "Transparent")]

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = os.path.join(self.tmp.name, "Medien-Output")       # created by render_all
        self.log = []

    def tearDown(self):
        self.tmp.cleanup()

    def run_all(self, **kwargs):
        return render.render_all(self.scene, self.cfg, self.out, self.ARTICLE, self.REVISION,
                                 log=self.log.append, **kwargs)

    def name(self, background, camera):
        return f"{self.ARTICLE}_{self.REVISION}_{background}_{camera}.png"

    def test_all_combinations_named_after_the_scheme(self):
        camera, exposure = self.scene.camera, self.scene.view_settings.exposure
        written = self.run_all()
        expected = sorted(self.name(b, c) for b in ("Grey", "Transparent") for c in ("Front", "Side"))
        self.assertEqual(sorted(os.listdir(self.out)), expected)
        self.assertEqual(sorted(os.path.basename(p) for p in written), expected)
        self.assertTrue(any(line.startswith("Transparent: exposure") for line in self.log))
        self.assertEqual((self.scene.camera, self.scene.view_settings.exposure), (camera, exposure))

    def existing_file(self):
        os.makedirs(self.out)
        path = os.path.join(self.out, self.name("Grey", "Front"))
        with open(path, "wb") as f:
            f.write(b"old")
        return path

    def test_skips_existing_files_when_asked(self):
        path = self.existing_file()
        written = self.run_all(overwrite=False)
        self.assertEqual(len(written), 3)
        with open(path, "rb") as f:
            self.assertEqual(f.read(), b"old")
        self.assertTrue(any("skipped" in line for line in self.log))

    def test_overwrites_by_default(self):
        """Nathan, 27.11.2026: existing renders are overwritten unless told otherwise."""
        path = self.existing_file()
        written = self.run_all()
        self.assertEqual(len(written), 4)
        with open(path, "rb") as f:
            self.assertEqual(f.read(8), b"\x89PNG\r\n\x1a\n")
