import os
import re
import tempfile
import unittest
from pathlib import Path

from dis_render.core import config
from fixtures import TEMPLATE


class TestDefaults(unittest.TestCase):
    def setUp(self):
        self.cfg = config.load_config()

    def test_cameras(self):
        cams = self.cfg["cameras"]
        suffixes = [c["suffix"] for c in cams]
        self.assertEqual(len(suffixes), len(set(suffixes)))
        enabled = [c["suffix"] for c in cams if c["enabled"]]
        self.assertEqual(
            enabled,
            ["Front", "Front_Left", "Front_Right", "Front_Top", "ISO_Left", "ISO_Right", "Top", "Side"],
        )
        self.assertEqual([c["suffix"] for c in cams if c.get("top_view")], ["Top"])

    def test_spot_follows_only_the_side_shifted_front_cameras(self):
        """Nathan, 04.12.2026: only for these two he moved the background spot (DESIGN §10)."""
        self.assertEqual([c["suffix"] for c in self.cfg["cameras"] if c.get("spot_follows")],
                         ["Front_Left", "Front_Right"])

    def test_backgrounds(self):
        bgs = self.cfg["backgrounds"]
        # a list, not a dict: every [[backgrounds]] block adds an entry, duplicates must show up
        self.assertEqual([(b["name"], b["index"]) for b in bgs],
                         [("Grey", 0), ("Bright", 2), ("Blue", 3), ("Transparent", 4),
                          ("Transparent_Shadow", 0)])

    def test_background_exposure(self):
        """Replaces Nathan's Photoshop step (DESIGN §10)."""
        by_name = {b["name"]: b for b in self.cfg["backgrounds"]}
        self.assertAlmostEqual(by_name["Grey"]["post_exposure"], 1.70)
        self.assertAlmostEqual(by_name["Blue"]["post_exposure"], 1.65)
        self.assertNotIn("post_exposure", by_name["Bright"])
        self.assertAlmostEqual(by_name["Transparent"]["auto_exposure"], 0.54)

    def test_highlight_knee(self):
        """Highlights roll off like in Photoshop instead of clipping (DESIGN §10, 04.12.2026)."""
        by_name = {b["name"]: b for b in self.cfg["backgrounds"]}
        self.assertAlmostEqual(by_name["Grey"]["highlight_knee"], 0.62)
        self.assertAlmostEqual(by_name["Blue"]["highlight_knee"], 0.62)
        for b in self.cfg["backgrounds"]:                    # a knee only makes sense with post exposure
            if "highlight_knee" in b:
                self.assertIn("post_exposure", b, b["name"])
                self.assertTrue(0.0 < b["highlight_knee"] <= 1.0, b["name"])

    def test_overwrite_existing_by_default(self):
        """Nathan, 27.11.2026: re-rendering replaces existing images unless told otherwise."""
        self.assertIs(self.cfg["render"]["overwrite_existing"], True)

    def test_persistent_data_by_default(self):
        """Nathan, 11.12.2026: also for the final render and the batch (faster, same images,
        DESIGN §10)."""
        self.assertIs(self.cfg["render"]["persistent_data"], True)

    def test_output_formats(self):
        """Nathan, 18.12.2026: 16:9 (template, no suffix) and 1:1; landscape or square only
        (framing), names and suffixes unique."""
        formats = self.cfg["output"]["formats"]
        self.assertEqual([(f["name"], f["suffix"]) for f in formats[:2]],
                         [("16:9", ""), ("1:1", "_1x1")])
        self.assertTrue(all(f["ratio"][0] >= f["ratio"][1] for f in formats))
        for key in ("name", "suffix"):
            self.assertEqual(len({f[key] for f in formats}), len(formats))
        self.assertIn("{format}", self.cfg["naming"]["render_file"])
        self.assertEqual(self.cfg["naming"]["sidecar_file"].format(article="a", revision="b"),
                         "a_b.json")
        self.assertLess(self.cfg["output"]["long_edge_min"], 4000)

    def test_turntable(self):
        """Nathan, 22.12.2026: one background per project, camera per project, forwards and
        backwards as before, one full and one small video. 1080 px and 60 fps as before."""
        t = self.cfg["turntable"]
        self.assertEqual((t["frames"], t["fps"], t["short_edge"]), (300, 60, 1080))
        self.assertIn(t["camera"], [c["suffix"] for c in self.cfg["cameras"] if c["enabled"]])
        self.assertEqual(t["format"], "16:9")                                  # Nathan, 22.12.2026
        self.assertIn(t["format"], [f["name"] for f in self.cfg["output"]["formats"]])
        self.assertIn(t["background"], t["backgrounds"])
        self.assertLess(set(t["backgrounds"]), {b["name"] for b in self.cfg["backgrounds"]})
        self.assertNotIn("Transparent", t["backgrounds"])                      # a video has no alpha
        self.assertEqual([(v["suffix"], v["fps"]) for v in t["videos"]], [("", 60), ("_compressed", 30)])
        for video in t["videos"]:
            self.assertEqual(t["fps"] % video["fps"], 0)                       # leaves out whole images
        ids = {"article": "922-S7-09-00003", "revision": "B-01", "background": "Bright",
               "camera": "Front_Top", "format": "_1x1"}
        naming = self.cfg["naming"]
        self.assertEqual(naming["turntable_file"].format(video="_compressed", **ids),
                         "922-S7-09-00003_B-01_Bright_Front_Top_Rotation_1x1_compressed.mp4")
        self.assertEqual(naming["sequence_folder"].format(**ids), "Bright_Front_Top_1x1")
        self.assertEqual(naming["sequence_file"].format(image=7), "0007.png")

    def test_cut(self):
        """Nathan, 21.12.2026: sides seen from the front camera, each with an enabled
        camera; cut views in their own folder with "_Cut" before the format suffix."""
        cut = self.cfg["cut"]
        cameras = {c["suffix"] for c in self.cfg["cameras"] if c["enabled"]}
        for side in cut["sides"]:
            with self.subTest(side=side["name"]):
                self.assertIn(side["camera"], cameras)
                self.assertEqual(len(side["axis"]), 2)
        self.assertEqual(self.cfg["naming"]["cut_file"].format(
            article="a", revision="b", background="Grey", camera="ISO_Left", format="_1x1"),
            "a_b_Grey_ISO_Left_Cut_1x1.png")
        self.assertEqual(cut["folder"], "Cut")
        self.assertGreater(cut["offset"], 0)
        self.assertEqual(cut["solvers"][0], ["EXACT", False])                  # Blender's default first
        for solver, hole_tolerant in cut["solvers"]:
            self.assertIn(solver, ("EXACT", "MANIFOLD", "FLOAT"))
            self.assertIsInstance(hole_tolerant, bool)

    def test_examples_fit_their_patterns(self):
        """The examples in the error messages must be valid input themselves."""
        naming = self.cfg["naming"]
        for key in ("article", "revision", "short_name"):
            with self.subTest(key=key):
                self.assertRegex(naming[f"{key}_example"], naming[f"{key}_pattern"])
        self.assertGreaterEqual(self.cfg["output"]["long_edge_max"], 4000)

    def test_patterns(self):
        n = self.cfg["naming"]
        for ok in ("931-S7-09-00026", "922-S7-10-00001"):
            self.assertRegex(ok, n["article_pattern"])
        for bad in ("931-S7-9-00026", "931-S7-09-00026_B-01", "S7-09-00026"):
            self.assertIsNone(re.match(n["article_pattern"], bad), bad)
        self.assertRegex("B-01", n["revision_pattern"])
        self.assertIsNone(re.match(n["revision_pattern"], "UE"))
        self.assertEqual(re.match(n["category_folder_pattern"], "931_Faraday_Cups").group(1), "931")

    def test_file_names(self):
        n = self.cfg["naming"]
        ids = {"article": "922-S7-09-00003", "revision": "B-01"}
        self.assertEqual(
            n["render_file"].format(**ids, background="Blue", camera="Front", format=""),
            "922-S7-09-00003_B-01_Blue_Front.png",
        )
        self.assertEqual(
            n["project_folder"].format(article="931-S7-09-00026", revision="B-01", short_name="FaradayCup_30mm"),
            "931-S7-09-00026_B-01_FaradayCup_30mm",
        )
        self.assertEqual(n["blend_file"].format(**ids), "922-S7-09-00003_B-01.blend")
        self.assertEqual(n["contact_sheet_file"].format(**ids), "922-S7-09-00003_B-01_Contact_Sheet.png")

    def test_contact_sheet_settings(self):
        """Nathan, 04.12.2026: the contact sheet uses Grey (looks like the delivered images)."""
        r = self.cfg["render"]
        self.assertEqual(r["preview_background"], "Grey")
        self.assertIn(r["preview_background"], [b["name"] for b in self.cfg["backgrounds"]])
        self.assertTrue(1 <= r["preview_resolution_percent"] <= 100)
        self.assertGreater(r["preview_samples"], 0)

    def test_catalog(self):
        """Paths per machine (original, then copy); columns by header text (DESIGN §9)."""
        self.assertEqual(self.cfg["paths"]["catalog"], [])
        c = self.cfg["catalog"]
        self.assertEqual((c["sheet"], c["header_rows"], c["relevant_value"]), ("Tabelle1", 2, "yes"))
        self.assertEqual(set(c["columns"]), {"category", "article", "revision", "description", "relevant"})
        self.assertEqual(c["columns"]["description"], "Discription")                 # sic

    def test_material_fallback(self):
        """Nathan, 04.12.2026: parts without colour and rule get Stainless Steel.001 (+ check)."""
        m = self.cfg["materials"]
        self.assertEqual(m["fallback"], "Stainless Steel.001")
        self.assertIn(m["fallback"], m["presets"])


class TestOverrides(unittest.TestCase):
    def test_merge_tables_replace_lists(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "override.toml"
            path.write_text(
                '[framing]\nbottom = 0.1\n[materials]\npresets = ["Copper"]\n', encoding="utf-8"
            )
            cfg = config.load_config(path)
        self.assertEqual(cfg["framing"]["bottom"], 0.1)
        self.assertEqual(cfg["framing"]["target_size"], 0.4)  # untouched key kept
        self.assertEqual(cfg["materials"]["presets"], ["Copper"])

    def test_env_var(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "env.toml"
            path.write_text('[paths]\ncatalog = ["X:/catalog.xlsx"]\n', encoding="utf-8")
            old = os.environ.get(config.ENV_VAR)
            os.environ[config.ENV_VAR] = str(path)
            try:
                cfg = config.load_config()
            finally:
                if old is None:
                    del os.environ[config.ENV_VAR]
                else:
                    os.environ[config.ENV_VAR] = old
        self.assertEqual(cfg["paths"]["catalog"], ["X:/catalog.xlsx"])


@unittest.skipUnless(TEMPLATE.is_file(), f"template not found: {TEMPLATE}")
class TestTemplateMatchesConfig(unittest.TestCase):
    """Names in defaults.toml must exist in STUDIO_DIS.blend (read without opening it)."""

    def test_names_exist(self):
        import bpy

        cfg = config.load_config()
        with bpy.data.libraries.load(str(TEMPLATE)) as (data_from, _):
            objects = set(data_from.objects)
            collections = set(data_from.collections)
        t = cfg["template"]
        for name in [c["object"] for c in cfg["cameras"]] + [t["cyclorama"], t["camera_target"],
                                                             t["background_spot_target"]]:
            self.assertIn(name, objects)
        self.assertIn(t["product_collection"], collections)

    def test_reference_camera_is_an_enabled_camera(self):
        cfg = config.load_config()
        enabled = [c["object"] for c in cfg["cameras"] if c["enabled"] and not c.get("top_view")]
        self.assertIn(cfg["framing"]["reference_camera"], enabled)


class TestPackagePath(unittest.TestCase):
    def test_relative_is_inside_the_add_on_folder(self):
        path = config.package_path("assets/x.blend")
        self.assertEqual(path, config.PACKAGE_DIR / "assets" / "x.blend")
        self.assertEqual(config.PACKAGE_DIR.name, "dis_render")

    def test_absolute_stays(self):
        self.assertEqual(config.package_path("D:/somewhere/lib.blend"), Path("D:/somewhere/lib.blend"))

    def test_default_template_exists(self):
        """Shipped with the extension (D17); without it every template test would be skipped."""
        self.assertTrue(config.package_path(config.load_config()["paths"]["template"]).is_file())

    def test_default_material_library_exists(self):
        self.assertTrue(config.package_path(config.load_config()["paths"]["material_library"]).is_file())
