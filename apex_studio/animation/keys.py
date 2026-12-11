# SPDX-License-Identifier: GPL-3.0-or-later
"""Fast keyframe writing that works with slotted actions (4.4+)."""
import bpy


def action_of(obj):
    anim = obj.animation_data_create()
    if anim.action is None:
        anim.action = bpy.data.actions.new(f"{obj.name}_Action")
    return anim.action


def fcurve(obj, data_path, index=0):
    return action_of(obj).fcurve_ensure_for_datablock(obj, data_path, index=index)


def write(obj, data_path, frames, values, index=0, interpolation="LINEAR", clear=True):
    """Write many keys at once. With `clear`, replace keys inside the written range."""
    curve = fcurve(obj, data_path, index)
    if clear and frames:
        lo, hi = min(frames) - 0.5, max(frames) + 0.5
        for point in reversed([p for p in curve.keyframe_points if lo <= p.co.x <= hi]):
            curve.keyframe_points.remove(point, fast=True)
    for frame, value in zip(frames, values):
        point = curve.keyframe_points.insert(frame, value, options={"FAST"})
        point.interpolation = interpolation
    curve.keyframe_points.sort()
    curve.update()
    return curve


def channel_path(name):
    return f'["{name}"]'


def bone_path(bone, prop):
    return f'pose.bones["{bone}"].{prop}'


def all_fcurves(action):
    if hasattr(action, "layers") and action.layers:
        for layer in action.layers:
            for strip in layer.strips:
                for bag in strip.channelbags:
                    yield bag, list(bag.fcurves)
    else:
        yield action, list(action.fcurves)


def remove(obj, predicate):
    """Delete fcurves whose data_path satisfies `predicate`; returns the count."""
    anim = obj.animation_data
    if anim is None or anim.action is None:
        return 0
    count = 0
    for holder, curves in all_fcurves(anim.action):
        for curve in curves:
            if predicate(curve.data_path):
                holder.fcurves.remove(curve)
                count += 1
    return count


def step(owner, path):
    """Make every key of `path` hold until the next one."""
    anim = owner.animation_data
    if anim is None or anim.action is None:
        return
    for _holder, curves in all_fcurves(anim.action):
        for curve in curves:
            if curve.data_path == path:
                for point in curve.keyframe_points:
                    point.interpolation = "CONSTANT"
                curve.update()
