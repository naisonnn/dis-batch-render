import math
import unittest

import bpy
import numpy as np
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Matrix, Vector

from dis_render.core import config, importer, placement
from fixtures import STEP_931, TEMPLATE

CFG = config.load_config()


def make_mesh_object(name, verts):
    """Mesh object made of loose vertices, linked to the scene collection."""
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], [])
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def make_empty(name):
    obj = bpy.data.objects.new(name, None)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def make_camera(name, cam_type="PERSP"):
    data = bpy.data.cameras.new(name)
    data.type = cam_type
    cam = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(cam)
    return cam


def image_uv(cam, a, b, aspect):
    """Image position (0..1 from bottom left) per docs/DESIGN.md §6 (sensor fit AUTO, landscape):
    u = 0.5 + k·a − shift_x,  v = 0.5 + (k·b − shift_y)·aspect."""
    d = cam.data
    k = 1 / d.ortho_scale if d.type == "ORTHO" else d.lens / d.sensor_width
    return 0.5 + k * a - d.shift_x, 0.5 + (k * b - d.shift_y) * aspect


class TestWorldVertices(unittest.TestCase):
    def setUp(self):
        bpy.ops.wm.read_homefile(use_empty=True)
        self.parent = make_empty("parent")
        self.parent.matrix_world = Matrix.Translation((0, 0, -0.3)) @ Matrix.Scale(2.0, 4)
        self.obj = make_mesh_object("part", [(0, 0, 0), (1, 0, 0), (0, 1, 0), (0.2, -0.5, 0.7)])
        self.obj.parent = self.parent
        self.obj.matrix_basis = Matrix.Translation((1, 2, 3)) @ Matrix.Rotation(math.radians(30), 4, "Z")

    def expected(self, depsgraph):
        mw = self.obj.evaluated_get(depsgraph).matrix_world
        return np.array([mw @ v.co for v in self.obj.data.vertices])

    def test_matches_mathutils_including_parent(self):
        depsgraph = bpy.context.evaluated_depsgraph_get()
        got = placement.world_vertices(self.obj, depsgraph)
        self.assertEqual(got.shape, (4, 3))
        np.testing.assert_allclose(got, self.expected(depsgraph), atol=1e-5)

    def test_follows_parent_after_reevaluation(self):
        before = placement.world_vertices(self.obj, bpy.context.evaluated_depsgraph_get())
        self.parent.location.x += 1.0   # moving the parent moves all children …
        after = placement.world_vertices(self.obj, bpy.context.evaluated_depsgraph_get())
        np.testing.assert_allclose(after - before, [[1.0, 0.0, 0.0]] * 4, atol=1e-5)

    def test_mesh_without_vertices(self):
        empty_mesh = make_mesh_object("no_verts", [])
        got = placement.world_vertices(empty_mesh, bpy.context.evaluated_depsgraph_get())
        self.assertEqual(got.shape, (0, 3))


class TestWorldBounds(unittest.TestCase):
    def setUp(self):
        bpy.ops.wm.read_homefile(use_empty=True)

    def assertVectorAlmostEqual(self, got, expected):
        for g, e in zip(got, expected):
            self.assertAlmostEqual(g, e, places=5)

    def test_bounds_over_several_objects_skipping_empties(self):
        a = make_mesh_object("a", [(0, 0, 0), (1, 2, 3)])
        b = make_mesh_object("b", [(0, 0, 0), (0.5, 0.5, 0.5)])
        b.location = (-1, 0, -2)   # moved after creation: needs a fresh evaluation
        root = make_empty("root")

        lo, hi = placement.world_bounds([root, a, b])

        self.assertIsInstance(lo, Vector)
        self.assertIsInstance(hi, Vector)
        self.assertVectorAlmostEqual(lo, (-1, 0, -2))
        self.assertVectorAlmostEqual(hi, (1, 2, 3))

    def test_nothing_to_measure_raises(self):
        root = make_empty("root")
        for objects in ([], [root], [make_mesh_object("no_verts", [])]):
            with self.assertRaises(ValueError):
                placement.world_bounds(objects)


class TestFloorHeight(unittest.TestCase):
    def test_lowest_vertex(self):
        bpy.ops.wm.read_homefile(use_empty=True)
        floor = make_mesh_object("floor", [(0, 0, 0), (1, 0, 0.5), (0, 1, 2)])
        floor.location.z = -0.25
        self.assertAlmostEqual(placement.floor_height(floor), -0.25, places=5)

    @unittest.skipUnless(TEMPLATE.is_file(), f"template not found: {TEMPLATE}")
    def test_template_floor(self):
        bpy.ops.wm.open_mainfile(filepath=str(TEMPLATE), load_ui=False)
        cyclorama = bpy.data.objects[CFG["template"]["cyclorama"]]
        self.assertAlmostEqual(placement.floor_height(cyclorama), -0.3125, places=4)


class TestNormalize(unittest.TestCase):
    """Synthetic product: one box-shaped part (0.2 × 0.1 × 0.05 m) under a displaced root."""

    def setUp(self):
        bpy.ops.wm.read_homefile(use_empty=True)
        self.root = make_empty("root")
        self.root.location = (5, -2, 1)
        corners = [(x, y, z) for x in (0, 0.2) for y in (0, 0.1) for z in (0, 0.05)]
        part = make_mesh_object("part", corners)
        part.parent = self.root
        part.location = (0.3, 0, 0)

    def bounds(self):
        return placement.world_bounds([self.root, *self.root.children_recursive])

    def assertOnFloorCentred(self, floor_z, target_size):
        lo, hi = self.bounds()
        self.assertAlmostEqual(lo.z, floor_z, places=5)
        self.assertAlmostEqual((lo.x + hi.x) / 2, 0.0, places=5)
        self.assertAlmostEqual((lo.y + hi.y) / 2, 0.0, places=5)
        self.assertAlmostEqual(max(hi - lo), target_size, places=5)
        return hi - lo

    def test_scale_centre_floor(self):
        factor = placement.normalize(self.root, -0.3, 0.4)
        self.assertAlmostEqual(factor, 2.0, places=5)
        dims = self.assertOnFloorCentred(-0.3, 0.4)
        for got, expected in zip(dims, (0.4, 0.2, 0.1)):
            self.assertAlmostEqual(got, expected, places=5)

    def test_idempotent(self):
        placement.normalize(self.root, -0.3, 0.4)
        before = self.bounds()
        self.assertAlmostEqual(placement.normalize(self.root, -0.3, 0.4), 1.0, places=5)
        for b, a in zip(before, self.bounds()):
            for x, y in zip(b, a):
                self.assertAlmostEqual(x, y, places=5)

    def test_renormalize_after_rotation(self):
        placement.normalize(self.root, -0.3, 0.4)
        # turn button (D14): rotate via matrix_world – the importer's root is in QUATERNION mode
        self.root.matrix_world = Matrix.Rotation(math.radians(90), 4, "X") @ self.root.matrix_world
        placement.normalize(self.root, -0.3, 0.4)
        dims = self.assertOnFloorCentred(-0.3, 0.4)
        for got, expected in zip(dims, (0.4, 0.1, 0.2)):   # Y and Z swapped
            self.assertAlmostEqual(got, expected, places=5)


@unittest.skipUnless(TEMPLATE.is_file() and STEP_931.is_file(), "template or 931 STEP not found")
class TestNormalizeTemplate(unittest.TestCase):
    def test_931_on_template_floor(self):
        bpy.ops.wm.open_mainfile(filepath=str(TEMPLATE), load_ui=False)
        objekt = bpy.data.collections[CFG["template"]["product_collection"]]
        res = importer.import_step(STEP_931, CFG["importer"], collection=objekt)
        floor_z = placement.floor_height(bpy.data.objects[CFG["template"]["cyclorama"]])

        factor = placement.normalize(res.root, floor_z, CFG["framing"]["target_size"])

        self.assertAlmostEqual(factor, 4.3229, places=3)
        lo, hi = placement.world_bounds(res.meshes)
        self.assertAlmostEqual(lo.z, -0.3125, places=4)
        for got, expected in zip(hi - lo, (0.3415, 0.4, 0.3756)):
            self.assertAlmostEqual(got, expected, places=3)


class TestImagePlaneCoords(unittest.TestCase):
    def setUp(self):
        bpy.ops.wm.read_homefile(use_empty=True)
        self.scene = bpy.context.scene
        self.scene.render.resolution_x, self.scene.render.resolution_y = 4000, 2250
        self.points = np.array([(1.0, 2.0, -4.0), (-0.5, 0.25, -2.0)])

    def coords(self, cam, points):
        return placement.image_plane_coords(cam, points, bpy.context.evaluated_depsgraph_get())

    def test_perspective_divides_by_depth(self):
        a, b = self.coords(make_camera("cam"), self.points)   # at origin, looking along -Z
        np.testing.assert_allclose(a, [0.25, -0.25])
        np.testing.assert_allclose(b, [0.5, 0.125])

    def test_orthographic_ignores_depth(self):
        a, b = self.coords(make_camera("cam", "ORTHO"), self.points)
        np.testing.assert_allclose(a, [1.0, -0.5])
        np.testing.assert_allclose(b, [2.0, 0.25])

    def test_formula_matches_blender_projection_with_track_to(self):
        target = make_empty("target")
        target.location = (0.1, 0.2, 0.05)
        points = np.random.default_rng(1).uniform(-0.3, 0.3, (50, 3))
        for cam_type in ("PERSP", "ORTHO"):
            with self.subTest(cam_type):
                cam = make_camera(cam_type, cam_type)
                cam.location = (2.0, -3.0, 1.0)
                con = cam.constraints.new("TRACK_TO")
                con.target = target
                con.track_axis, con.up_axis = "TRACK_NEGATIVE_Z", "UP_Y"
                cam.data.lens, cam.data.ortho_scale = 95.0, 1.3
                cam.data.shift_x, cam.data.shift_y = 0.03, -0.05

                a, b = self.coords(cam, points)

                u, v = image_uv(cam, a, b, 4000 / 2250)
                expected = np.array([world_to_camera_view(self.scene, cam, Vector(p))[:2] for p in points])
                np.testing.assert_allclose(np.column_stack([u, v]), expected, atol=1e-5)


class TestWorldPoints(unittest.TestCase):
    def test_all_vertices_of_all_meshes(self):
        bpy.ops.wm.read_homefile(use_empty=True)
        a = make_mesh_object("a", [(0, 0, 0), (1, 0, 0)])
        b = make_mesh_object("b", [(0, 0, 1), (0, 1, 1), (1, 1, 1)])
        b.location.z = 2
        points = placement.world_points([make_empty("root"), a, b])
        self.assertEqual(points.shape, (5, 3))
        np.testing.assert_allclose(sorted(points[:, 2]), [0, 0, 3, 3, 3], atol=1e-6)


class TestTargetHeight(unittest.TestCase):
    def test_defaults_table(self):
        # 50 % up to slenderness 1.5, 80 % from 3.0, linear in between (CLAUDE.md core rule)
        for slenderness, expected in ((0.5, 0.5), (1.5, 0.5), (2.25, 0.65), (3.0, 0.8), (5.0, 0.8)):
            self.assertAlmostEqual(placement.target_height(slenderness, CFG["framing"]), expected)

    def test_uses_given_thresholds(self):
        framing = {"slenderness_low": 1.0, "slenderness_high": 2.0, "height_min": 0.4, "height_max": 0.6}
        self.assertAlmostEqual(placement.target_height(1.5, framing), 0.5)
        self.assertIsInstance(placement.target_height(1.5, framing), float)


class TestSetZoom(unittest.TestCase):
    def test_perspective_and_orthographic(self):
        bpy.ops.wm.read_homefile(use_empty=True)
        persp = make_camera("persp")
        persp.data.sensor_width = 36.0
        placement._set_zoom(persp, 2.5)
        self.assertAlmostEqual(persp.data.lens, 90.0, places=4)
        ortho = make_camera("ortho", "ORTHO")
        placement._set_zoom(ortho, 2.0)
        self.assertAlmostEqual(ortho.data.ortho_scale, 0.5, places=6)


class TestFrameCamera(unittest.TestCase):
    """frame_camera only needs camera data and the (a, b) coordinates – no real scene."""

    ASPECT = 4000 / 2250

    def setUp(self):
        bpy.ops.wm.read_homefile(use_empty=True)
        self.a = np.array([-0.02, 0.03, 0.01, 0.0])     # off-centre on purpose
        self.b = np.array([-0.05, 0.04, 0.0, 0.02])

    def frame(self, cam, width_max):
        placement.frame_camera(cam, self.a, self.b, height=0.5, width_max=width_max,
                               bottom=0.09, aspect=self.ASPECT)
        u, v = image_uv(cam, self.a, self.b, self.ASPECT)
        return u, v

    def test_height_bottom_centre(self):
        for cam_type in ("PERSP", "ORTHO"):
            with self.subTest(cam_type):
                u, v = self.frame(make_camera(cam_type, cam_type), width_max=0.6)
                self.assertAlmostEqual(v.min(), 0.09, places=6)          # lowest point at 9 %
                self.assertAlmostEqual(np.ptp(v), 0.5, places=6)         # 50 % high
                self.assertAlmostEqual(u.min(), 1 - u.max(), places=6)   # centred
                self.assertLessEqual(np.ptp(u), 0.6 + 1e-9)

    def test_width_limit_wins(self):
        # at 50 % height this product would be 15.6 % wide → a 10 % limit must win
        u, v = self.frame(make_camera("cam"), width_max=0.1)
        self.assertAlmostEqual(np.ptp(u), 0.1, places=6)                 # held at width_max …
        self.assertLess(np.ptp(v), 0.5)                                  # … so lower than 50 %
        self.assertAlmostEqual(v.min(), 0.09, places=6)
        self.assertAlmostEqual(u.min(), 1 - u.max(), places=6)

    def test_only_optics_change(self):
        cam = make_camera("cam")
        cam.location = (1, -3, 0.5)
        before = cam.matrix_world.copy()
        self.frame(cam, width_max=0.6)
        self.assertEqual(cam.matrix_world, before)


class TestFrameCameraReturn(unittest.TestCase):
    """The returned (width, height) shares match what the product really gets."""

    ASPECT = TestFrameCamera.ASPECT

    def setUp(self):
        TestFrameCamera.setUp(self)   # same scene and (a, b) – without re-running its tests

    def test_returns_shares(self):
        for width_max in (0.6, 0.1):   # height-limited and width-limited
            with self.subTest(width_max=width_max):
                cam = make_camera("cam")
                shares = placement.frame_camera(cam, self.a, self.b, 0.5, width_max, 0.09, self.ASPECT)
                u, v = image_uv(cam, self.a, self.b, self.ASPECT)
                self.assertIsInstance(shares[0], float)
                np.testing.assert_allclose(shares, (np.ptp(u), np.ptp(v)), atol=1e-9)


class TestFrameTopView(unittest.TestCase):
    ASPECT = 4000 / 2250

    def setUp(self):
        bpy.ops.wm.read_homefile(use_empty=True)
        self.cam = make_camera("top", "ORTHO")
        self.a = np.array([0.05, 0.25, 0.1])    # 0.2 m wide, off-centre
        self.b = np.array([-0.3, -0.25, -0.2])  # 0.1 m deep, off-centre

    def frame(self, width, width_max=0.6, height_max=0.8):
        shares = placement.frame_top_view(self.cam, self.a, self.b, width, width_max,
                                          height_max, self.ASPECT)
        u, v = image_uv(self.cam, self.a, self.b, self.ASPECT)
        self.assertAlmostEqual(u.min(), 1 - u.max(), places=6)   # centred horizontally
        self.assertAlmostEqual(v.min(), 1 - v.max(), places=6)   # centred vertically
        np.testing.assert_allclose(shares, (np.ptp(u), np.ptp(v)), atol=1e-9)
        return shares

    def test_same_width_as_requested(self):
        width, height = self.frame(width=0.3)
        self.assertAlmostEqual(width, 0.3, places=6)
        self.assertAlmostEqual(height, 0.3 / 0.2 * 0.1 * self.ASPECT, places=6)

    def test_width_capped(self):
        width, _ = self.frame(width=0.9, width_max=0.6)
        self.assertAlmostEqual(width, 0.6, places=6)

    def test_height_capped(self):
        _, height = self.frame(width=0.6, height_max=0.2)
        self.assertAlmostEqual(height, 0.2, places=6)


class TestFrameAllChecks(unittest.TestCase):
    def test_portrait_image_refused(self):
        bpy.ops.wm.read_homefile(use_empty=True)
        scene = bpy.context.scene
        scene.render.resolution_x, scene.render.resolution_y = 1000, 2000
        with self.assertRaises(ValueError):
            placement.frame_all(make_empty("root"), scene, CFG["cameras"], CFG["framing"])


@unittest.skipUnless(TEMPLATE.is_file() and STEP_931.is_file(), "template or 931 STEP not found")
class TestFrameAllTemplate(unittest.TestCase):
    """931 in the real template: every enabled camera follows the framing rules (DESIGN §6)."""

    def setUp(self):
        bpy.ops.wm.open_mainfile(filepath=str(TEMPLATE), load_ui=False)
        self.scene = bpy.context.scene
        self.aspect = self.scene.render.resolution_x / self.scene.render.resolution_y
        objekt = bpy.data.collections[CFG["template"]["product_collection"]]
        self.res = importer.import_step(STEP_931, CFG["importer"], collection=objekt)
        floor_z = placement.floor_height(bpy.data.objects[CFG["template"]["cyclorama"]])
        placement.normalize(self.res.root, floor_z, CFG["framing"]["target_size"])

    def image(self, cam):
        depsgraph = bpy.context.evaluated_depsgraph_get()
        points = placement.world_points(self.res.meshes)
        a, b = placement.image_plane_coords(cam, points, depsgraph)
        return image_uv(cam, a, b, self.aspect)

    def test_rules_for_every_camera(self):
        fr = CFG["framing"]
        back = self.scene.objects["Rückkamera"].data
        back_before = (back.lens, back.shift_x, back.shift_y)

        shares = placement.frame_all(self.res.root, self.scene, CFG["cameras"], fr)

        enabled = [c for c in CFG["cameras"] if c["enabled"]]
        self.assertEqual(set(shares), {c["object"] for c in enabled})
        self.assertEqual(back_before, (back.lens, back.shift_x, back.shift_y))   # disabled: untouched
        reference_width = shares[fr["reference_camera"]][0]
        for cam_cfg in enabled:
            with self.subTest(cam_cfg["suffix"]):
                cam = self.scene.objects[cam_cfg["object"]]
                u, v = self.image(cam)
                np.testing.assert_allclose(shares[cam.name], (np.ptp(u), np.ptp(v)), atol=1e-6)
                self.assertAlmostEqual(u.min(), 1 - u.max(), places=5)        # centred horizontally
                if cam_cfg.get("top_view"):
                    self.assertAlmostEqual(v.min(), 1 - v.max(), places=5)    # centred vertically
                    self.assertAlmostEqual(np.ptp(u), reference_width * fr["top_view_scale"], places=5)
                else:
                    self.assertAlmostEqual(v.min(), fr["bottom"], places=5)
                    self.assertAlmostEqual(np.ptp(v), 0.5, places=5)          # 931 is compact → 50 %

    def test_sensor_fit_other_than_auto_refused(self):
        self.scene.objects["Seitenkamera"].data.sensor_fit = "VERTICAL"
        with self.assertRaises(ValueError):
            placement.frame_all(self.res.root, self.scene, CFG["cameras"], CFG["framing"])
