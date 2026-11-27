"""Material rules: propose a preset for every material slot from the part name and the
original colour, and apply it (docs/DESIGN.md §7). Rules come from the configuration;
the first matching rule wins."""

# === imports ===
import colorsys
import re
from dataclasses import dataclass, fields

import bpy

_SUFFIX = re.compile(r"(\.\d{3})+$")    # Blender's duplicate suffixes: .001, .001.002, ...

# === stable part name: .STEP node name without Blender's suffixes (see _SUFFIX) ===
def part_name(obj: bpy.types.Object) -> str:
    """Name used for the rules and the sidecar: the .STEP Importer's step_node_path,
    or the object name without .001 suffixes for objects from other sources."""
    return obj.get("step_node_path") or _SUFFIX.sub("", obj.name)


# === original colour of a material: Base Color of its Principled BSDF ===
def base_color(material: bpy.types.Material | None) -> tuple[float, float, float] | None:
    """Linear RGB of the first Principled BSDF's Base Color, or None
    (empty slot, no node tree, no Principled BSDF)."""
    if material is None or material.node_tree is None:
        return None
    for node in material.node_tree.nodes:
        if node.type == "BSDF_PRINCIPLED":
            return tuple(node.inputs["Base Color"].default_value[:3])
    return None


# === helper: is x within [low, high]? ===
def _within(x: float, bounds: tuple[float, float]) -> bool:
    low, high = bounds
    return low <= x <= high


# === helper: is a hue (degrees) within [start, end] on the colour wheel? ===
def _hue_within(hue: float, bounds: tuple[float, float]) -> bool:
    start, end = bounds
    if start <= end:
        return start <= hue <= end
    return hue >= start or hue <= end               # range wraps around 0°, e.g. 345..20


# === one material rule from the configuration ===
@dataclass
class Rule:
    """Matches a material slot by part name and/or original colour (all given criteria
    must hold). `material` is a preset name, "keep" or "uncertain"."""
    id: str
    material: str
    name: re.Pattern | None = None                  # regex searched in the part name
    hue: tuple[float, float] | None = None          # degrees, may wrap around 0
    saturation: tuple[float, float] | None = None
    value: tuple[float, float] | None = None
    rgb: tuple[float, float, float] | None = None
    tolerance: float = 0.0                          # per channel, for rgb

    @classmethod
    def from_config(cls, entry: dict) -> "Rule":
        """Build a rule from one [[materials.rules]] table of the configuration."""
        unknown = set(entry) - {f.name for f in fields(cls)}
        if unknown:                                 # catches typos (e.g. "saturaton")
            raise ValueError(f"Material rule {entry.get('id')!r}: "
                             f"unknown keys {sorted(unknown)}")
        values = dict(entry)                        # copy: leave the configuration unchanged
        if "name" in values:
            try:
                values["name"] = re.compile(values["name"])
            except re.error as e:
                raise ValueError(f"Material rule {entry['id']!r}: "
                                 f"invalid name pattern: {e}") from e
        for key in ("hue", "saturation", "value", "rgb"):
            if key in values:
                values[key] = tuple(values[key])    # TOML arrays arrive as lists
        return cls(**values)

    def matches(self, name: str, color: tuple[float, float, float] | None) -> bool:
        """True if all criteria of the rule hold for this part name and original colour."""
        if self.name is not None and not self.name.search(name):
            return False
        if all(c is None for c in (self.hue, self.saturation, self.value, self.rgb)):
            return True                             # name-only rule
        if color is None:
            return False                            # colour rule, but no colour known
        if self.rgb is not None and any(abs(c - r) > self.tolerance
                                        for c, r in zip(color, self.rgb)):
            return False
        
        h, s, v = colorsys.rgb_to_hsv(*color)
        if self.hue is not None and not _hue_within(h * 360, self.hue):
            return False
        if self.saturation is not None and not _within(s, self.saturation):
            return False
        if self.value is not None and not _within(v, self.value):
            return False
        return True


# === all material rules of the configuration, in file order ===
def load_rules(materials: dict) -> list[Rule]:
    """Rules from the [materials] table (cfg["materials"]), in the order of the file."""
    return [Rule.from_config(entry) for entry in materials["rules"]]


KEEP = "keep"               # rule result: leave the original material
UNCERTAIN = "uncertain"     # rule result: leave the original, but ask the user


# === proposal for one material slot ===
@dataclass
class Proposal:
    obj: bpy.types.Object
    slot: int                                       # index into obj.material_slots
    part: str                                       # part name the rules saw
    original: bpy.types.Material | None
    material: str | None                            # preset to assign; None = keep original
    rule: str | None                                # id of the deciding rule; None = no match
    uncertain: bool = False                         # keep, but mark in the UI


# === first matching rule for every material slot ===
def propose(objects, rules: list[Rule]) -> list[Proposal]:
    """One proposal per material slot of the given mesh objects (first matching rule wins)."""
    proposals = []
    for obj in objects:
        if obj.type != "MESH":
            continue
        name = part_name(obj)
        for index, slot in enumerate(obj.material_slots):
            color = base_color(slot.material)
            rule = next((r for r in rules if r.matches(name, color)), None)
            target = rule.material if rule else KEEP
            proposals.append(Proposal(
                obj=obj, slot=index, part=name, original=slot.material,
                material=None if target in (KEEP, UNCERTAIN) else target,
                rule=rule.id if rule else None,
                uncertain=target == UNCERTAIN,
            ))
    return proposals


# === write the proposals into the material slots ===
def apply(proposals: list[Proposal], library: dict[str, bpy.types.Material]) -> int:
    """Assign the proposed presets from `library` (preset name -> material); proposals
    that keep the original are skipped. Returns the number of changed slots."""
    missing = {p.material for p in proposals if p.material} - set(library)
    if missing:                                     # check first: change all slots or none
        raise KeyError(f"Presets missing in the material library: {sorted(missing)}")
    changed = 0
    for p in proposals:
        if p.material is None:
            continue
        if p.original is not None:
            p.original.use_fake_user = True         # keep it in the file, so the user can
                                                    # switch back to it if wanted
        p.obj.material_slots[p.slot].material = library[p.material]
        changed += 1
    return changed


# === preset materials from the library .blend, reusing those already in the file ===
def load_library(path, names: list[str]) -> dict[str, bpy.types.Material]:
    """Preset name -> material. Presets already in the file are reused (no "Copper.001"),
    the others are appended from the library file."""
    library = {n: bpy.data.materials[n] for n in names if n in bpy.data.materials}
    missing = [n for n in names if n not in library]
    if missing: 
        # link=False -> copy into project file (append), no link to bib file
        with bpy.data.libraries.load(str(path), link=False) as (data_from, data_to):
            absent = set(missing) - set(data_from.materials)
            if absent:
                raise KeyError(f"Presets missing in {path}: {sorted(absent)}")
            data_to.materials = missing
        library.update({m.name: m for m in data_to.materials})
    return library