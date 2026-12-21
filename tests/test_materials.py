import collections
import colorsys
import os
import re
import tempfile
import unittest

import bpy

from dis_render.core import config, importer, materials
from fixtures import STEP_922, STEP_931, STEP_NO_COLOURS

CFG = config.load_config()
FALLBACK = CFG["materials"]["fallback"]
WHITE = (0.973, 0.965, 1.0)                 # "Split Bush top" in 943-00012: rule "white"


class TestPartName(unittest.TestCase):
    def setUp(self):
        bpy.ops.wm.read_homefile(use_empty=True)
        self.obj = bpy.data.objects.new("ISO 4762 - M4 x 20.001.002", None)

    def test_strips_blender_suffixes(self):
        self.assertEqual(materials.part_name(self.obj), "ISO 4762 - M4 x 20")

    def test_prefers_step_node_path(self):
        self.obj["step_node_path"] = "from STEP"
        self.assertEqual(materials.part_name(self.obj), "from STEP")

    def test_keeps_dots_inside_the_name(self):
        obj = bpy.data.objects.new("Contact_1.6 mm", None)
        self.assertEqual(materials.part_name(obj), "Contact_1.6 mm")


class TestBaseColor(unittest.TestCase):
    def setUp(self):
        bpy.ops.wm.read_homefile(use_empty=True)

    def test_principled_base_color(self):
        mat = bpy.data.materials.new("red")
        node = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
        node.inputs["Base Color"].default_value = (0.7, 0.2, 0.1, 1.0)
        color = materials.base_color(mat)
        self.assertEqual(len(color), 3)
        for got, expected in zip(color, (0.7, 0.2, 0.1)):
            self.assertAlmostEqual(got, expected, places=6)

    def test_none_without_material_or_principled(self):
        self.assertIsNone(materials.base_color(None))
        mat = bpy.data.materials.new("empty")
        mat.node_tree.nodes.clear()
        self.assertIsNone(materials.base_color(mat))

    @unittest.skipUnless(STEP_931.is_file(), f"STEP not found: {STEP_931}")
    def test_imported_step_colours(self):
        res = importer.import_step(STEP_931, CFG["importer"])
        by_name = {materials.part_name(o): o for o in res.meshes}
        cup = by_name["931-S7-01-00071 - Cup"]
        for got, expected in zip(materials.base_color(cup.material_slots[0].material),
                                 (0.672, 0.184, 0.112)):   # copper red from SolidWorks
            self.assertAlmostEqual(got, expected, places=3)


class TestLoadRules(unittest.TestCase):
    def setUp(self):
        self.rules = materials.load_rules(CFG["materials"])

    def test_defaults_in_file_order(self):
        self.assertEqual([r.id for r in self.rules], [
            "copper-name", "copper-colour", "copper-dark-colour", "standard-part",
            "own-part-or-insulator", "solidworks-default-colour", "white", "grey"])

    def test_targets_are_presets_or_keywords(self):
        allowed = set(CFG["materials"]["presets"]) | {"keep", "uncertain"}
        for rule in self.rules:
            self.assertIn(rule.material, allowed, rule.id)

    def test_converted_types(self):
        by_id = {r.id: r for r in self.rules}
        self.assertTrue(by_id["standard-part"].name.search("ISO 4762 - M4 x 20"))
        self.assertEqual(by_id["copper-colour"].hue, (345, 20))
        self.assertEqual(by_id["solidworks-default-colour"].rgb, (0.591, 0.638, 0.855))

    def test_name_patterns(self):
        by_id = {r.id: r for r in self.rules}
        cases = {   # part name → ids of the name rules that must hit (DESIGN §7)
            "523-132-NUT-SMA-GLD": ["standard-part"],
            "Contact_1.6": ["standard-part"],
            "small part": [],                      # "SMA" only with letter boundaries
            "Cup": [],                             # "Cu" only as a whole word
            "ISO 4762 - M6 x 12 - Cu": ["copper-name", "standard-part"],
            "922-S7-01-00002 - Insulator, Deflector": ["own-part-or-insulator"],
            "Insulating bush": ["own-part-or-insulator"],
        }
        for name, expected in cases.items():
            hits = [r.id for r in self.rules if r.name and r.name.search(name)]
            self.assertEqual(hits, expected, name)


class TestRuleFromConfig(unittest.TestCase):
    def test_unknown_key_is_reported_with_rule_id(self):
        with self.assertRaises(ValueError) as ctx:
            materials.Rule.from_config({"id": "typo", "material": "Copper", "saturaton": [0, 1]})
        message = str(ctx.exception)
        self.assertIn("„typo“", message)
        self.assertIn("saturaton", message)
        self.assertNotIn("  ", message)            # readable: no indentation inside the text

    def test_invalid_pattern_is_reported_with_rule_id(self):
        with self.assertRaises(ValueError) as ctx:
            materials.Rule.from_config({"id": "broken", "material": "Copper", "name": "(unclosed"})
        message = str(ctx.exception)
        self.assertIn("„broken“", message)
        self.assertIsInstance(ctx.exception.__cause__, re.error)
        self.assertEqual(message, message.strip())  # no trailing blanks

    def test_entry_left_unchanged(self):
        entry = {"id": "z", "material": "Copper", "hue": [345, 20], "name": "Cu"}
        materials.Rule.from_config(entry)
        self.assertEqual(entry, {"id": "z", "material": "Copper", "hue": [345, 20], "name": "Cu"})


class TestHueWithin(unittest.TestCase):
    def test_normal_range(self):
        self.assertTrue(materials._hue_within(100, (90, 120)))
        self.assertTrue(materials._hue_within(90, (90, 120)))     # bounds included
        self.assertFalse(materials._hue_within(121, (90, 120)))

    def test_range_across_zero(self):
        for hue in (345, 359.9, 0, 10, 20):
            self.assertTrue(materials._hue_within(hue, (345, 20)), hue)
        for hue in (21, 180, 344):
            self.assertFalse(materials._hue_within(hue, (345, 20)), hue)


class TestRuleMatches(unittest.TestCase):
    rule = staticmethod(materials.Rule.from_config)
    COPPER = (0.672, 0.184, 0.112)

    def test_name_only(self):
        r = self.rule({"id": "n", "material": "Copper", "name": "(?i)gasket"})
        self.assertTrue(r.matches("Copper Gasket", None))          # colour irrelevant
        self.assertFalse(r.matches("Flange", self.COPPER))

    def test_colour_rule_needs_a_colour(self):
        r = self.rule({"id": "c", "material": "Copper", "saturation": [0.5, 1.0]})
        self.assertFalse(r.matches("anything", None))
        self.assertTrue(r.matches("anything", self.COPPER))

    def test_rgb_tolerance(self):
        r = self.rule({"id": "sw", "material": "x", "rgb": [0.591, 0.638, 0.855], "tolerance": 0.02})
        self.assertTrue(r.matches("", (0.60, 0.63, 0.86)))
        self.assertFalse(r.matches("", (0.62, 0.638, 0.855)))      # red off by 0.029

    def test_all_criteria_must_hold(self):
        r = self.rule({"id": "both", "material": "x", "name": "Cup", "hue": [345, 20]})
        self.assertTrue(r.matches("Cup", self.COPPER))
        self.assertFalse(r.matches("Cup", (0.2, 0.2, 0.8)))       # blue
        self.assertFalse(r.matches("Base", self.COPPER))

    def test_rule_without_criteria_catches_all(self):
        self.assertTrue(self.rule({"id": "all", "material": "keep"}).matches("x", None))

    def test_reference_colours_with_default_rules(self):
        """Reference colours of DESIGN §7 (HSV) → first matching default rule."""
        rules = materials.load_rules(CFG["materials"])
        cases = {(8, .83, .67): "copper-colour", (3, .63, .25): "copper-dark-colour",
                 (29, .22, 1.0): "white", (254, .04, 1.0): "white",
                 (31, .19, .38): "grey", (203, .07, .85): "grey",
                 (229, .31, .85): "solidworks-default-colour"}
        for (h, s, v), expected in cases.items():
            rgb = colorsys.hsv_to_rgb(h / 360, s, v)
            first = next(r.id for r in rules if r.matches("unknown part", rgb))
            self.assertEqual(first, expected, (h, s, v))


def make_part(name, colors):
    """Mesh object with one material slot per colour (None = empty slot)."""
    mesh = bpy.data.meshes.new(name)
    for i, rgb in enumerate(colors):
        mat = None
        if rgb is not None:
            mat = bpy.data.materials.new(f"{name}_{i}")
            node = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
            node.inputs["Base Color"].default_value = (*rgb, 1.0)
        mesh.materials.append(mat)
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    return obj


class TestPropose(unittest.TestCase):
    def setUp(self):
        bpy.ops.wm.read_homefile(use_empty=True)
        self.rules = materials.load_rules(CFG["materials"])

    def test_one_proposal_per_slot_empties_skipped(self):
        part = make_part("Bracket", [(0.672, 0.184, 0.112), None, (0.1, 0.2, 0.9)])
        empty = bpy.data.objects.new("root", None)
        props = materials.propose([empty, part], self.rules)
        self.assertEqual([p.slot for p in props], [0, 1, 2])
        copper, no_material, blue = props
        self.assertEqual((copper.material, copper.rule), ("Copper", "copper-colour"))
        self.assertIs(copper.original, part.material_slots[0].material)
        self.assertEqual((no_material.material, no_material.rule), (None, None))   # empty slot
        self.assertEqual((blue.material, blue.rule, blue.uncertain), (None, None, False))

    def test_uncertain_keeps_original(self):
        p = materials.propose([make_part("Ceramic Disc", [(1.0, 0.95, 0.9)])], self.rules)[0]
        self.assertEqual((p.material, p.rule, p.uncertain), (None, "white", True))

    def test_part_name_without_suffix(self):
        obj = make_part("ISO 4762 - M4 x 20.003", [(0.5, 0.5, 0.5)])
        p = materials.propose([obj], self.rules)[0]
        self.assertEqual((p.part, p.material, p.rule), ("ISO 4762 - M4 x 20", "Stainless Steel", "standard-part"))

    def test_keep_rule(self):
        rules = [materials.Rule.from_config({"id": "k", "material": "keep", "name": "Gasket"})]
        p = materials.propose([make_part("Gasket", [(0.5, 0.5, 0.5)])], rules)[0]
        self.assertEqual((p.material, p.rule, p.uncertain), (None, "k", False))

    def test_part_without_material_uses_the_name_rules(self):
        """STEP files without colours (931-00009, 933-00016): parts have no slot at all."""
        p, = materials.propose([make_part("ISO 4762 - M4 x 20", [])], self.rules, FALLBACK)
        self.assertEqual((p.slot, p.original, p.material, p.rule, p.uncertain),
                         (0, None, "Stainless Steel", "standard-part", False))

    def test_nothing_to_keep_gets_the_fallback_and_is_checked(self):
        """Nathan, 04.12.2026: provisional Stainless Steel.001, but on the check list."""
        for obj in (make_part("Magnet NE1000", []), make_part("Bracket", [None])):
            p, = materials.propose([obj], self.rules, FALLBACK)
            self.assertEqual((p.material, p.rule, p.uncertain), (FALLBACK, None, True), obj.name)

    def test_without_fallback_nothing_is_assigned(self):
        p, = materials.propose([make_part("Magnet NE1000", [])], self.rules)
        self.assertEqual((p.material, p.uncertain), (None, True))


@unittest.skipUnless(STEP_931.is_file() and STEP_922.is_file(), "example STEP files not found")
class TestProposeExamples(unittest.TestCase):
    """Same result as tools/rule_prototype.py (122 of 128 of Nathan's replaced slots, DESIGN §7)."""

    def counts(self, step):
        bpy.ops.wm.read_homefile(use_empty=True)
        res = importer.import_step(step, CFG["importer"])
        props = materials.propose(res.objects, materials.load_rules(CFG["materials"]))
        return collections.Counter(p.material for p in props)

    def test_931(self):
        self.assertEqual(self.counts(STEP_931), {"Stainless Steel": 22, "Stainless Steel.001": 10,
                                                 "Copper": 5, "Copper Dark": 1})

    def test_922(self):
        self.assertEqual(self.counts(STEP_922), {"Stainless Steel": 129, "Stainless Steel.001": 15,
                                                 "Copper": 4})


class TestApply(unittest.TestCase):
    def setUp(self):
        bpy.ops.wm.read_homefile(use_empty=True)
        self.library = {name: bpy.data.materials.new(name) for name in CFG["materials"]["presets"]}
        self.part = make_part("ISO 4762 - M4 x 20", [(0.5, 0.5, 0.5), (0.1, 0.2, 0.9)])
        rules = [materials.Rule.from_config({"id": "s", "material": "Stainless Steel",
                                             "saturation": [0, 0.25]})]
        self.props = materials.propose([self.part], rules)       # grey → steel, blue → keep
        self.originals = [s.material for s in self.part.material_slots]

    def test_assigns_presets_and_keeps_the_rest(self):
        self.assertEqual(materials.apply(self.props, self.library), 1)
        slots = self.part.material_slots
        self.assertIs(slots[0].material, self.library["Stainless Steel"])
        self.assertIs(slots[1].material, self.originals[1])         # kept

    def test_replaced_original_survives_save_and_reload(self):
        materials.apply(self.props, self.library)
        self.assertTrue(self.originals[0].use_fake_user)
        self.assertFalse(self.originals[1].use_fake_user)            # untouched slot
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "apply.blend")
            bpy.ops.wm.save_as_mainfile(filepath=path)
            name = self.originals[0].name
            bpy.ops.wm.open_mainfile(filepath=path)
            self.assertIn(name, bpy.data.materials)

    def test_missing_preset_changes_nothing(self):
        with self.assertRaises(ValueError) as ctx:
            materials.apply(self.props, {"Copper": self.library["Copper"]})
        self.assertIn("Stainless Steel", str(ctx.exception))
        self.assertEqual([s.material for s in self.part.material_slots], self.originals)
        self.assertFalse(self.originals[0].use_fake_user)
        self.assertNotIn(materials.ORIGINAL_KEY, self.part)

    def test_adds_the_slot_to_a_part_without_material(self):
        part = make_part("Magnet NE1000", [])
        props = materials.propose([part], materials.load_rules(CFG["materials"]), FALLBACK)
        self.assertEqual(materials.apply(props, self.library), 1)
        self.assertEqual([s.material for s in part.material_slots], [self.library[FALLBACK]])


class TestCheckList(unittest.TestCase):
    """Check by hand (Nathan, 04.12.2026): check marks and imported materials are custom
    properties of the parts, so they are saved with the project."""

    def setUp(self):
        bpy.ops.wm.read_homefile(use_empty=True)
        self.library = {name: bpy.data.materials.new(name) for name in CFG["materials"]["presets"]}
        self.bushes = [make_part("Split Bush top M2", [WHITE]) for _ in range(3)]
        self.magnet = make_part("Magnet NE1000", [])
        self.screw = make_part("ISO 4762 - M4 x 20", [(0.5, 0.5, 0.5)])
        self.grey = self.screw.material_slots[0].material
        self.objects = [*self.bushes, self.magnet, self.screw]
        props = materials.propose(self.objects, materials.load_rules(CFG["materials"]), FALLBACK)
        self.changed = materials.apply(props, self.library)

    def test_apply_marks_and_remembers(self):
        self.assertEqual(self.changed, 2)                            # magnet and screw
        self.assertEqual(materials.to_check(self.objects),           # each part once, by name
                         {"Magnet NE1000": [0], "Split Bush top M2": [0]})
        self.assertIs(self.magnet.material_slots[0].material, self.library[FALLBACK])
        self.assertIs(materials.original_material(self.screw, 0), self.grey)
        self.assertIsNone(materials.original_material(self.magnet, 0))   # had no material
        bush = self.bushes[0]
        self.assertIs(materials.original_material(bush, 0), bush.material_slots[0].material)

    def test_part_objects(self):
        self.assertEqual(materials.part_objects(self.objects, "Split Bush top M2"), self.bushes)
        empty = bpy.data.objects.new("Split Bush top M2", None)      # same name, no mesh
        self.assertEqual(materials.part_objects([*self.objects, empty], "Split Bush top M2"),
                         self.bushes)

    def test_assign_to_all_objects_of_the_part(self):
        whites = [b.material_slots[0].material for b in self.bushes]
        steel = self.library["Stainless Steel"]
        materials.assign(materials.part_objects(self.objects, "Split Bush top M2"), 0, steel)
        self.assertEqual([b.material_slots[0].material for b in self.bushes], [steel] * 3)
        self.assertEqual(materials.to_check(self.objects), {"Magnet NE1000": [0]})
        for bush, white in zip(self.bushes, whites):
            self.assertNotIn(materials.CHECK_KEY, bush)              # no empty leftovers
            self.assertTrue(white.use_fake_user)                     # stays in the file ...
            self.assertIs(materials.original_material(bush, 0), white)   # ... to switch back

    def test_back_to_the_original(self):
        materials.assign([self.screw], 0, self.library["Copper"])
        materials.assign([self.screw], 0, materials.original_material(self.screw, 0))
        self.assertIs(self.screw.material_slots[0].material, self.grey)

    def test_each_slot_separately(self):
        part = make_part("HTR1001 Assembly", [WHITE, (0.5, 0.5, 0.5), WHITE])
        materials.apply(materials.propose([part], materials.load_rules(CFG["materials"])),
                        self.library)
        self.assertEqual(materials.to_check([part]), {"HTR1001 Assembly": [0, 2]})
        materials.assign([part], 2, self.library["Stainless Steel"])
        self.assertEqual(materials.to_check([part]), {"HTR1001 Assembly": [0]})

    def test_survives_save_and_reload(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "check.blend")
            bpy.ops.wm.save_as_mainfile(filepath=path)
            bpy.ops.wm.open_mainfile(filepath=path)
        objects = list(bpy.data.objects)
        self.assertEqual(materials.to_check(objects),
                         {"Magnet NE1000": [0], "Split Bush top M2": [0]})
        screw = materials.part_objects(objects, "ISO 4762 - M4 x 20")[0]
        self.assertEqual(materials.original_material(screw, 0).name, "ISO 4762 - M4 x 20_0")


@unittest.skipUnless(STEP_NO_COLOURS.is_file(), f"STEP not found: {STEP_NO_COLOURS}")
class TestStepWithoutColours(unittest.TestCase):
    def test_every_part_gets_a_material(self):
        """931-00009: 81 parts without material; the name rules know all but 4 parts."""
        bpy.ops.wm.read_homefile(use_empty=True)
        res = importer.import_step(STEP_NO_COLOURS, CFG["importer"])
        library = {name: bpy.data.materials.new(name) for name in CFG["materials"]["presets"]}
        props = materials.propose(res.objects, materials.load_rules(CFG["materials"]), FALLBACK)
        self.assertEqual(materials.apply(props, library), len(res.meshes))
        for obj in res.meshes:
            self.assertEqual(len(obj.material_slots), 1, obj.name)
            self.assertIn(obj.material_slots[0].material, library.values())
        self.assertEqual(set(materials.to_check(res.meshes)), {
            "Cable Lug M3-Ni", "Split Bush top M2", "Split Bush top M3",
            "Stepper Motor with Encoder - PKP268MD28A-R2FL"})


LIBRARY = config.package_path(CFG["paths"]["material_library"])


@unittest.skipUnless(LIBRARY.is_file(), f"material library not found: {LIBRARY}")
class TestLoadLibrary(unittest.TestCase):
    PRESETS = CFG["materials"]["presets"]

    def setUp(self):
        bpy.ops.wm.read_homefile(use_empty=True)

    def test_appends_all_presets(self):
        library = materials.load_library(LIBRARY, self.PRESETS)
        self.assertEqual(sorted(library), sorted(self.PRESETS))
        for name, mat in library.items():
            self.assertIsInstance(mat, bpy.types.Material)
            self.assertEqual(mat.name, name)
            self.assertIsNone(mat.library)                    # appended, not linked

    def test_no_image_textures(self):
        """Decision A (DESIGN §8): the library holds constants, no image files."""
        materials.load_library(LIBRARY, self.PRESETS)
        self.assertEqual([i.name for i in bpy.data.images if i.source == "FILE"], [])

    def test_second_call_reuses(self):
        first = materials.load_library(LIBRARY, self.PRESETS)
        second = materials.load_library(LIBRARY, self.PRESETS)
        for name in self.PRESETS:
            self.assertIs(first[name], second[name])
        self.assertEqual(len(bpy.data.materials), len(self.PRESETS))  # no "Copper.001"

    def test_missing_preset_appends_nothing(self):
        with self.assertRaises(ValueError) as ctx:
            materials.load_library(LIBRARY, ["Copper", "Gold"])
        self.assertIn("Gold", str(ctx.exception))
        self.assertEqual(len(bpy.data.materials), 0)

    def test_works_with_apply(self):
        part = make_part("ISO 4762 - M4 x 20", [(0.5, 0.5, 0.5)])
        library = materials.load_library(LIBRARY, self.PRESETS)
        props = materials.propose([part], materials.load_rules(CFG["materials"]))
        self.assertEqual(materials.apply(props, library), 1)
        self.assertIs(part.material_slots[0].material, library["Stainless Steel"])
