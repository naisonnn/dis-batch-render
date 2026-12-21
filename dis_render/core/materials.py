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
            raise ValueError(f"Materialregel „{entry.get('id')}“: unbekannte Schlüssel "
                             + ", ".join(sorted(unknown)))
        values = dict(entry)                        # copy: leave the configuration unchanged
        if "name" in values:
            try:
                values["name"] = re.compile(values["name"])
            except re.error as e:
                raise ValueError(f"Materialregel „{entry['id']}“: "
                                 f"ungültiges Namensmuster: {e}") from e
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
def propose(objects, rules: list[Rule], fallback: str | None = None) -> list[Proposal]:
    """One proposal per material slot of the given mesh objects (first matching rule 
    wins). A part without any material (.STEP file without colours) counts as one empty
    slot. Where there is no original to keep, the slot gets `fallback` and is marked
    uncertain."""
    proposals = []
    for obj in objects:
        if obj.type != "MESH":
            continue
        name = part_name(obj)
        originals = [slot.material for slot in obj.material_slots] or [None]
        for index, original in enumerate(originals):
            rule = next((r for r in rules if r.matches(name, base_color(original))), None)
            target = rule.material if rule else KEEP
            material, uncertain = target, False
            if target in (KEEP, UNCERTAIN):
                material, uncertain = None, target == UNCERTAIN
                if original is None:                # nothing to keep: provisional preset
                    material, uncertain = fallback, True
            proposals.append(Proposal(
                obj=obj, slot=index, part=name, original=original, material=material,
                rule=rule.id if rule else None, uncertain=uncertain,
            ))
    return proposals


# === the check by hand: custom properties on every part, saved with the project ===
CHECK_KEY = "dis_render_check"          # slot indices whose material should be checked
ORIGINAL_KEY = "dis_render_original"    # slot index (as text) -> name of the imported mat
CHOICE_KEY = "dis_render_choice"        # slot index (as text) -> preset chosen by hand


# === put a material into a slot ===
def _set_slot(obj: bpy.types.Object, slot: int, material: bpy.types.Material) -> None:
    """Adds the slot if the part has none yet (.STEP file without colours). The replaced
    material gets a fake user: it stays in the file, so switching back stays possible."""
    if slot >= len(obj.material_slots):
        obj.data.materials.append(None)
    old = obj.material_slots[slot].material
    if old is not None:
        old.use_fake_user = True
    obj.material_slots[slot].material = material


# === put a slot on the check list or take it off ===
def _set_check(obj: bpy.types.Object, slot: int, check: bool) -> None:
    slots = set(obj.get(CHECK_KEY, []))
    if check:
        slots.add(slot)
    else:
        slots.discard(slot)
    if slots:
        obj[CHECK_KEY] = sorted(slots)
    elif CHECK_KEY in obj:
        del obj[CHECK_KEY]                          # nothing left to check


# === write the proposals into the material slots ===
def apply(proposals: list[Proposal], library: dict[str, bpy.types.Material]) -> int:
    """Assign the proposed presets from `library` (preset name -> material), remember the
    imported material of every slot and put uncertain slots on the check list. 
    Returns the number of changed slots."""
    missing = {p.material for p in proposals if p.material} - set(library)
    if missing:                                     # check first: change all slots or none
        raise ValueError("Presets fehlen in der Materialbibliothek: "
                         + ", ".join(sorted(missing)))
    changed = 0
    for p in proposals:
        if ORIGINAL_KEY not in p.obj:
            p.obj[ORIGINAL_KEY] = {}
        p.obj[ORIGINAL_KEY][str(p.slot)] = p.original.name if p.original else ""
        if p.uncertain:
            _set_check(p.obj, p.slot, True)
        if p.material is not None:
            _set_slot(p.obj, p.slot, library[p.material])
            changed += 1
    return changed


# === what is still to be checked by hand ===
def to_check(objects) -> dict[str, list[int]]:
    """Part name -> slot indices on the check list; each part once, sorted by name."""
    todo = {}
    for obj in objects:
        for slot in obj.get(CHECK_KEY, []):
            todo.setdefault(part_name(obj), set()).add(slot)
    return {part: sorted(slots) for part, slots in sorted(todo.items())}


# === all objects of one part (e.g. three identical bushes) ===
def part_objects(objects, part: str) -> list[bpy.types.Object]:
    return [o for o in objects if o.type == "MESH" and part_name(o) == part]


# === the material a slot had after the import ("Originalfarbe") ===
def original_material(obj: bpy.types.Object, slot: int) -> bpy.types.Material | None:
    """None if the part had no material there or was not set up by apply()."""
    name = obj.get(ORIGINAL_KEY, {}).get(str(slot), "")
    return bpy.data.materials.get(name) if name else None


# === the user's choice: one material for this slot of all objects of a part ===
def assign(objects, slot: int, material: bpy.types.Material) -> None:
    """Set the slot of every object to `material`, take it off the check list
    and remember the choice for the sidecar ("" = back to the original)."""
    for obj in objects:
        choice = "" if material == original_material(obj, slot) else material.name
        _set_slot(obj, slot, material)
        _set_check(obj, slot, False)
        if CHOICE_KEY not in obj:
            obj[CHOICE_KEY] = {}
        obj[CHOICE_KEY][str(slot)] = choice


# === the choices by hand of all parts, for the sidecar ===
def choices(objects) -> dict[str, dict[str, str]]:
    """Part name -> {slot index as text: preset name or "" for the original}; each
    part once, sorted by name."""
    found = {}
    for obj in objects:
        if CHOICE_KEY in obj:
            found.setdefault(part_name(obj), obj[CHOICE_KEY].to_dict())
    return dict(sorted(found.items()))


# === choices by hand from an earlier revision ===
def apply_choices(objects, choices: dict, library: dict) -> int:
    """Assign every choice whose part and slot exist among `objects`; a preset must be
    in `library`, "" needs the part's original. Returns the number of slots set."""
    count = 0
    for part, slots in choices.items():
        objs = part_objects(objects, part)
        for slot_text, name in slots.items():
            slot = int(slot_text)
            if not objs or slot >= max(1, len(objs[0].material_slots)):
                continue            # part or slot gone in this revision
            material = library.get(name) if name else original_material(objs[0], slot)
            if material is not None:
                assign(objs, slot, material)
                count += 1
    return count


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
                raise ValueError(f"Presets fehlen in {path}: " + ", ".join(sorted(absent)))
            data_to.materials = missing
        library.update({m.name: m for m in data_to.materials})
    return library