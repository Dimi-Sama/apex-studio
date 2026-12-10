# SPDX-License-Identifier: GPL-3.0-or-later
"""Adopt a car already in the scene (FBX, OBJ, glTF...) as an Apex vehicle.

Import the file with Blender's own importer first, select its meshes, then
adopt them: they are oriented (-Y forward), scaled to metres, grounded and
their parts guessed from names and shapes. Guesses carry a confidence and can
be corrected in the Rig panel.
"""
import math
import re

import bpy
import numpy as np
from mathutils import Matrix, Vector

from ..core import scene as vscene
from ..core.vehicle import WHEEL_KEYS
from ..rigging import manual
from . import common

FORWARD_ROTATION = {"-Y": 0.0, "+Y": math.pi, "+X": -math.pi / 2, "-X": math.pi / 2}
_PART_NAMES = [("disc", r"disc|rotor"), ("caliper", r"caliper|calliper"), ("tyre", r"tyre|tire|pneu|gomma"),
               ("rim", r"rim|wheel(?!.*(steer|arch|well|house))|cerchio|jante|felge"),
               ("steering_wheel", r"steer.*wheel|steering"), ("door", r"door|portiera"),
               ("hood", r"hood|bonnet|cofano"), ("trunk", r"trunk|boot|tailgate|bagagli"),
               ("spoiler", r"spoiler|wing(?!.*mirror)"), ("glass", r"glass|window|windshield|windscreen"),
               ("light", r"head.?light|tail.?light|lamp|indicator|blinker|fog.?light|brake.?light"),
               ("exhaust", r"exhaust|muffler"), ("interior", r"interior|seat|dash|cockpit")]


def _bounds(points):
    return points.min(0), points.max(0)


def guess_scale(points):
    """Metres per unit, from a plausible car length of 3..7 m."""
    lo, hi = _bounds(points)
    length = float((hi - lo).max())
    for factor in (1.0, 0.01, 0.001, 0.0254, 0.1):
        if 2.5 <= length * factor <= 7.5:
            return factor
    return 4.3 / length if length > 0 else 1.0


def _name_of(obj):
    material = obj.active_material.name if obj.active_material else ""
    return f"{obj.name} {obj.parent.name if obj.parent else ''}".lower(), material.lower()


def _role(name):
    for role, pattern in _PART_NAMES:
        if re.search(pattern, name):
            return role
    return ""


def detect_wheels(boxes, extent):
    """boxes: {name: (lo, hi, role)} in vehicle space. Returns
    ({key: [names]}, {key: confidence})."""
    width = extent[1][0] - extent[0][0]
    candidates = []
    for name, (lo, hi, role) in boxes.items():
        size = hi - lo
        centre = (lo + hi) / 2
        diameter = max(size[1], size[2])
        if not 0.3 <= diameter <= 1.1 or min(size[1], size[2]) / diameter < 0.85:
            continue
        if size[0] > diameter * 0.8 or abs(centre[0]) < width * 0.25 or centre[2] > diameter:
            continue
        if role not in ("", "tyre", "rim"):
            continue
        candidates.append((diameter + (0.5 if role == "tyre" else 0.2 if role == "rim" else 0.0), name, centre))
    mid_y = np.median([c[2][1] for c in candidates]) if candidates else 0.0
    wheels, confidence = {}, {}
    for key in WHEEL_KEYS:
        quadrant = [c for c in candidates if (c[2][0] > 0) == key.endswith("L")
                    and (c[2][1] < mid_y) == key.startswith("F")]
        if not quadrant:
            continue
        _score, main, centre = max(quadrant, key=lambda c: c[0])
        lo, hi, role = boxes[main]
        radius = max(hi[1] - lo[1], hi[2] - lo[2]) / 2
        members = []
        for name, (blo, bhi, _brole) in boxes.items():
            c = (blo + bhi) / 2
            if (np.hypot(c[1] - centre[1], c[2] - centre[2]) < radius * 0.45 and abs(c[0] - centre[0]) < 0.3
                    and max(bhi[1] - blo[1], bhi[2] - blo[2]) <= radius * 2.05):
                members.append(name)
        wheels[key] = members
        confidence[key] = 0.85 if role in ("tyre", "rim") else 0.55
    return wheels, confidence


def adopt(context, objects, name="Imported Car", forward="-Y", scale=0.0):
    """Turn mesh `objects` into a vehicle collection. Returns (collection, report)."""
    meshes = [o for o in objects if o.type == "MESH" and not o.get("apx_id") and len(o.data.polygons)]
    if not meshes:
        raise ValueError("Select the car's mesh objects (ones that are not already an Apex vehicle).")
    context.view_layer.update()
    worlds = {o: o.matrix_world.copy() for o in meshes}
    report = []
    for obj in meshes:  # detach from the source hierarchy, keeping world transforms
        obj.parent = None
        obj.matrix_world = worlds[obj]
    context.view_layer.update()
    rotate = Matrix.Rotation(FORWARD_ROTATION[forward], 4, "Z")
    points = np.concatenate([vscene.world_points(o) for o in meshes])
    factor = scale or guess_scale(points)
    transform = rotate @ Matrix.Scale(factor, 4)
    for obj in meshes:
        obj.matrix_world = transform @ worlds[obj]
    context.view_layer.update()
    clouds = {o: vscene.world_points(o) for o in meshes}
    lo, hi = _bounds(np.concatenate(list(clouds.values())))
    shift = Vector((-(lo[0] + hi[0]) / 2, -(lo[1] + hi[1]) / 2, -lo[2]))
    for obj in meshes:
        obj.matrix_world = Matrix.Translation(shift) @ obj.matrix_world
        clouds[obj] = clouds[obj] + np.array(shift)
    context.view_layer.update()
    report.append(f"scale factor {factor:g}, forward axis {forward}")

    # bake transforms into mesh data so negative scales and odd pivots are gone
    for obj in meshes:
        matrix = obj.matrix_world.copy()
        if obj.data.users > 1:
            obj.data = obj.data.copy()
        low, high = _bounds(clouds[obj])
        origin = Vector((low + high) / 2)
        obj.data.transform(Matrix.Translation(-origin) @ matrix)
        if matrix.determinant() < 0:
            obj.data.flip_normals()
            report.append(f"{obj.name}: mirrored geometry normalised")
        obj.matrix_world = Matrix.Translation(origin)

    vid = vscene.new_id()
    col = bpy.data.collections.new(f"APEX_{name}.{vid}")
    context.scene.collection.children.link(col)
    col["apx_id"] = vid
    boxes, roles, materials_seen = {}, {}, set()
    for obj in meshes:
        object_name, material_name = _name_of(obj)
        role = _role(object_name) or _role(material_name)
        roles[obj.name] = role
        lo_, hi_ = _bounds(clouds[obj])
        boxes[obj.name] = (lo_, hi_, role)
    extent = _bounds(np.concatenate(list(clouds.values())))
    wheels, confidence = detect_wheels(boxes, extent)
    wheel_of = {n: k for k, names in wheels.items() for n in names}

    for obj in meshes:
        role = roles[obj.name]
        wheel = wheel_of.get(obj.name, "")
        movable = ""
        if wheel and role not in manual.WHEEL_ROLES:
            role = "tyre" if boxes[obj.name][1][2] - boxes[obj.name][0][2] > 0.5 else "rim"
        centre = clouds[obj].mean(0)
        if not wheel:
            if role in manual.WHEEL_ROLES:
                role = ""  # named like a wheel part but not at a wheel position
            if role == "door":
                movable = "door_L" if centre[0] > 0 else "door_R"
            elif role in ("hood", "trunk", "spoiler", "steering_wheel"):
                movable = role
        role = role or "body"
        for owner in list(obj.users_collection):
            owner.objects.unlink(obj)
        vscene.child_collection(col, vscene.SUBCOLLECTIONS.get(role, "Geometry/Body"), vid).objects.link(obj)
        obj["apx_id"], obj["apx_role"], obj["apx_wheel"], obj["apx_movable"] = vid, role, wheel, movable
        obj["apx_source"] = obj.name
        obj["apx_lit"], obj["apx_heat"] = 0.0, 0.0
        for slot in obj.material_slots:
            material = slot.material
            if material is None or material.name in materials_seen:
                continue
            materials_seen.add(material.name)
            category = common.category_from_name(material.name, "")
            if not category:
                category = {"tyre": "tyre", "rim": "rim", "glass": "glass", "disc": "disc",
                            "interior": "interior"}.get(role, "paint" if role in ("body", "door", "hood", "trunk")
                                                        else "generic")
            material["apx_category"] = category

    lo, hi = extent
    vscene.set_data(col, {
        "version": 1, "source_game": "GENERIC", "vehicle_id": name, "display_name": name, "manufacturer": "",
        "model": name, "year": 0, "skin": "", "lod": 0, "wheels": {}, "movables": {}, "exhausts": [],
        "paint_options": [], "steering_ratio": 14.0, "max_steer": 0.611,
        "bounds": [[float(v) for v in lo], [float(v) for v in hi]], "report": report,
    })
    for key in WHEEL_KEYS:
        if manual.recalculate_wheel(col, key):
            data = vscene.get_data(col)
            data["wheels"][key]["confidence"] = confidence.get(key, 0.5)
            data["wheels"][key]["source"] = "detected from geometry"
            vscene.set_data(col, data)
        else:
            report.append(f"Wheel {key} not found: assign it in the Rig panel.")
    for key in manual.MOVABLE_KEYS:
        manual.recalculate_movable(col, key)
    data = vscene.get_data(col)
    for part in data["movables"].values():
        part["confidence"], part["source"] = 0.6, "estimated from the mesh bounds"
    data["report"] = report
    vscene.set_data(col, data)
    return col, report
