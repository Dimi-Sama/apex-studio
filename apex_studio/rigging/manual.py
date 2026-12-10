# SPDX-License-Identifier: GPL-3.0-or-later
"""Manual correction of part detection, and reusable mapping presets."""
import json

import bpy
import numpy as np
from mathutils import Vector

from ..core import scene as vscene
from ..core.vehicle import LIGHT_GROUPS, WHEEL_KEYS
from ..importers import common
from . import rig as rigging

WHEEL_ROLES = ("tyre", "rim", "disc", "caliper", "hub")
MOVABLE_KEYS = ("door_L", "door_R", "door_RL", "door_RR", "hood", "trunk", "spoiler", "steering_wheel")


def _unrigged(col, action):
    """Run `action` with the rig removed, then rebuild it with its animation.
    If the edit leaves the car unriggable the error says why and no rig is made."""
    saved = rigging.remove(col)
    bpy.context.view_layer.update()  # unparented objects need fresh world matrices
    result = action()
    if saved:
        rigging.build(col, bpy.context, previous=saved)
    return result


def _points(objects):
    clouds = [vscene.world_points(o) for o in objects if len(o.data.vertices)]
    return np.concatenate(clouds) if clouds else np.zeros((0, 3))


def _move_to_collection(col, obj, role):
    target = vscene.child_collection(col, vscene.SUBCOLLECTIONS.get(role, "Geometry/Body"), col["apx_id"])
    for owner in list(obj.users_collection):
        owner.objects.unlink(obj)
    target.objects.link(obj)


def recalculate_wheel(col, key):
    """Wheel centre, radius and width from the meshes assigned to it."""
    members = vscene.objects(col, wheel=key)
    spinning = [o for o in members if o.get("apx_role") == "tyre"] or \
               [o for o in members if o.get("apx_role") == "rim"] or members
    points = _points(spinning)
    if not len(points):
        return False
    lo, hi = points.min(0), points.max(0)
    centre = (lo + hi) / 2
    data = vscene.get_data(col)
    old = data.setdefault("wheels", {}).get(key, {})
    data["wheels"][key] = {
        "key": key, "center": [float(v) for v in centre],
        "radius": float(max(hi[1] - lo[1], hi[2] - lo[2]) / 2), "width": float(hi[0] - lo[0]),
        "rim_radius": old.get("rim_radius", 0.0), "confidence": 1.0, "source": "assigned by user"}
    vscene.set_data(col, data)
    return True


def recalculate_movable(col, key):
    members = vscene.objects(col, movable=key)
    data = vscene.get_data(col)
    movables = data.setdefault("movables", {})
    if not members:
        movables.pop(key, None)
    else:
        points = _points(members)
        kind = "door" if key.startswith("door") else key
        if key == "steering_wheel":
            lo, hi = points.min(0), points.max(0)
            pivot, axis, angle = tuple((lo + hi) / 2), (0.0, 0.92, 0.39), 0.0
        else:
            pivot, axis, angle = common.hinge_for(kind, points)
        movables[key] = {"key": key, "pivot": [float(v) for v in pivot], "axis": list(axis),
                         "open_angle": float(angle), "confidence": 1.0, "source": "assigned by user"}
    vscene.set_data(col, data)


def assign(col, objects, role=None, wheel=None, movable=None):
    """Reclassify meshes. None leaves a field unchanged, "" clears it."""
    objects = [o for o in objects if o.type == "MESH" and o.get("apx_id") == col["apx_id"]]
    if not objects:
        raise ValueError("Select meshes that belong to the active vehicle.")

    def apply():
        touched_wheels, touched_movables = set(), set()
        for obj in objects:
            touched_wheels.add(obj.get("apx_wheel", ""))
            touched_movables.add(obj.get("apx_movable", ""))
            if role is not None:
                obj["apx_role"] = role
                _move_to_collection(col, obj, role)
            if wheel is not None:
                obj["apx_wheel"] = wheel
                if wheel:
                    obj["apx_movable"] = ""
                    if obj.get("apx_role") not in WHEEL_ROLES:
                        obj["apx_role"] = "tyre"
                        _move_to_collection(col, obj, "tyre")
            if movable is not None:
                obj["apx_movable"] = movable
                if movable:
                    obj["apx_wheel"] = ""
            touched_wheels.add(obj.get("apx_wheel", ""))
            touched_movables.add(obj.get("apx_movable", ""))
        for key in touched_wheels & set(WHEEL_KEYS):
            recalculate_wheel(col, key)
        for key in touched_movables - {""}:
            recalculate_movable(col, key)

    _unrigged(col, apply)
    return len(objects)


def set_pivot(col, key, location, axis=None):
    """Move a hinge or wheel centre (e.g. to the 3D cursor)."""
    def apply():
        data = vscene.get_data(col)
        if key in WHEEL_KEYS:
            data["wheels"][key]["center"] = [float(v) for v in location]
            data["wheels"][key]["confidence"] = 1.0
        else:
            part = data["movables"][key]
            part["pivot"] = [float(v) for v in location]
            if axis is not None:
                part["axis"] = [float(v) for v in Vector(axis).normalized()]
            part["confidence"] = 1.0
        vscene.set_data(col, data)

    _unrigged(col, apply)


def set_light(col, objects, group):
    """Make meshes behave as a lamp of `group`, driven by the rig's channels."""
    from ..materials import pbr

    if group and group not in LIGHT_GROUPS:
        raise ValueError(f"Unknown light group {group}")

    def apply():
        for obj in objects:
            current = obj.active_material
            if current is None:
                continue
            original = current.get("apx_original") or current
            material = original.copy()
            material.name = f"{original.name[:40]}@{group or 'none'}"
            tree = material.node_tree if material.use_nodes else None
            if tree is None:
                material.use_nodes = True
                tree = material.node_tree
            bsdf = tree.nodes.get("APX_BSDF") or next(
                (n for n in tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
            if bsdf is None:
                continue
            bsdf.name = "APX_BSDF"
            for link in list(bsdf.inputs["Emission Strength"].links):
                tree.links.remove(link)
            bsdf.inputs["Emission Strength"].default_value = 0.0
            spec = json.loads(material.get("apx_spec", "{}")) or {"name": material.name, "category": "lens"}
            spec["light_group"] = group
            spec.setdefault("images", {})
            if group:
                attr = tree.nodes.new("ShaderNodeAttribute")
                attr.attribute_type, attr.attribute_name = "OBJECT", "apx_lit"
                power = tree.nodes.new("ShaderNodeMath")
                power.operation = "MULTIPLY"
                power.inputs[1].default_value = pbr.LAMP_POWER.get(group, 2.0)
                tree.links.new(attr.outputs["Fac"], power.inputs[0])
                tree.links.new(power.outputs[0], bsdf.inputs["Emission Strength"])
                colour = (1.0, 0.03, 0.01) if group in ("tail", "brake") else \
                    (1.0, 0.45, 0.02) if group.startswith("indicator") else (1.0, 0.95, 0.85)
                bsdf.inputs["Emission Color"].default_value = (*colour, 1.0)
            material["apx_spec"] = json.dumps(spec)
            material["apx_id"] = col["apx_id"]
            material["apx_category"] = material.get("apx_category", "lens")
            obj.active_material = material
            obj["apx_role"] = "light"
            _move_to_collection(col, obj, "light")

    _unrigged(col, apply)


def add_exhaust_at(col, location):
    from ..vfx import effects

    empty = effects.add_exhaust(col, location)
    data = vscene.get_data(col)
    data.setdefault("exhausts", []).append([float(v) for v in location])
    vscene.set_data(col, data)
    return empty


# ---- mapping presets ---------------------------------------------------------

def export_mapping(col):
    data = vscene.get_data(col)
    return {
        "apex_mapping": 1,
        "vehicle": data.get("vehicle_id", ""),
        "parts": {o.get("apx_source") or o.name.rsplit(".", 1)[0]:
                  [o.get("apx_role", "body"), o.get("apx_wheel", ""), o.get("apx_movable", "")]
                  for o in vscene.objects(col)},
        "wheels": data.get("wheels", {}),
        "movables": data.get("movables", {}),
    }


def apply_mapping(col, mapping):
    if mapping.get("apex_mapping") != 1:
        raise ValueError("Not an Apex Studio mapping preset.")
    matched = 0

    def apply():
        nonlocal matched
        for obj in vscene.objects(col):
            entry = mapping["parts"].get(obj.get("apx_source") or obj.name.rsplit(".", 1)[0])
            if entry:
                obj["apx_role"], obj["apx_wheel"], obj["apx_movable"] = entry
                _move_to_collection(col, obj, entry[0])
                matched += 1
        data = vscene.get_data(col)
        if mapping.get("vehicle") == data.get("vehicle_id"):
            data["wheels"] = mapping["wheels"]
            data["movables"] = mapping["movables"]
            vscene.set_data(col, data)
        else:
            for key in WHEEL_KEYS:
                recalculate_wheel(col, key)
            for key in MOVABLE_KEYS:
                recalculate_movable(col, key)

    _unrigged(col, apply)
    return matched
