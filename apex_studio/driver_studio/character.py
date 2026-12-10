# SPDX-License-Identifier: GPL-3.0-or-later
"""Characters in the scene: find, import, map and measure them. Source files are
only read; text blocks are never run."""
import json
import math
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix, Vector

from . import mapping as maps

PROFILE_KEY = "apx_rig_profile"
FILE_TYPES = {".blend": "Blender", ".fbx": "FBX", ".glb": "glTF", ".gltf": "glTF", ".vrm": "VRM",
              ".pmx": "MMD", ".pmd": "MMD"}


def catalogue(folder, limit=500):
    """Model files below `folder`, without opening any of them."""
    root = Path(folder)
    if not root.is_dir():
        return []
    out = []
    for path in sorted(root.rglob("*")):
        if path.suffix.lower() in FILE_TYPES and path.is_file():
            relative = path.relative_to(root)
            out.append({"name": path.stem, "path": str(path), "format": FILE_TYPES[path.suffix.lower()],
                        "group": str(relative.parent) if len(relative.parts) > 1 else "",
                        "size": path.stat().st_size})
            if len(out) >= limit:
                break
    return out


def armature_of(obj):
    """The character skeleton an object belongs to."""
    if obj is None:
        return None
    if obj.type == "ARMATURE":
        return None if obj.get("apx_rig") else obj
    if obj.parent is not None and obj.parent.type == "ARMATURE" and not obj.parent.get("apx_rig"):
        return obj.parent
    for modifier in obj.modifiers:
        if modifier.type == "ARMATURE" and modifier.object and not modifier.object.get("apx_rig"):
            return modifier.object
    return None


def characters(scene):
    return [o for o in scene.objects if o.type == "ARMATURE" and not o.get("apx_rig")]


def primary_armature(collection):
    """The skeleton that deforms the most vertices in a collection."""
    score = {}
    for obj in collection.all_objects:
        if obj.type == "ARMATURE" and not obj.get("apx_rig"):
            score.setdefault(obj, 0)
        elif obj.type == "MESH":
            found = armature_of(obj)
            if found is not None:
                score[found] = score.get(found, 0) + len(obj.data.vertices)
    return max(score, key=score.get) if score else None


def meshes_of(arm):
    out = []
    for obj in bpy.data.objects:
        if obj.type == "MESH" and (obj.parent == arm or any(
                m.type == "ARMATURE" and m.object == arm for m in obj.modifiers)):
            out.append(obj)
    return out


def import_character(context, filepath, textures=""):
    """Bring a model file into the scene; returns (armature, notes)."""
    path = Path(filepath)
    suffix = path.suffix.lower()
    if not path.is_file() or suffix not in FILE_TYPES:
        raise ValueError(f"Not a supported model file: {path.name}")
    before = set(bpy.data.objects)
    notes = []
    holder = bpy.data.collections.new(f"APX_Character_{path.stem}")
    context.scene.collection.children.link(holder)
    if suffix == ".blend":
        with bpy.data.libraries.load(str(path), link=False) as (source, target):
            target.objects = list(source.objects)
        loaded = [o for o in target.objects if o is not None and o.type in {"MESH", "ARMATURE", "EMPTY", "CURVE"}]
        widgets = {b.custom_shape for o in loaded if o.type == "ARMATURE" for b in o.pose.bones if b.custom_shape}
        for obj in loaded:
            if obj not in widgets and not obj.name.startswith("WGT-"):
                holder.objects.link(obj)
    else:
        op = {".fbx": ("import_scene", "fbx"), ".glb": ("import_scene", "gltf"), ".gltf": ("import_scene", "gltf"),
              ".vrm": ("import_scene", "vrm"), ".pmx": ("mmd_tools", "import_model"),
              ".pmd": ("mmd_tools", "import_model")}[suffix]
        group = getattr(bpy.ops, op[0], None)
        operator = getattr(group, op[1], None) if group is not None else None
        try:
            operator.get_rna_type()
        except (AttributeError, KeyError):
            bpy.data.collections.remove(holder)
            raise ValueError(f"No importer for {suffix} is installed. Install it, or import the model yourself "
                             "and pick it from the scene.") from None
        operator(filepath=str(path))
        for obj in set(bpy.data.objects) - before:
            for col in list(obj.users_collection):
                col.objects.unlink(obj)
            holder.objects.link(obj)
    arm = primary_armature(holder)
    if arm is None:
        raise ValueError("The file has no armature that deforms a mesh. Place it by hand.")
    missing = _missing_images()
    if missing and textures:
        bpy.ops.file.find_missing_files(directory=str(textures))
        missing = _missing_images()
    if missing:
        notes.append(f"{len(missing)} textures are missing: use File > External Data > Find Missing Files, "
                     "or set the texture folder and import again.")
    return arm, notes


def _missing_images():
    out = []
    for image in bpy.data.images:
        if image.source in {"FILE", "TILED"} and not image.packed_file and image.filepath \
                and not Path(bpy.path.abspath(image.filepath, library=image.library)).exists():
            out.append(image.name)
    return out


# ---- mapping ------------------------------------------------------------------

def bones_of(arm):
    turn = arm.matrix_world.to_3x3()
    return [maps.Bone(b.name, b.parent.name if b.parent else None, tuple(turn @ b.head_local),
                      tuple(turn @ b.tail_local), b.use_deform) for b in arm.data.bones]


def mapping_of(arm):
    """The saved mapping of this rig, else an automatic one."""
    stored = arm.data.get(PROFILE_KEY)
    if stored:
        result = maps.Mapping.from_dict(json.loads(stored))
        result.roles = {r: n for r, n in result.roles.items() if n in arm.data.bones}
        return result
    return maps.map_bones(bones_of(arm))


def store_mapping(arm, mapping):
    arm.data[PROFILE_KEY] = json.dumps(mapping.to_dict())


def assign_role(arm, role, bone):
    if role not in maps.ROLES:
        raise ValueError(f"Unknown role {role}")
    mapping = mapping_of(arm)
    if bone:
        mapping.roles[role] = bone
    else:
        mapping.roles.pop(role, None)
    mapping.notes = [n for n in mapping.notes if role not in n]
    mapping.confidence = 1.0 if not mapping.missing else mapping.confidence
    store_mapping(arm, mapping)
    return mapping


def reset_mapping(arm):
    if PROFILE_KEY in arm.data:
        del arm.data[PROFILE_KEY]


def save_profile(arm, path):
    Path(path).write_text(json.dumps(mapping_of(arm).to_dict(), indent=1))


def load_profile(arm, path):
    mapping = maps.Mapping.from_dict(json.loads(Path(path).read_text()))
    absent = sorted(n for n in mapping.roles.values() if n not in arm.data.bones)
    if absent:
        raise ValueError(f"This profile names bones the rig does not have: {', '.join(absent[:5])}")
    store_mapping(arm, mapping)
    return mapping


# ---- measurements ---------------------------------------------------------------

def orientation(arm, mapping):
    """Yaw that turns the character to face the car's front (-Y)."""
    turn = arm.matrix_world.to_3x3().normalized()
    bones, roles = arm.data.bones, mapping.roles
    across = turn @ (bones[roles["hand_L"]].head_local - bones[roles["hand_R"]].head_local)
    yaw = math.atan2(across.y, across.x)  # left should be +X
    return Matrix.Rotation(-yaw, 3, "Z")


def measure(arm, mapping=None):
    """Rest points of the body, facing -Y, relative to the middle of the hips."""
    mapping = mapping or mapping_of(arm)
    if mapping.missing:
        raise ValueError("Map these bones first: " + ", ".join(mapping.missing))
    turn = arm.matrix_world.to_3x3()  # rotation and scale; location is dropped
    facing = orientation(arm, mapping)
    basis = facing @ turn
    bones, roles = arm.data.bones, mapping.roles

    def head(role):
        return basis @ bones[roles[role]].head_local

    hips = (head("thigh_L") + head("thigh_R")) / 2
    points = {"pelvis_mid_local": np.array(hips)}
    for side in "LR":
        for name, role in (("shoulder", "upper_arm"), ("elbow", "forearm"), ("wrist", "hand"),
                           ("hip", "thigh"), ("knee", "shin"), ("ankle", "foot")):
            points[f"{name}_{side}"] = np.array(head(f"{role}_{side}") - hips)
        wrist, ankle = head(f"hand_{side}"), head(f"foot_{side}")
        sign = 1 if side == "L" else -1
        knuckle = head(f"knuckle_{side}") if f"knuckle_{side}" in roles else \
            wrist + (wrist - head(f"forearm_{side}")).normalized() * 0.08
        thumb = head(f"thumb_{side}") if f"thumb_{side}" in roles else wrist + Vector((0, -0.03, 0))
        if f"toe_{side}" in roles:
            ball = head(f"toe_{side}")
        else:
            ball = Vector((ankle.x, ankle.y - 0.13, 0.0))
        points[f"knuckle_{side}"] = np.array(knuckle - hips)
        points[f"thumb_{side}"] = np.array(thumb - hips)
        points[f"ball_{side}"] = np.array(ball - hips)
        points[f"side_{side}"] = sign
    points["torso"] = np.array(head("pelvis") - hips)
    points["head"] = np.array(head("head") - hips)
    points["chest_pivot"] = np.array((head("chest") if "chest" in roles else head("pelvis")) - hips)
    tops = [(facing @ (arm.matrix_world.to_3x3() @ (arm.matrix_world.inverted() @ m.matrix_world @ Vector(c)))).z
            for m in meshes_of(arm) if not m.hide_render for c in m.bound_box]
    top = max(tops, default=head("head").z + 0.2)
    top = min(top, head("head").z + 0.3)  # weapons and ribbons are not the skull
    points["top"] = np.array((0.0, points["head"][1], top - hips.z))
    points["facing"] = facing
    points["height"] = float(top)
    return points


def rest_rotation(arm, bone, facing):
    """Armature-space rest orientation of a bone as it faces in the car."""
    return facing @ arm.matrix_world.to_3x3().normalized() @ arm.data.bones[bone].matrix_local.to_3x3()
