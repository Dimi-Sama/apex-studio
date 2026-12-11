# SPDX-License-Identifier: GPL-3.0-or-later
"""Driving paths in Blender: sampling the curve, markers, and keying the car."""
import json

import bpy
from mathutils import Vector
from mathutils.geometry import interpolate_bezier

from ..core import scene as vscene
from . import drive, keys, pathplan

MARKERS = "APX_PathMarkers"
COLORS = {"ACCEL": (0.15, 0.9, 0.25, 1.0), "SPEED": (0.2, 0.6, 1.0, 1.0), "DRIFT": (1.0, 0.45, 0.1, 1.0),
          "BRAKE": (1.0, 0.1, 0.1, 1.0), "STOP": (0.9, 0.9, 0.9, 1.0)}
OWNED = ("drift_angle", "handbrake", "smoke")


def events_of(curve):
    return json.loads(curve.get("apx_events", "[]"))


def store_events(curve, events):
    curve["apx_events"] = json.dumps(sorted(events, key=lambda e: (e["at"], e["id"])))


def check(curve):
    if curve is None or curve.type != "CURVE" or not curve.data.splines:
        raise ValueError("Draw or choose a driving path first.")
    spline = curve.data.splines[0]
    points = spline.bezier_points if spline.type == "BEZIER" else spline.points
    if len(points) < 2:
        raise ValueError("A path needs at least two points.")
    if curve.data.splines[0].calc_length() < 0.5:
        raise ValueError("The path is too short.")
    return spline


def polyline(curve, per_segment=48):
    """World-space points of the first spline."""
    spline = check(curve)
    world = curve.matrix_world
    if spline.type != "BEZIER":
        return [world @ Vector(p.co[:3]) for p in spline.points]
    points = list(spline.bezier_points)
    if spline.use_cyclic_u:
        points.append(points[0])
    out = []
    for a, b in zip(points, points[1:]):
        segment = interpolate_bezier(a.co, a.handle_right, b.handle_left, b.co, per_segment)
        out.extend(world @ p for p in segment[:-1])
    out.append(world @ points[-1].co)
    return out


def length_of(curve):
    line = polyline(curve)
    return sum((b - a).length for a, b in zip(line, line[1:]))


def point_at(line, u):
    lengths = [(b - a).length for a, b in zip(line, line[1:])]
    left = min(1.0, max(0.0, u)) * sum(lengths)
    for (a, b), size in zip(zip(line, line[1:]), lengths):
        if left <= size and size > 0:
            return a.lerp(b, left / size), (b - a).normalized()
        left -= size
    return line[-1], (line[-1] - line[-2]).normalized()


def label(e):
    if e["type"] == "ACCEL":
        how = f" in {e['seconds']:.1f} s" if e["seconds"] > 0 else ""
        return f"{e['id']} Accelerate to {e['speed']:.0f} km/h{how}"
    if e["type"] == "SPEED":
        return f"{e['id']} Speed {e['speed']:.0f} km/h"
    if e["type"] == "DRIFT":
        side = "left" if e["angle"] >= 0 else "right"
        return f"{e['id']} Drift {side} {abs(e['angle']):.0f}°"
    if e["type"] == "BRAKE":
        return f"{e['id']} Brake to {e['speed']:.0f} km/h"
    return f"{e['id']} Stop {e['hold']:.1f} s"


def refresh_markers(context, curve):
    """Rebuild the viewport markers of one path (they are never rendered)."""
    col = bpy.data.collections.get(MARKERS)
    if col is None:
        col = bpy.data.collections.new(MARKERS)
    if col.name not in context.scene.collection.children:
        context.scene.collection.children.link(col)
    for obj in list(col.objects):
        if obj.get("apx_marker_of") in (curve.name, None):
            bpy.data.objects.remove(obj)
    line = polyline(curve)

    def add(name, u, shape, color, size):
        point, direction = point_at(line, u)
        obj = bpy.data.objects.new(f"APX {name}", None)
        obj.empty_display_type, obj.empty_display_size, obj.color = shape, size, color
        obj.location = point + Vector((0, 0, 0.1))
        obj.rotation_euler = direction.to_track_quat("Z", "Y").to_euler()
        obj.show_name = obj.show_in_front = True
        obj.hide_render = True
        obj["apx_marker_of"] = curve.name
        col.objects.link(obj)

    add("Start", 0.0, "SINGLE_ARROW", (0.1, 1.0, 0.2, 1.0), 1.6)
    add("End", 1.0, "CUBE", (1.0, 0.2, 0.2, 1.0), 0.25)
    for u in (0.25, 0.5, 0.75):
        add(f"{int(u * 100)}%", u, "SINGLE_ARROW", (0.6, 0.6, 0.6, 1.0), 0.8)
    for e in events_of(curve):
        add(label(e), e["at"], "SPHERE", COLORS[e["type"]], 0.45)
        if e["type"] in pathplan.ZONES:
            add(f"{e['id']} end", e["end"], "CIRCLE", COLORS[e["type"]], 0.45)
    return len(col.objects)


def new_curve(context, col, points, closed=False, name="APX_Path"):
    data = bpy.data.curves.new(name, "CURVE")
    data.dimensions = "3D"
    obj = bpy.data.objects.new(name, data)
    obj["apx_path"] = col["apx_id"] if col else ""
    context.scene.collection.objects.link(obj)
    set_points(obj, points, closed)
    return obj


def clean_points(points, gap=0.5):
    """Drop points closer than `gap` to the one before (double clicks)."""
    out = []
    for p in points:
        if not out or (Vector(p) - Vector(out[-1])).length >= gap:
            out.append(Vector(p))
    return out


def set_points(obj, points, closed=False):
    data = obj.data
    data.splines.clear()
    points = clean_points(points)
    if not points:
        return
    spline = data.splines.new("BEZIER")
    spline.bezier_points.add(len(points) - 1)
    inverse = obj.matrix_world.inverted()
    for p, co in zip(spline.bezier_points, points):
        p.co = inverse @ co
        p.handle_left_type = p.handle_right_type = "AUTO"
    spline.use_cyclic_u = closed and len(points) > 2


def reverse_path(context, curve):
    spline = check(curve)
    if spline.type != "BEZIER":
        raise ValueError("Only Bezier paths can be reversed.")
    saved = [(p.co.copy(), p.handle_left.copy(), p.handle_right.copy(), p.handle_left_type, p.handle_right_type,
              p.tilt, p.radius) for p in spline.bezier_points]
    for p in spline.bezier_points:
        p.handle_left_type = p.handle_right_type = "FREE"
    for p, (co, left, right, left_type, right_type, tilt, radius) in zip(spline.bezier_points, reversed(saved)):
        p.co, p.handle_left, p.handle_right, p.tilt, p.radius = co, right, left, tilt, radius
        p.handle_left_type, p.handle_right_type = right_type, left_type
    store_events(curve, pathplan.reverse(events_of(curve)))
    curve.data.update_tag()
    context.view_layer.update()
    refresh_markers(context, curve)


def backup_action(rig):
    """Keep a copy of the car's animation before the first path drive replaces it."""
    anim = rig.animation_data
    if anim is None or anim.action is None or rig.get("apx_backup"):
        return None
    if not any(c.data_path.startswith('pose.bones["CTRL_Master"]')
               for _holder, curves in keys.all_fcurves(anim.action) for c in curves):
        return None
    copy = anim.action.copy()
    copy.name = f"{anim.action.name}_BeforePath"
    copy.use_fake_user = True
    rig["apx_backup"] = copy.name
    return copy


def drive_path(context, col, curve, start, settings, ground=None):
    """Key the car along `curve` with its events, then solve wheels, steering,
    gears and brakes. Returns a report with the last frame."""
    rig = vscene.rig_of(col)
    if rig is None:
        raise ValueError("Create the car's rig first.")
    check(curve)
    events = events_of(curve)
    settings.fps = context.scene.render.fps / context.scene.render.fps_base
    plan = pathplan.solve(length_of(curve), events, settings)
    end = start + len(plan["distance"]) - 1
    notes = pathplan.warnings(events, settings) + pathplan.short(length_of(curve), events, settings)

    owned = set(json.loads(rig.get("apx_path_channels", "[]")))
    keys.remove(rig, {keys.channel_path(n) for n in owned}.__contains__)
    for name in owned:
        rig[name] = 0.0
    backup_action(rig)
    drive.attach_path(context, col, curve, start, end)
    total = plan["distance"][-1] if plan["distance"][-1] > 0 else 1.0
    full = length_of(curve)
    frames = list(range(start, end + 1))
    path = keys.bone_path("CTRL_Master", f'constraints["{drive.PATH_CONSTRAINT}"].offset_factor')
    keys.write(rig, path, frames, [min(1.0, d / full) for d in plan["distance"]])
    written = []
    tracks = {"drift_angle": plan["drift"], "handbrake": plan["handbrake"], "smoke": plan["smoke"]}
    for name, values in tracks.items():
        if not any(values):
            continue
        from . import sync

        if sync.keyed(rig, name):
            notes.append(f"'{name}' already has your own keys: the path events did not touch it.")
            continue
        keys.write(rig, keys.channel_path(name), frames, values)
        written.append(name)
    rig["apx_path_channels"] = json.dumps(written)
    rig["apx_path_name"] = curve.name
    context.scene.frame_set(start)
    drive.solve(context, col, start, end, ground=ground)
    rig.update_tag()
    context.scene.frame_set(start)
    return {"start": start, "end": end, "length_m": round(full, 1), "driven_m": round(total, 1),
            "seconds": round(plan["duration"], 2), "top_kmh": round(max(plan["speed"]) * 3.6, 1),
            "warnings": notes}
