# SPDX-License-Identifier: GPL-3.0-or-later
"""Geometry helpers for interior parts and windows (no bpy)."""
from dataclasses import replace

import numpy as np

from ..core.vehicle import MovablePart

PEDAL_TRAVEL = {"pedal_throttle": 0.055, "pedal_brake": 0.05, "pedal_clutch": 0.09}
POPUP_ANGLE = -0.75
HANDBRAKE_ANGLE = -0.38


def components(positions, triangles):
    """Connected-component label per vertex (vertices split by UV seams are joined)."""
    _, merged = np.unique(np.round(positions, 4), axis=0, return_inverse=True)
    merged = merged.reshape(-1)
    parent = np.arange(merged.max() + 1)
    tris = merged[triangles]
    edges = np.vstack([tris[:, [0, 1]], tris[:, [1, 2]]])
    while True:  # vectorised label propagation
        a, b = parent[edges[:, 0]], parent[edges[:, 1]]
        low = np.minimum(a, b)
        if (a == b).all():
            break
        np.minimum.at(parent, a, low)
        np.minimum.at(parent, b, low)
        while True:
            jumped = parent[parent]
            if (jumped == parent).all():
                break
            parent = jumped
    return parent[merged]


def pedal_part(key, points, pivot=None, source="geometry estimate", confidence=0.6):
    """A pedal hinge. The pad moves forward (-Y) whether it hangs or stands."""
    lo, hi = points.min(0), points.max(0)
    if pivot is None:  # assume a hanging pedal pivoting above its pad
        pivot = (float((lo[0] + hi[0]) / 2), float(lo[1]), float(hi[2] + 0.08))
    pivot = np.asarray(pivot, dtype=float)
    far = np.linalg.norm(points - pivot, axis=1)
    pad = points[far >= np.percentile(far, 75)].mean(0)
    reach = max(0.08, float(np.linalg.norm(pad[1:] - pivot[1:])))
    side = -1.0 if pad[2] < pivot[2] else 1.0
    return MovablePart(key, tuple(map(float, pivot)), (1.0, 0.0, 0.0), side * PEDAL_TRAVEL[key] / reach,
                       confidence, source, kind="pedal")


def boot_weights(positions):
    """The gaiter round a lever: its rim stays put, its mouth follows the stick."""
    z = positions[:, 2]
    height = np.clip((z - z.min()) / max(float(np.ptp(z)), 1e-6), 0, 1)
    mouth = positions[z >= z.max() - 0.2 * np.ptp(z), :2].mean(0)
    radius = np.hypot(*(positions[:, :2] - mouth).T)
    inward = np.clip((radius.max() - radius) / max(0.75 * float(radius.max()), 1e-6), 0, 1)
    t = np.minimum(height, inward)
    return t * t * (3 - 2 * t)


def lever_weights(positions, bottom, knob):
    """0 at the base rising to 1 well below the knob, so a gear boot bends."""
    top = bottom + max(0.04, (knob - bottom) * 0.6)
    t = np.clip((positions[:, 2] - bottom) / (top - bottom), 0.0, 1.0)
    return t * t * (3 - 2 * t)


def lever_part(knob, bottom, source, confidence):
    knob = np.asarray(knob, dtype=float)
    pivot = (float(knob[0]), float(knob[1]), float(min(bottom, knob[2] - 0.17)))
    return MovablePart("shifter", pivot, (1.0, 0.0, 0.0), 0.0, confidence, source, kind="lever",
                       travel=float(knob[2] - pivot[2]))


def is_side_glass(points):
    """True for a pane facing sideways and large enough to be a drop window."""
    lo, hi = points.min(0), points.max(0)
    size = hi - lo
    if size[1] < 0.3 or size[2] < 0.12 or abs(lo[0] + hi[0]) / 2 < 0.35:
        return False
    return size[0] < 0.75 * size[1]


def _tuck(lowered, door_points, sill, side, cell=0.12, margin=0.03):
    """How far the lowered glass would stick out of the door, per patch of door."""
    outer = {}
    for p in door_points:
        key = (int(p[1] // cell), int(p[2] // cell))
        outer[key] = max(outer.get(key, -np.inf), side * p[0])
    worst = 0.0
    for p in lowered[lowered[:, 2] < sill]:
        limit = outer.get((int(p[1] // cell), int(p[2] // cell)))
        if limit is not None:
            worst = max(worst, side * p[0] - (limit - margin))
    return float(min(worst, 0.09))


def window_part(key, points, door_points, door_key):
    """A drop window: slides down in its own plane, no further than the door allows."""
    centre = points.mean(0)
    _, _, vt = np.linalg.svd(points - centre, full_matrices=False)
    normal = vt[2]
    down = np.array([0.0, 0.0, -1.0])
    down = down - down.dot(normal) * normal
    down /= np.linalg.norm(down)
    height = float(np.ptp(points @ down))
    room = height
    if door_points is not None and len(door_points):
        floor = float(np.percentile(door_points[:, 2], 1)) + 0.04
        room = max(0.0, (float(points[:, 2].min()) - floor) / max(0.2, -down[2]))
    travel = float(min(height * 0.97, room))
    if door_points is not None and len(door_points) and travel > 0:
        move = down * travel
        tuck = _tuck(points + move, door_points, float(points[:, 2].min()), np.sign(centre[0]) or 1.0)
        if tuck:  # lean inwards so the lowered glass stays behind the door skin
            move = move + np.array([-(np.sign(centre[0]) or 1.0) * tuck, 0.0, 0.0])
            travel = float(np.linalg.norm(move))
            down = move / travel
    confidence = 0.9 if travel > height * 0.7 else 0.55
    return MovablePart(key, tuple(map(float, centre)), tuple(map(float, normal)), 0.0, confidence,
                       "side glass geometry", kind="slide", travel=travel, direction=tuple(map(float, down)),
                       parent=door_key)


def slide_report(part, height):
    if part.travel < height * 0.7:
        return (f"{part.key}: opens only {part.travel:.2f} m of {height:.2f} m before the glass would show "
                "below the door; raise 'Travel' in the Interior panel if that is acceptable")
    return ""


def split_mesh(mesh, vertex_mask):
    """(selected, rest) as two meshes; either may be None."""
    inside = vertex_mask[mesh.triangles].all(axis=1)
    out = []
    for chosen in (inside, ~inside):
        triangles = mesh.triangles[chosen]
        if not len(triangles):
            out.append(None)
            continue
        used = np.unique(triangles)
        remap = np.zeros(len(mesh.positions), dtype=np.int64)
        remap[used] = np.arange(len(used))
        out.append(replace(mesh, positions=mesh.positions[used], triangles=remap[triangles],
                           normals=None if mesh.normals is None else mesh.normals[used],
                           uvs=[(n, uv[used]) for n, uv in mesh.uvs],
                           weights=None if mesh.weights is None else mesh.weights[used]))
    return tuple(out)


def pedal_islands(mesh):
    """Loose pedal-sized pieces of a combined mesh as [x, vertex mask], from the
    driver's left (+X) to right: clutch, brake, throttle in LHD and RHD cars."""
    labels = components(mesh.positions, mesh.triangles)
    islands = []
    for label in np.unique(labels):
        mask = labels == label
        p = mesh.positions[mask]
        if np.ptp(p[:, 0]) > 0.2 or np.ptp(p, axis=0).max() < 0.02:  # base plate or a bolt
            continue
        islands.append((float(p[:, 0].mean()), mask))
    islands.sort(key=lambda i: -i[0])
    clusters = []
    for x, mask in islands:
        if clusters and clusters[-1][0] - x < 0.055:
            clusters[-1][1] |= mask
        else:
            clusters.append([x, mask.copy()])
    return clusters


def split_pedals(asset, candidates, existing):
    """Assign pedal keys to islands of `candidates` meshes. `existing` maps key to
    the x position of pedals already identified by name."""
    found = {}
    for mesh in candidates:
        clusters = pedal_islands(mesh)
        if existing:  # fill the gaps next to the pedals the game named
            brake = existing.get("pedal_brake")
            if brake is None or "pedal_clutch" in existing:
                continue
            extra = [c for c in clusters if 0.07 < c[0] - brake < 0.25]
            keys = [("pedal_clutch", extra[0])] if extra else []
        elif len(clusters) == 3:
            keys = list(zip(("pedal_clutch", "pedal_brake", "pedal_throttle"), clusters))
        elif len(clusters) == 2:
            keys = list(zip(("pedal_brake", "pedal_throttle"), clusters))
        else:
            continue
        rest, before = mesh, len(found)
        for key, (_x, mask) in keys:
            mask_now = _remap_mask(mesh, rest, mask)
            piece, rest = split_mesh(rest, mask_now)
            if piece is None:
                break
            piece.name, piece.role, piece.movable = f"{mesh.name}.{key}", "pedal", key
            asset.meshes.append(piece)
            found.setdefault(key, []).append(piece)
            if rest is None:
                break
        if len(found) > before:
            asset.meshes.remove(mesh)
            if rest is not None:
                asset.meshes.append(rest)
    return found


def _remap_mask(original, current, mask):
    """Express a vertex mask of `original` on `current`, a subset of it."""
    if current is original:
        return mask
    chosen = {tuple(p) for p in np.round(original.positions[mask], 5)}
    return np.array([tuple(p) in chosen for p in np.round(current.positions, 5)])


def driver_anchors(asset):
    """Fill missing driver contact points from the parts that were found."""
    anchors, movables = asset.anchors, asset.movables
    wheel = movables.get("steering_wheel")
    if wheel is not None:
        centre = np.array(wheel.pivot)
        points = [m.positions for m in asset.meshes if m.movable == "steering_wheel"]
        radius = float(np.ptp(np.vstack(points)[:, 0]) / 2) if points else 0.17
        for side, sign in (("L", 1), ("R", -1)):
            anchors.setdefault(f"hand_wheel_{side}", tuple(map(float, centre + [sign * radius * 0.92, 0, 0.03])))
        anchors.setdefault("seat", (float(centre[0]), float(centre[1] + 0.55), float(centre[2] - 0.35)))
        anchors.setdefault("head", (float(centre[0]), float(centre[1] + 0.55), float(centre[2] + 0.28)))
    lever = movables.get("shifter")
    if lever is not None:
        anchors.setdefault("hand_knob", (lever.pivot[0], lever.pivot[1], lever.pivot[2] + lever.travel))
    brake = movables.get("handbrake")
    if brake is not None:
        points = np.vstack([m.positions for m in asset.meshes if m.movable == "handbrake"])
        tip = points[np.argmax(np.linalg.norm(points - np.array(brake.pivot), axis=1))]
        anchors.setdefault("hand_brake", tuple(map(float, tip)))
    for key in PEDAL_TRAVEL:
        if key in movables:
            points = np.vstack([m.positions for m in asset.meshes if m.movable == key])
            far = np.linalg.norm(points - np.array(movables[key].pivot), axis=1)
            anchors.setdefault(f"foot_{key.split('_')[1]}",
                               tuple(map(float, points[far >= np.percentile(far, 80)].mean(0))))
