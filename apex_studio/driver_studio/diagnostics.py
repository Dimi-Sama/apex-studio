# SPDX-License-Identifier: GPL-3.0-or-later
"""Estimated clipping and rig problems. These are warnings, not proof."""
import numpy as np
from mathutils import Vector

from ..core import scene as vscene
from . import animate, binding, cabin, character

SEGMENTS = (("torso", "pelvis", "head"), ("head", "head", None),
            ("arm", "upper_arm", "forearm"), ("arm", "forearm", "hand"), ("hand", "hand", None),
            ("leg", "thigh", "shin"), ("leg", "shin", "foot"), ("foot", "foot", "toe"))


def _segments(arm, mapping):
    out = []
    for region, a, b in SEGMENTS:
        for side in ("_L", "_R") if f"{a}_L" in mapping.roles else ("",):
            first = mapping.roles.get(a + side)
            if not first:
                continue
            start = arm.matrix_world @ arm.pose.bones[first].head
            second = mapping.roles.get(b + side) if b else None
            end = arm.matrix_world @ arm.pose.bones[second].head if second else \
                arm.matrix_world @ arm.pose.bones[first].tail
            out.append((region, np.array(start), np.array(end)))
    return out


def _count(context, arm, col, rig, bvh, meshes, samples):
    depsgraph = context.evaluated_depsgraph_get()
    ev_arm = arm.evaluated_get(depsgraph)
    segments = _segments(ev_arm, character.mapping_of(arm))
    body = rig.evaluated_get(depsgraph)
    pose = body.pose.bones["MCH_Body"]
    to_rest = np.array((body.matrix_world @ pose.matrix @ pose.bone.matrix_local.inverted()).inverted())
    starts = np.array([s[1] for s in segments])
    spans = np.array([s[2] - s[1] for s in segments])
    lengths = np.maximum((spans**2).sum(1), 1e-9)
    total, outside = {}, {}
    count = sum(len(m.data.vertices) for m in meshes) or 1
    for obj in meshes:
        ev = obj.evaluated_get(depsgraph)
        mesh = ev.to_mesh()
        co = np.empty(len(mesh.vertices) * 3, dtype=np.float32)
        mesh.vertices.foreach_get("co", co)
        matrix = np.array(ev.matrix_world)
        step = max(1, len(mesh.vertices) // max(1, int(samples * len(obj.data.vertices) / count)))
        points = co.reshape(-1, 3)[::step] @ matrix[:3, :3].T + matrix[:3, 3]
        ev.to_mesh_clear()
        for point in points:
            t = np.clip(((point - starts) * spans).sum(1) / lengths, 0, 1)
            near = starts + spans * t[:, None]
            i = int(np.argmin(((near - point)**2).sum(1)))
            a = near[i] @ to_rest[:3, :3].T + to_rest[:3, 3]
            b = point @ to_rest[:3, :3].T + to_rest[:3, 3]
            d = Vector(b - a)
            region = segments[i][0]
            total[region] = total.get(region, 0) + 1
            if d.length > 0.03 and bvh.ray_cast(Vector(a), d.normalized(), d.length - 0.015)[0] is not None:
                outside[region] = outside.get(region, 0) + 1
    return total, outside


def clipping(context, root, samples=2500):
    """Share of each body region's surface that lies beyond a car surface, seen
    from the skeleton. Thin parts and hanging accessories are over-counted."""
    arm = root["apx_char"]
    col = animate.vehicle_of(context, root)
    rig = vscene.rig_of(col)
    bvh = cabin.tree(col)
    meshes = [m for m in character.meshes_of(arm) if m.visible_get() and not m.hide_render
              and "weapon" not in m.name.lower()]
    # outline and shading modifiers may turn the mesh into instances: measure without them
    muted = [x for m in meshes for x in m.modifiers if x.type != "ARMATURE" and x.show_viewport]
    for modifier in muted:
        modifier.show_viewport = False
    context.view_layer.update()
    try:
        total, outside = _count(context, arm, col, rig, bvh, meshes, samples)
    finally:
        for modifier in muted:
            modifier.show_viewport = True
    return {r: round(outside.get(r, 0) / n, 3) for r, n in total.items()}


def warnings(context, root):
    """Plain sentences about one seated character."""
    data = binding.info(root)
    arm = root.get("apx_char")
    if arm is None:
        return ["The character of this seat was deleted."]
    out = []
    report = data["report"]
    if report["unreachable"]:
        out.append("Cannot reach: " + ", ".join(report["unreachable"]))
    if report["seat_confidence"] < 0.5:
        out.append(f"Seat position uncertain ({report['seat_note']})")
    if report["head_clearance"] is not None and report["head_clearance"] < 0.0:
        out.append(f"Head goes {-report['head_clearance'] * 100:.0f} cm through the roof")
    if data["virtual_pedals"]:
        out.append("No pedal geometry, feet use virtual targets: " + ", ".join(data["virtual_pedals"]))
    if data["seat"] == "DRIVER" and "knob" not in data["controls"]:
        out.append("No gear lever in this car: shifts are not acted out")
    if data["family"] != "RIGIFY":
        out.append("Generic rig: IK was added to the deform bones; check elbows and knees")
    if any("weapon" in m.name.lower() and not m.hide_render for m in character.meshes_of(arm)):
        out.append("The character has a visible weapon mesh")
    scripted = 0
    if arm.animation_data:
        scripted = sum(1 for c in arm.animation_data.drivers
                       if c.driver.type == "SCRIPTED" and not c.driver.is_simple_expression)
    if scripted:
        out.append(f"{scripted} drivers of the character need script execution (usually face controls)")
    if animate.is_stale(context, root):
        out.append("The car's animation changed: update the driver animation")
    return out
