import copy
import os
import tempfile
import unittest
from unittest import mock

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


def linear_to_srgb(c, clip=True):
    c = np.clip(c, 0, 1) if clip else np.maximum(c, 0)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055)


def shoulder(g, knee):
    """Reference model of the highlight roll-off (DESIGN §10), written out per value."""
    out = np.array(g, dtype=np.float64)
    if knee >= 1.0:
        return np.minimum(out, 1.0)
    above = out > knee
    out[above] = knee + (1 - knee) * (1 - np.exp(-(out[above] - knee) / (1 - knee)))
    return out


def post_exposure_model(rgb, ev, knee):
    return shoulder(linear_to_srgb(srgb_to_linear(rgb) * 2 ** ev, clip=False), knee)


class TestSoftClip(unittest.TestCase):
    KNEE = 0.62

    def test_unchanged_up_to_the_knee(self):
        g = np.linspace(0, self.KNEE, 50)
        np.testing.assert_array_equal(render._soft_clip(g, self.KNEE), g)

    def test_known_values(self):
        g = np.array([0.8, 1.0, 1.33, 2.0])
        np.testing.assert_allclose(render._soft_clip(g, self.KNEE), [0.763, 0.860, 0.941, 0.990], atol=1e-3)
        np.testing.assert_allclose(render._soft_clip(g, self.KNEE), shoulder(g, self.KNEE), rtol=1e-12)

    def test_rising_and_below_white(self):
        y = render._soft_clip(np.linspace(0, 5, 500), self.KNEE)
        self.assertTrue(np.all(np.diff(y) > 0))           # brighter stays brighter: no flat white areas
        self.assertLess(y.max(), 1.0)

    def test_no_kink_at_the_knee(self):
        eps = 1e-6
        slope = (render._soft_clip(np.array([self.KNEE + eps]), self.KNEE)[0] - self.KNEE) / eps
        self.assertAlmostEqual(slope, 1.0, places=4)

    def test_knee_one_is_hard_clipping(self):
        g = np.array([0.0, 0.5, 0.99, 1.0, 1.5, 3.0])
        np.testing.assert_array_equal(render._soft_clip(g, 1.0), np.minimum(g, 1.0))

    def test_linear_to_srgb_keeps_values_above_white(self):
        """The shoulder must see how far above 1 a value lies (1.33 and 3.0 are different greys)."""
        self.assertGreater(render._linear_to_srgb(np.array([2.0]))[0], 1.0)
        self.assertEqual(render._linear_to_srgb(np.array([-0.1]))[0], 0.0)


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

    def test_knee_matches_model_and_nothing_burns_out(self):
        write_png(self.src, self.rgba, float_buffer=True)
        render.post_expose(self.src, self.dst, 1.65, 0.62)
        out, depth = read_png(self.dst)
        self.assertEqual(depth, 8)
        expected = post_exposure_model(self.rgba[..., :3], 1.65, 0.62)
        np.testing.assert_allclose(out[..., :3], expected, atol=0.6 / 255)
        self.assertLess(out[..., :3].max(), 254.5 / 255)                  # hard clip: 26 of 64 white

    def test_knee_leaves_midtones_and_alpha_alone(self):
        write_png(self.src, self.rgba, float_buffer=True)
        render.post_expose(self.src, self.dst, 1.65)
        hard = read_png(self.dst)[0]
        render.post_expose(self.src, self.dst, 1.65, 0.62)
        soft = read_png(self.dst)[0]
        mid = linear_to_srgb(srgb_to_linear(self.rgba[..., :3]) * 2 ** 1.65) <= 0.6
        self.assertTrue(mid.any())
        np.testing.assert_allclose(soft[..., :3][mid], hard[..., :3][mid], atol=0.6 / 255)
        np.testing.assert_allclose(soft[..., 3], self.rgba[..., 3], atol=0.6 / 255)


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
        plain = {k: v for k, v in grey.items() if k not in ("post_exposure", "highlight_knee")}
        exposed, depth = self.render(grey, "exposed.png")
        raw, _ = self.render(plain, "raw.png")
        self.assertEqual(depth, 8)
        expected = post_exposure_model(raw[..., :3], grey["post_exposure"], grey.get("highlight_knee", 1.0))
        self.assertLess(np.abs(exposed[..., :3] - expected).mean(), 2 / 255)
        self.assertGreater(exposed[..., :3].mean(), raw[..., :3].mean() + 0.05)

    def test_background_switch_with_persistent_data(self):
        """DESIGN §10: with persistent data Cycles kept the first background for every
        image (Grey after Transparent came out transparent) until set_background tagged
        the cyclorama for update."""
        self.scene.render.use_persistent_data = True
        try:
            first, _ = self.render(self.backgrounds["Transparent"], "t1.png")
            grey, _ = self.render(self.backgrounds["Grey"], "g.png")
            again, _ = self.render(self.backgrounds["Transparent"], "t2.png")
        finally:
            self.scene.render.use_persistent_data = False
        self.assertLess(first[..., 3].mean(), 0.5)
        self.assertGreater(grey[..., 3].min(), 0.99)                     # opaque everywhere
        self.assertLess(again[..., 3].mean(), 0.5)

    def test_exposure_parameter(self):
        transparent = self.backgrounds["Transparent"]
        dark, _ = self.render(transparent, "dark.png", exposure=0.0)
        bright, _ = self.render(transparent, "bright.png", exposure=2.0)
        opaque = dark[..., 3] > 0.99
        self.assertTrue(opaque.any())                                    # the monkey
        self.assertLess(opaque.mean(), 0.5)                              # background transparent
        self.assertGreater(bright[opaque][:, :3].mean(), dark[opaque][:, :3].mean() + 0.1)


class TestFormat(unittest.TestCase):
    """Image format per project (Nathan, 18.12.2026): aspect ratio from cfg["output"]["formats"]
    + long edge in pixels = render resolution; 1:1 images get a suffix, 16:9 none."""

    def fmt(self, name):
        return next(f for f in CFG["output"]["formats"] if f["name"] == name)

    def test_find_format(self):
        formats = CFG["output"]["formats"]
        self.assertEqual(render.find_format(formats, 4000, 2250)["name"], "16:9")
        self.assertEqual(render.find_format(formats, 3000, 1688)["name"], "16:9")  # rounded
        self.assertEqual(render.find_format(formats, 2250, 2250)["name"], "1:1")
        self.assertIsNone(render.find_format(formats, 1000, 800))

    def test_size_from_the_long_edge(self):
        self.assertEqual(render.format_size(self.fmt("16:9"), 4000), (4000, 2250))
        self.assertEqual(render.format_size(self.fmt("1:1"), 3000), (3000, 3000))

    def test_ratio_suffix_without_a_scene(self):
        """Sidecar -> batch dialog: the suffix from width and height alone."""
        formats = CFG["output"]["formats"]
        self.assertEqual([render.ratio_suffix(formats, x, y)
                          for x, y in ((4000, 2250), (2000, 2000), (1000, 800))],
                         ["", "_1x1", "_5x4"])

    def test_portrait_refused(self):
        with self.assertRaises(ValueError):
            render.format_size({"name": "9:16", "ratio": [9, 16], "suffix": ""}, 4000)

    def test_set_format_and_suffix(self):
        scene = bpy.data.scenes.new("format test")
        try:
            render.set_format(scene, self.fmt("1:1"), 2000)
            self.assertEqual((scene.render.resolution_x, scene.render.resolution_y), (2000, 2000))
            self.assertEqual(render.format_suffix(scene, CFG["output"]["formats"]), "_1x1")
            scene.render.resolution_x, scene.render.resolution_y = 1000, 800    # by hand
            self.assertEqual(render.format_suffix(scene, CFG["output"]["formats"]), "_5x4")
        finally:
            bpy.data.scenes.remove(scene)

    def test_suffix_by_hand_has_at_most_two_digits(self):
        """Nathan, 18.12.2026: a resolution set by hand gets its aspect ratio as suffix, at
        most "_XXxYY" - rounded to the nearest such ratio."""
        scene = bpy.data.scenes.new("format test")
        try:
            for (x, y), suffix in (((1001, 800), "_5x4"), ((1006, 1000), "_99x98"),
                                   ((3990, 1000), "_4x1")):
                scene.render.resolution_x, scene.render.resolution_y = x, y
                self.assertEqual(render.format_suffix(scene, CFG["output"]["formats"]), suffix)
            for y in (800, 1000, 2250):
                for x in range(y, 3 * y, 7):
                    scene.render.resolution_x, scene.render.resolution_y = x, y
                    self.assertRegex(render.format_suffix(scene, CFG["output"]["formats"]),
                                     r"^(_\d{1,2}x\d{1,2})?$", (x, y))
        finally:
            bpy.data.scenes.remove(scene)

    @unittest.skipUnless(TEMPLATE.is_file(), f"template not found: {TEMPLATE}")
    def test_template_is_the_format_without_suffix(self):
        """Old projects and their image names stay as they are."""
        bpy.ops.wm.open_mainfile(filepath=str(TEMPLATE), load_ui=False)
        r = bpy.context.scene.render
        fmt = render.find_format(CFG["output"]["formats"], r.resolution_x, r.resolution_y)
        self.assertEqual((fmt["name"], fmt["suffix"]), ("16:9", ""))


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

    def test_square_format_gets_its_suffix(self):
        """1:1 next to 16:9 in the same output folder: own names, square images."""
        r = self.scene.render
        saved = r.resolution_x, r.resolution_y
        try:
            square = next(f for f in self.cfg["output"]["formats"] if f["name"] == "1:1")
            render.set_format(self.scene, square, saved[0])
            written = self.run_all()
        finally:
            r.resolution_x, r.resolution_y = saved
        expected = sorted(self.name(b, c + "_1x1") for b in ("Grey", "Transparent")
                          for c in ("Front", "Side"))
        self.assertEqual(sorted(os.path.basename(p) for p in written), expected)
        with open(written[0], "rb") as f:
            head = f.read(24)
        width, height = int.from_bytes(head[16:20], "big"), int.from_bytes(head[20:24], "big")
        self.assertEqual(width, height)


@unittest.skipUnless(TEMPLATE.is_file(), f"template not found: {TEMPLATE}")
class TestBackgroundSpot(unittest.TestCase):
    """The background spot stays centred behind the product for Front_Left/Right (Nathan,
    04.12.2026: he set the empty's X to about ±2.25 m by hand, DESIGN §10)."""

    LEFT, RIGHT = "Frontansicht links", "Frontansicht rechts"

    def setUp(self):
        bpy.ops.wm.open_mainfile(filepath=str(TEMPLATE), load_ui=False)
        self.scene = bpy.context.scene
        t = CFG["template"]
        self.spot = self.scene.objects[t["background_spot_target"]]
        self.target = self.scene.objects[t["camera_target"]]
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.tmp.cleanup()

    def spot_x(self, camera):
        return render.background_spot_x(self.scene.objects[camera], self.target, self.spot)

    def test_exact_values_in_the_template(self):
        self.assertAlmostEqual(self.spot_x(self.LEFT), 2.2531, places=4)
        self.assertAlmostEqual(self.spot_x(self.RIGHT), -2.2531, places=4)
        for camera in ("Frontansicht", "Hauptkamera"):                   # on the axis anyway
            self.assertAlmostEqual(self.spot_x(camera), 0.0, places=6)

    def test_spot_lies_on_the_line_of_sight(self):
        c = self.scene.objects[self.LEFT].matrix_world.translation
        t = self.target.matrix_world.translation
        s = np.array([self.spot_x(self.LEFT), self.spot.location.y])
        d1, d2 = np.array([t.x - c.x, t.y - c.y]), s - np.array([c.x, c.y])
        self.assertAlmostEqual(float(d1[0] * d2[1] - d1[1] * d2[0]), 0.0, places=9)  # collinear in plan view
        self.assertGreater(float(np.dot(d1, d2)), 0.0)                   # behind the target, not in front of the camera

    def cfg_with(self, *cameras):
        cfg = copy.deepcopy(CFG)
        for cam in cfg["cameras"]:
            cam["enabled"] = cam["object"] in cameras
        cfg["backgrounds"] = [b for b in cfg["backgrounds"] if b["name"] == "Bright"]  # no auto exposure
        return cfg

    def run_recording(self, cfg, fail_at=None):
        """render_all with render_view replaced: records the spot location per camera, renders nothing."""
        seen = {}

        def fake_render_view(scene, camera, template, background, path, exposure=0.0):
            seen[camera.name] = tuple(self.spot.location)
            if camera.name == fail_at:
                raise RuntimeError("render failed")

        with mock.patch.object(render, "render_view", side_effect=fake_render_view):
            render.render_all(self.scene, cfg, self.tmp.name, "931-S7-09-00026", "B-01", log=lambda m: None)
        return seen

    def test_render_all_moves_only_flagged_cameras(self):
        self.spot.location.x = 0.3                     # not the template value: "kept" must mean the file's X
        home = tuple(self.spot.location)
        seen = self.run_recording(self.cfg_with("Frontansicht", self.LEFT, self.RIGHT, "Hauptkamera",
                                                "ISO-Ansicht links", "Seitenkamera"))
        self.assertEqual(len(seen), 6)
        self.assertAlmostEqual(seen[self.LEFT][0], 2.2531, places=4)
        self.assertAlmostEqual(seen[self.RIGHT][0], -2.2531, places=4)
        for camera, location in seen.items():
            self.assertEqual(location[1:], home[1:], camera)                 # Y and Z never touched
            if camera not in (self.LEFT, self.RIGHT):
                self.assertEqual(location, home, camera)                     # back after Front_Left/Right

    def test_restored_when_a_flagged_camera_is_last(self):
        home = tuple(self.spot.location)
        self.run_recording(self.cfg_with("Frontansicht", self.RIGHT))
        self.assertEqual(tuple(self.spot.location), home)

    def test_restored_after_an_error(self):
        home = tuple(self.spot.location)
        with self.assertRaises(RuntimeError):
            self.run_recording(self.cfg_with(self.LEFT, "Hauptkamera"), fail_at=self.LEFT)
        self.assertEqual(tuple(self.spot.location), home)
