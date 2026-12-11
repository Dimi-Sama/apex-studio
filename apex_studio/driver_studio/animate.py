# SPDX-License-Identifier: GPL-3.0-or-later
"""Turn the car's animation into driver actions, and bake them to ordinary keys."""
import hashlib
import json
import math

import bpy
import numpy as np
from mathutils import Quaternion

from ..animation import keys, sync
from ..core import scene as vscene
from ..rigging import interior
from . import binding, events

GENERATED = tuple(n for n in binding.WEIGHTS if n != "w_reach") + binding.MOTION + binding.STEER


def vehicle_of(context, root):
    col = vscene.collection_of(binding.info(root)["vehicle"], context.scene)
    if col is None or vscene.rig_of(col) is None:
        raise ValueError("The car of this character is gone or has no rig.")
    return col


def signature(col, start, end):
    """Changes when the car's keyed animation changes."""
    rig = vscene.rig_of(col)
    digest = hashlib.sha1(f"{start}:{end}".encode())
    action = rig.animation_data.action if rig.animation_data else None
    if action:
        for _holder, curves in keys.all_fcurves(action):
            for curve in sorted(curves, key=lambda c: (c.data_path, c.array_index)):
                digest.update(f"{curve.data_path}{curve.array_index}".encode())
                digest.update(",".join(f"{p.co.x:.2f}:{p.co.y:.4f}" for p in curve.keyframe_points).encode())
    return digest.hexdigest()[:16]


def is_stale(context, root):
    stored = root.get("apx_signature")
    if not stored:
        return False
    start, end, value = json.loads(stored)
    return signature(vehicle_of(context, root), start, end) != value


def generate(context, root, start, end, rows=None):
    """Key hand and foot transfers and body motion for [start, end]."""
    data = binding.info(root)
    col = vehicle_of(context, root)
    rows = rows or sync.sample_rows(context, col, start, end)
    fps = context.scene.render.fps / context.scene.render.fps_base
    frames = [r["frame"] for r in rows]
    times = [(f - frames[0]) / fps for f in frames]
    _speed, accel = sync._kinematics(rows, fps)
    options = data["options"]
    gain = options["lean_gain"]
    motion = events.body_motion(times, [r["position"] for r in rows], [r["heading"] for r in rows], accel,
                                [r["steer"] for r in rows], gain)
    tracks = dict(zip(("lean_roll", "lean_pitch", "look_yaw", "look_pitch"),
                      (motion["roll"], motion["pitch"], motion["look_yaw"], motion["look_pitch"])))
    counts = {"shifts": 0, "brake": 0, "clutch": 0, "handbrake": 0}
    if data["seat"] == "DRIVER":
        kind = interior.gear_settings(col)["type"]
        limbs = events.driving(
            times, [r["lever"] for r in rows], [int(round(r["gear_res"])) for r in rows],
            [r["clutch_res"] for r in rows], [max(r["brake_res"], r["brake_auto"]) for r in rows],
            [r["handbrake"] for r in rows], manual=kind in ("manual", "sequential"),
            has_lever="knob" in data["controls"], reach=options.get("shift_reach", 0.3),
            hold=options.get("shift_hold", 0.12), back=options.get("shift_return", 0.35))
        if "handbrake" not in data["controls"]:
            limbs["handbrake"] *= 0.0
        for name, key in (("knob", "w_knob"), ("handbrake", "w_handbrake"), ("brake", "w_brake"),
                          ("clutch", "w_clutch")):
            tracks[key] = limbs[name]
        for key, (roll, pitch) in data.get("shift_lean", {}).items():
            tracks["lean_roll"] = tracks["lean_roll"] + limbs[key] * roll
            tracks["lean_pitch"] = tracks["lean_pitch"] + limbs[key] * pitch
        style = options.get("steering_style", "REGRIP")
        regrips = 0
        if style == "REGRIP" and any("wheel_angle" in r for r in rows):
            shift = data["shift_hand"]
            away = {shift: np.maximum(limbs["knob"], limbs["handbrake"])}
            for side in "LR":  # a hand that rests elsewhere never holds the wheel
                one = options.get("hands") in ("ONE", "SILL")
                if one and f"wheel_{side}" not in binding.helpers_of(root):
                    away[side] = np.ones(len(times))
            hands = events.regrip(times, [r["wheel_angle"] for r in rows],
                                  math.radians(options["steer_limit"]), away)
            for side in "LR":
                tracks[f"turn_{side}"] = hands[side]["turn"]
                tracks[f"lift_{side}"] = hands[side]["lift"]
            tracks["keyed_wheel"] = np.ones(len(times))
            regrips = hands["count"]
        counts = {"regrips": regrips, "shifts": len(events.intervals(limbs["knob"] > 0.5, times)),
                  "brake": len(events.intervals(limbs["brake"] > 0.5, times)),
                  "clutch": len(events.intervals(limbs["clutch"] > 0.5, times)),
                  "handbrake": len(events.intervals(limbs["handbrake"] > 0.5, times))}
    else:
        tracks["look_yaw"] = tracks["look_yaw"] * 0.3
    for name, values in tracks.items():
        keys.write(root, keys.channel_path(name), frames, [float(v) for v in values])
    for name in ("turn_L", "turn_R", "lift_L", "lift_R", "keyed_wheel"):
        if name not in tracks and name in root:
            keys.remove(root, {keys.channel_path(name)}.__contains__)
            root[name] = 0.0
    root["apx_signature"] = json.dumps([start, end, signature(col, start, end)])
    root.update_tag()
    context.scene.frame_set(context.scene.frame_current)
    return counts


def clear(context, root):
    count = keys.remove(root, {keys.channel_path(n) for n in GENERATED}.__contains__)
    for name in GENERATED:
        root[name] = 0.0
    if "apx_signature" in root:
        del root["apx_signature"]
    root.update_tag()
    return count


def _driven(arm):
    """Pose bones the binding moves, parents first."""
    names = set()
    for bone in arm.pose.bones:
        for con in bone.constraints:
            if con.name.startswith(binding.PREFIX):
                names.add(bone.name)
                if con.type == "IK":
                    link = bone
                    for _ in range(con.chain_count):
                        names.add(link.name)
                        link = link.parent
    return sorted(names, key=lambda n: (len(arm.pose.bones[n].parent_recursive), n))


def _set_mute(arm, mute):
    for owner in [arm, *arm.pose.bones]:
        for con in owner.constraints:
            if con.name.startswith(binding.PREFIX):
                con.mute = mute


def bake(context, root, start, end):
    """Write the result as keys on the character, in a copy of its action."""
    return bake_all(context, [root], start, end)


def bake_all(context, roots, start, end):
    """Bake several characters in one pass over the timeline."""
    for root in roots:
        if root.get("apx_char") is None:
            raise ValueError("The character of this seat is gone.")
        if root.get("apx_baked"):
            unbake(context, root)
    scene = context.scene
    current = scene.frame_current
    frames = list(range(start, end + 1))
    jobs = [(root, root["apx_char"], _driven(root["apx_char"])) for root in roots]
    pose = [{n: [] for n in names} for _root, _arm, names in jobs]
    body = [[] for _ in jobs]
    with vscene.quiet(context):
        for frame in frames:
            scene.frame_set(frame)
            depsgraph = context.evaluated_depsgraph_get()
            for i, (_root, arm, names) in enumerate(jobs):
                ev = arm.evaluated_get(depsgraph)
                body[i].append(ev.matrix_world.decompose())
                for name in names:
                    bone = ev.pose.bones[name]
                    local = ev.convert_space(pose_bone=bone, matrix=bone.matrix, from_space="POSE", to_space="LOCAL")
                    pose[i][name].append(local.decompose())
    for i, (root, arm, names) in enumerate(jobs):
        _store(context, root, arm, names, frames, body[i], pose[i])
    scene.frame_set(current)
    return sum(len(names) for _root, _arm, names in jobs)


def _store(context, root, arm, names, frames, body, pose):
    anim = arm.animation_data_create()
    original = anim.action
    baked = original.copy() if original else None
    if baked is None:
        baked = bpy.data.actions.new(f"{arm.name}_ApexDrive")
    else:
        baked.name = f"{arm.name}_ApexDrive"
        original.use_fake_user = True
    anim.action = baked
    if baked.slots and anim.action_slot is None:
        anim.action_slot = baked.slots[0]
    transform = [list(arm.location), list(arm.rotation_euler), list(arm.rotation_quaternion), list(arm.scale)]
    _write(arm, "", arm.rotation_mode, frames, body)
    for name in names:
        _write(arm, f'pose.bones["{name}"].', arm.pose.bones[name].rotation_mode, frames, pose[name])
    _set_mute(arm, True)
    root["apx_baked"] = json.dumps({"original": original.name if original else "", "action": baked.name,
                                    "transform": transform, "range": [frames[0], frames[-1]]})
    arm.update_tag()


def _write(obj, prefix, mode, frames, transforms):
    places = [t[0] for t in transforms]
    for axis in range(3):
        keys.write(obj, f"{prefix}location", frames, [p[axis] for p in places], index=axis)
    if mode == "QUATERNION":
        path, values, previous = "rotation_quaternion", [], Quaternion()
        for item in transforms:
            q = item[1].copy()
            q.make_compatible(previous)
            values.append(q)
            previous = q
    elif mode == "AXIS_ANGLE":
        path, values = "rotation_axis_angle", []
        for item in transforms:
            axis, angle = item[1].to_axis_angle()
            values.append((angle, *axis))
    else:
        path, values, previous = "rotation_euler", [], None
        for item in transforms:
            e = item[1].to_euler(mode, previous) if previous else item[1].to_euler(mode)
            values.append(e)
            previous = e
    for axis in range(len(values[0])):
        keys.write(obj, prefix + path, frames, [v[axis] for v in values], index=axis)


def unbake(context, root):
    """Remove the baked action and go back to live constraints."""
    arm = root.get("apx_char")
    stored = json.loads(root.get("apx_baked", "{}") or "{}")
    if arm is None or not stored:
        return False
    anim = arm.animation_data_create()
    baked = bpy.data.actions.get(stored["action"])
    anim.action = bpy.data.actions.get(stored["original"]) if stored["original"] else None
    if anim.action is not None and anim.action.slots and anim.action_slot is None:
        anim.action_slot = anim.action.slots[0]
    if baked is not None:
        bpy.data.actions.remove(baked)
    location, euler, quaternion, scale = stored["transform"]
    arm.location, arm.rotation_euler, arm.rotation_quaternion, arm.scale = location, euler, quaternion, scale
    _set_mute(arm, False)
    del root["apx_baked"]
    arm.update_tag()
    context.view_layer.update()
    return True
