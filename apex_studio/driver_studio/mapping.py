# SPDX-License-Identifier: GPL-3.0-or-later
"""Humanoid bone mapping from names, hierarchy and rest positions (no bpy)."""
import re
from dataclasses import dataclass, field

SCHEMA = 1
LIMBS = ("upper_arm", "forearm", "hand", "thigh", "shin", "foot")
REQUIRED = ("pelvis", "head") + tuple(f"{r}_{s}" for r in LIMBS for s in "LR")
OPTIONAL = ("chest", "neck") + tuple(f"{r}_{s}" for r in ("toe", "knuckle", "thumb", "shoulder") for s in "LR")
ROLES = REQUIRED + OPTIONAL

# Rigify generated rigs: the controls we drive and the bones we measure.
RIGIFY_CONTROLS = {"pelvis": "torso", "chest": "chest", "head": "head"}
for _s in "LR":
    RIGIFY_CONTROLS.update({f"hand_{_s}": f"hand_ik.{_s}", f"foot_{_s}": f"foot_ik.{_s}",
                            f"elbow_pole_{_s}": f"upper_arm_ik_target.{_s}",
                            f"knee_pole_{_s}": f"thigh_ik_target.{_s}",
                            f"arm_settings_{_s}": f"upper_arm_parent.{_s}",
                            f"leg_settings_{_s}": f"thigh_parent.{_s}"})
RIGIFY_MEASURE = {"pelvis": "torso", "chest": "chest", "head": "head", "neck": "neck"}
for _s in "LR":
    RIGIFY_MEASURE.update({f"upper_arm_{_s}": f"ORG-upper_arm.{_s}", f"forearm_{_s}": f"ORG-forearm.{_s}",
                           f"hand_{_s}": f"ORG-hand.{_s}", f"thigh_{_s}": f"ORG-thigh.{_s}",
                           f"shin_{_s}": f"ORG-shin.{_s}", f"foot_{_s}": f"ORG-foot.{_s}",
                           f"toe_{_s}": f"toe_ik.{_s}", f"knuckle_{_s}": f"f_middle.01.{_s}",
                           f"thumb_{_s}": f"thumb.01.{_s}", f"shoulder_{_s}": f"shoulder.{_s}"})

# Sided aliases, matched against the name without namespace, side and separators.
ALIASES = {
    "upper_arm": ("upperarm", "arm", "uparm", "bicep", "腕"),
    "forearm": ("forearm", "lowerarm", "elbow", "ひじ", "肘"),
    "hand": ("hand", "wrist", "手首"),
    "thigh": ("thigh", "upleg", "upperleg", "足"),
    "shin": ("shin", "calf", "leg", "lowerleg", "knee", "ひざ", "膝"),
    "foot": ("foot", "ankle", "足首"),
    "toe": ("toe", "toebase", "toes", "ball", "つま先"),
    "knuckle": ("handmiddle1", "middle1", "fmiddle01", "middle01", "中指1", "中指１"),
    "thumb": ("handthumb1", "thumb1", "thumb01", "親指1", "親指１"),
    "shoulder": ("shoulder", "clavicle", "肩"),
}
CENTRAL = {
    "pelvis": ("hips", "pelvis", "hip", "下半身", "腰"),
    "chest": ("chest", "upperchest", "spine2", "spine02", "spine1", "上半身2", "上半身２", "上半身"),
    "neck": ("neck", "首"),
    "head": ("head", "頭"),
}
IGNORE = re.compile(r"twist|roll|helper|ik|pole|target|ctrl|adj|dummy|end$|nub|skirt|hair|coat|ribbon|weapon",
                    re.I)


@dataclass
class Bone:
    name: str
    parent: str | None
    head: tuple
    tail: tuple = (0.0, 0.0, 0.0)
    deform: bool = True


@dataclass
class Mapping:
    family: str
    roles: dict = field(default_factory=dict)  # role: bone name
    confidence: float = 0.0
    notes: list = field(default_factory=list)

    @property
    def missing(self):
        return [r for r in REQUIRED if r not in self.roles]

    def to_dict(self):
        return {"schema": SCHEMA, "family": self.family, "roles": self.roles,
                "confidence": round(self.confidence, 3), "notes": self.notes}

    @classmethod
    def from_dict(cls, data):
        if data.get("schema") != SCHEMA:
            raise ValueError("This rig profile was saved by another version.")
        return cls(data["family"], dict(data["roles"]), data.get("confidence", 1.0), list(data.get("notes", [])))


def split_side(name):
    """(stem without side and separators, "L" / "R" / "")."""
    text = name.split(":")[-1]
    text = re.sub(r"^(ORG-|DEF-|Bip0?0?1?[ _]|valvebiped[ _.]|bn_|j_bip_)", "", text, flags=re.I)
    side = ""
    if text[:1] in "左右":
        side, text = ("L" if text[0] == "左" else "R"), text[1:]
    for pattern, flag in ((r"^(left|right)[ _.\-]?", re.I), (r"[ _.\-]?(left|right)$", re.I),
                          (r"[ _.\-]([lr])(?=[ _.\-]|$)", re.I), (r"^([lr])[ _.\-]", re.I)):
        found = re.search(pattern, text, flag)
        if found and not side:
            side = found.group(1)[0].upper()
            text = text[:found.start()] + text[found.end():]
    return re.sub(r"[ _.\-]", "", text).lower(), side


def is_rigify(names):
    return all(n in names for n in ("torso", "hand_ik.L", "foot_ik.R", "upper_arm_parent.L", "thigh_parent.R",
                                    "ORG-hand.L", "ORG-foot.R"))


def detect_family(names):
    if is_rigify(names):
        return "RIGIFY"
    if any(n.startswith("mixamorig") for n in names):
        return "MIXAMO"
    if any(n in names for n in ("左腕", "右腕", "下半身")):
        return "MMD"
    if any(n.lower().startswith("valvebiped") for n in names):
        return "SOURCE"
    return "GENERIC"


def _ancestors(bones, name):
    seen = set()
    while name and name not in seen:
        seen.add(name)
        yield name
        name = bones[name].parent if name in bones else None


def map_bones(bones):
    """Best-effort mapping of a list of Bone."""
    table = {b.name: b for b in bones}
    family = detect_family(table)
    if family == "RIGIFY":
        roles = {role: name for role, name in RIGIFY_MEASURE.items() if name in table}
        result = Mapping(family, roles, 1.0)
        result.confidence = 1.0 - 0.1 * len(result.missing)
        return result

    children = {}
    for b in bones:
        children.setdefault(b.parent, []).append(b.name)
    candidates = {}
    for order, b in enumerate(bones):
        stem, side = split_side(b.name)
        if IGNORE.search(stem) and stem not in ("ik",):
            continue
        for role, aliases in (ALIASES.items() if side else CENTRAL.items()):
            if stem in aliases:
                key = f"{role}_{side}" if side else role
                rank = (not b.deform, aliases.index(stem), order)
                candidates.setdefault(key, []).append((rank, b.name))
    roles, ambiguous = {}, 0
    for key, found in candidates.items():
        found.sort()
        roles[key] = found[0][1]
        ambiguous += len(found) > 1
    result = Mapping(family, roles)
    for side in "LR":  # a limb must be one chain; otherwise take it from the hierarchy
        for chain in (("upper_arm", "forearm", "hand"), ("thigh", "shin", "foot")):
            first, middle, last = (f"{r}_{side}" for r in chain)
            if last in roles:
                up = list(_ancestors(table, roles[last]))[1:]
                if middle not in roles or roles[middle] not in up:
                    if up:
                        roles[middle] = up[0]
                        result.notes.append(f"{middle} taken from the parent of {roles[last]}")
                if middle in roles and (first not in roles or roles[first] not in _ancestors(table, roles[middle])):
                    parent = table[roles[middle]].parent
                    if parent:
                        roles[first] = parent
        a, b = roles.get(f"hand_{side}"), roles.get(f"foot_{side}")
        sign = 1 if side == "L" else -1
        for name in (a, b):
            if name and table[name].head[0] * sign < 0:
                result.notes.append(f"{name} is on the other side of the body: check left and right")
    if "pelvis" not in roles and "thigh_L" in roles:
        parent = table[roles["thigh_L"]].parent
        if parent:
            roles["pelvis"] = parent
            result.notes.append(f"pelvis taken from the parent of {roles['thigh_L']}")
    found = sum(r in roles for r in REQUIRED) / len(REQUIRED)
    result.confidence = max(0.0, found - 0.02 * ambiguous - 0.1 * len(result.notes))
    return result
