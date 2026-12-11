# SPDX-License-Identifier: GPL-3.0-or-later
"""Where things are inside a car, in its own space (Z up, forward -Y, left +X)."""
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

from ..core import scene as vscene

SEATS = ("DRIVER", "PASSENGER", "REAR_LEFT", "REAR_RIGHT")
PEDAL_ROLE = {"throttle": "pedal_throttle", "brake": "pedal_brake", "clutch": "pedal_clutch"}


def _rest_matrix(rig, obj):
    """World matrix of a car mesh as if the rig were at rest, in car space."""
    inverse = rig.matrix_world.inverted()
    if obj.parent == rig and obj.parent_type == "BONE" and obj.parent_bone in rig.pose.bones:
        pose = rig.pose.bones[obj.parent_bone]
        move = pose.matrix @ pose.bone.matrix_local.inverted()
        return move.inverted() @ inverse @ obj.matrix_world
    return inverse @ obj.matrix_world


def mesh_points(rig, obj):
    mesh = obj.data
    co = np.empty(len(mesh.vertices) * 3, dtype=np.float32)
    mesh.vertices.foreach_get("co", co)
    matrix = np.array(_rest_matrix(rig, obj))
    # rounded so that moving or turning the car cannot change what a ray along an edge hits
    return np.round(co.reshape(-1, 3) @ matrix[:3, :3].T + matrix[:3, 3], 4)


def tree(col, skip_glass=False):
    """BVH of the car body and interior at rest."""
    rig = vscene.rig_of(col)
    verts, polys = [], []
    for obj in vscene.objects(col):
        movable, role = obj.get("apx_movable", ""), obj.get("apx_role", "")
        if obj.get("apx_wheel") or movable in ("steering_wheel", "shifter", "handbrake") \
                or movable.startswith("pedal") or role == "collision" or (skip_glass and role == "glass"):
            continue
        points = mesh_points(rig, obj)
        base = len(verts)
        verts.extend(points.tolist())
        mesh = obj.data
        mesh.calc_loop_triangles()
        polys.extend([[base + i for i in t.vertices] for t in mesh.loop_triangles])
    return BVHTree.FromPolygons(verts, polys)


def _ray(bvh, origin, direction, reach=3.0):
    hit = bvh.ray_cast(Vector(origin), Vector(direction), reach)[0]
    return None if hit is None else np.array(hit)


def wheel(col):
    """Centre of the rim, axis toward the driver and radius."""
    data = vscene.get_data(col)
    part = data.get("movables", {}).get("steering_wheel")
    rig = vscene.rig_of(col)
    objects = vscene.objects(col, movable="steering_wheel")
    if part is None or not objects:
        return None
    axis = np.array(part["axis"], float)
    if axis[1] < 0:
        axis = -axis
    axis /= np.linalg.norm(axis)
    pivot = np.array(part["pivot"], float)
    points = np.vstack([mesh_points(rig, o) for o in objects]) - pivot
    along = points @ axis
    radial = np.linalg.norm(points - np.outer(along, axis), axis=1)
    radius = float(np.percentile(radial, 98))
    rim = radial > radius * 0.85
    return {"pivot": pivot, "centre": pivot + axis * float(along[rim].mean()), "axis": axis,
            "radius": radius - 0.012}


def _cushion(bvh, x, y_from, y_to, below, above):
    """Seat surface: ray down along the car at x; returns (y, z) samples."""
    out = []
    for y in np.arange(y_from, y_to, 0.04):
        hit = _ray(bvh, (x, y, above), (0, 0, -1), above - below)
        if hit is not None:
            out.append((y, hit[2]))
    return out


def seat(col, name, bvh=None, steering=None):
    """The pelvis point and surroundings of a seat, measured from the geometry."""
    data = vscene.get_data(col)
    steering = steering or wheel(col)
    bvh = bvh or tree(col)
    if steering is None:
        raise ValueError("This car has no detected steering wheel: seats cannot be located.")
    centre = steering["pivot"]
    side = 1.0 if centre[0] >= 0 else -1.0
    x = float(centre[0])
    if name in ("PASSENGER", "REAR_RIGHT"):
        x = -x
    if name.startswith("REAR"):
        x = abs(centre[0]) * (1 if name == "REAR_LEFT" else -1)
    rear = name.startswith("REAR")
    y0 = centre[1] + (1.0 if rear else 0.25)
    samples = _cushion(bvh, x, y0, y0 + 0.65, centre[2] - 0.75, centre[2] - 0.06)
    confidence, note = 0.8, ""
    if len(samples) >= 4:
        heights = np.array([z for _, z in samples])
        low = float(np.percentile(heights, 25))
        flat = [(y, z) for y, z in samples if z < low + 0.07]
        cushion = float(np.median([z for _, z in flat]))
        around = float(np.mean([y for y, _ in flat]))
    else:
        cushion, around = centre[2] - 0.45, centre[1] + (1.35 if rear else 0.5)
        confidence, note = 0.2, "no seat surface found: position is a guess"
    back = _ray(bvh, (x, around - 0.1, cushion + 0.28), (0, 1, 0), 1.0)
    if back is not None:
        y = float(back[1]) - 0.13
    else:
        y, confidence, note = around + 0.05, min(confidence, 0.4), note or "no backrest found"
    point = np.array((x, y, cushion + 0.09))
    roof = _ray(bvh, (x, y + 0.1, cushion + 0.4), (0, 0, 1), 1.5)
    floor = _ray(bvh, (x, centre[1] - 0.05, centre[2] - 0.15), (0, 0, -1), 1.2)
    wall = _ray(bvh, (x, y - 0.1, cushion + 0.32), (1 if x >= 0 else -1, 0, 0), 0.8)
    if rear:
        front = _ray(bvh, (x, y, cushion + 0.1), (0, -1, 0), 1.2)
        if confidence < 0.5 or y - centre[1] < 0.9 or front is None:
            raise ValueError("No usable rear seat was found in this car.")
    capability = data.get("seats")
    if capability is not None and name not in capability:
        raise ValueError(f"This car has no {name.lower().replace('_', ' ')} seat.")
    return {"name": name, "point": point, "cushion": cushion,
            "roof": None if roof is None else float(roof[2]),
            "floor": float(floor[2]) if floor is not None else float(cushion - 0.25),
            "wall": float(wall[0]) if wall is not None else x + (0.35 if x >= 0 else -0.35),
            "outer": 1.0 if x >= 0 else -1.0, "wheel_side": side,
            "confidence": round(confidence, 2), "note": note}


def pedals(col, floor, steering):
    """Pedal faces. Pedals the model does not have are virtual targets."""
    data = vscene.get_data(col)
    anchors = data.get("anchors", {})
    rig = vscene.rig_of(col)
    found = {}
    for short, key in PEDAL_ROLE.items():
        objects = vscene.objects(col, movable=key)
        if not objects:
            continue
        place = anchors.get(f"foot_{short}")
        if place is None:
            points = np.vstack([mesh_points(rig, o) for o in objects])
            place = points[points[:, 2] <= np.percentile(points[:, 2], 40)].mean(0)
        found[short] = {"point": np.array(place, float), "virtual": False}
    base = steering["pivot"]
    reference = next(iter(found.values()))["point"] if found else \
        np.array((base[0], base[1] - 0.2, floor + 0.12))
    offsets = {"throttle": -0.12, "brake": 0.01, "clutch": 0.13}
    for short, dx in offsets.items():
        if short not in found:
            point = np.array((base[0] + dx, reference[1], reference[2]))
            found[short] = {"point": point, "virtual": True}
    return found


def controls(col):
    """Gear knob and handbrake grips, when the car really has them."""
    data = vscene.get_data(col)
    anchors, movables = data.get("anchors", {}), data.get("movables", {})
    out = {}
    if vscene.objects(col, movable="shifter") and "shifter" in movables:
        lever = movables["shifter"]
        place = anchors.get("hand_knob") or (lever["pivot"][0], lever["pivot"][1],
                                             lever["pivot"][2] + lever["travel"])
        out["knob"] = np.array(place, float)
    if vscene.objects(col, movable="handbrake") and "hand_brake" in anchors:
        out["handbrake"] = np.array(anchors["hand_brake"], float)
    return out
