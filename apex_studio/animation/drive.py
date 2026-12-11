# SPDX-License-Identifier: GPL-3.0-or-later
"""Driving assistant: solve wheels/suspension from the car's motion, drive
along Bezier paths and from speed keyframes."""
import math

import bpy
from mathutils import Matrix, Vector

from ..core import scene as vscene
from ..core.vehicle import WHEEL_KEYS
from . import keys, motion

SOLVED = ("dist_FL", "dist_FR", "dist_RL", "dist_RR", "speed", "accel", "steering_auto", "pitch_auto",
          "roll_auto", "brake_auto", "gear_auto", "rpm_auto", "susp_FL", "susp_FR", "susp_RL", "susp_RR")
PATH_CONSTRAINT = "APX_Path"


def settings_for(rig, col, scene, **overrides):
    data = vscene.get_data(col)
    s = motion.Settings(fps=scene.render.fps / scene.render.fps_base, wheelbase=data["rig"]["wheelbase"],
                        max_steer=data.get("max_steer") or 0.61)
    for k, v in overrides.items():
        setattr(s, k, v)
    return s


def _sample(context, rig, frames, ground=None):
    """Evaluate the rig at each frame: body trajectory and input channels."""
    with vscene.quiet(context, keep=() if ground is None or callable(ground) else (ground,)):
        return _read_frames(context, rig, frames, ground)


def _read_frames(context, rig, frames, ground):
    scene = context.scene
    current = scene.frame_current
    samples, hand, intensity, drift, wheel_world = [], [], [], [], []
    rest = {k: rig.data.bones[f"MCH_Steer_{k}"].head_local.copy() for k in WHEEL_KEYS}
    drift_rest = rig.data.bones["MCH_Drift"].matrix_local.inverted()
    for frame in frames:
        scene.frame_set(frame)
        pb = rig.pose.bones["MCH_Drift"]
        move = rig.matrix_world @ pb.matrix @ drift_rest  # rest space -> world
        origin = move @ Vector((0, 0, 0))
        facing = move.to_3x3() @ Vector((0, -1, 0))
        samples.append((origin.x, origin.y, math.atan2(facing.x, -facing.y)))
        hb = rig.pose.bones["CTRL_Handbrake"].location.z / 0.3
        hand.append(max(rig["handbrake"], hb))
        intensity.append(rig["suspension_intensity"])
        drift.append(rig["drift_angle"])
        wheel_world.append({k: move @ rest[k] for k in WHEEL_KEYS})
    contacts = None
    if callable(ground):  # road surfaces: hits(x, y) -> [(z, |normal z|)], several levels
        contacts = []
        for points in wheel_world:
            row = {}
            for k, p in points.items():
                # the surface at the wheel's own level, not a bridge above it
                found = [z for z, up in ground(p.x, p.y) if up > 0.5 and abs(z - p.z + rig[f"radius_{k}"]) < 0.8]
                row[k] = min(found, key=lambda z: abs(z - p.z + rig[f"radius_{k}"])) if found else None
            contacts.append(row)
    elif ground is not None:
        contacts = []
        depsgraph = context.evaluated_depsgraph_get()
        evaluated = ground.evaluated_get(depsgraph)
        inverse = evaluated.matrix_world.inverted()
        down = (inverse.to_3x3() @ Vector((0, 0, -1))).normalized()
        for points in wheel_world:
            row = {}
            for k, p in points.items():
                start = inverse @ (p + Vector((0, 0, 1.5)))
                hit, location, _n, _i = evaluated.ray_cast(start, down, distance=20.0)
                row[k] = (evaluated.matrix_world @ location).z if hit else None
            contacts.append(row)
    scene.frame_set(current)
    return samples, hand, intensity, drift, wheel_world, contacts


def _along_slope(distances, heights, samples):
    """Rolling distance measured on the slope, not on its shadow on the ground.
    Flat motion is returned unchanged."""
    out = list(distances[:1])
    for i in range(1, len(distances)):
        flat = math.hypot(samples[i][0] - samples[i - 1][0], samples[i][1] - samples[i - 1][1])
        rise = heights[i] - heights[i - 1]
        ratio = math.hypot(flat, rise) / flat if flat > 1e-4 and abs(rise) > 1e-5 else 1.0
        out.append(out[-1] + (distances[i] - distances[i - 1]) * min(ratio, 1.5))
    return out


def solve(context, col, start, end, ground=None, auto_steer=True, **overrides):
    """Compute wheel rotation, steering, weight transfer and engine channels for
    frames [start, end] from however CTRL_Master / CTRL_Drift are animated."""
    rig = vscene.rig_of(col)
    if rig is None:
        raise ValueError("Create the rig first.")
    frames = list(range(start, end + 1))
    # clear previous results so they cannot feed back into the sampling
    clear(col)
    s = settings_for(rig, col, context.scene, auto_steer=auto_steer, **overrides)
    samples, hand, intensity, drift, wheel_world, contacts = _sample(context, rig, frames, ground)
    offsets = {k: (rig.data.bones[f"MCH_Spin_{k}"].head_local.x, rig.data.bones[f"MCH_Spin_{k}"].head_local.y)
               for k in WHEEL_KEYS}
    result = motion.solve(samples, offsets, s, hand, intensity, drift)
    heights = [sum(p.z for p in points.values()) / len(points) for points in wheel_world]
    for k in WHEEL_KEYS:
        result[f"dist_{k}"] = _along_slope(result[f"dist_{k}"], heights, samples)
    if contacts:
        for k in WHEEL_KEYS:
            travel = []
            for i, row in enumerate(contacts):
                z = row[k]
                travel.append(0.0 if z is None else
                              max(-0.12, min(0.12, z + rig[f"radius_{k}"] - wheel_world[i][k].z)))
            result[f"susp_{k}"] = travel
    for name, values in result.items():
        keys.write(rig, keys.channel_path(name), frames, values)
    rig.update_tag()
    context.scene.frame_set(context.scene.frame_current)
    if "gear_res" in rig:  # shifts, clutch, rpm and lever follow the motion
        from . import sync

        sync.generate(context, col, start, end, getattr(col.apex, "shift_style", "SPORT") if
                      hasattr(col, "apex") else "SPORT")
    return result


def clear(col):
    """Remove solved channels only; hand-made keys are untouched."""
    rig = vscene.rig_of(col)
    if rig is None:
        return 0
    from . import sync

    sync.clear(col)
    paths = {keys.channel_path(n) for n in SOLVED}
    count = keys.remove(rig, paths.__contains__)
    if "auto_brake" in rig:
        rig["auto_brake"] = 0.0
    for name in SOLVED:
        rig[name] = 1.0 if name == "gear_auto" else (900.0 if name == "rpm_auto" else 0.0)
    rig.update_tag()
    return count


# ---- paths -----------------------------------------------------------------

def recentre(context, col):
    """Make the car's own origin the world origin again, so that a path alone
    decides where it is. Undoes a moved or turned rig object and Apply
    Transforms, which both offset the car from its path."""
    rig = vscene.rig_of(col)
    master = rig.data.bones["CTRL_Master"]
    applied = master.matrix_local.copy()  # identity unless transforms were applied
    changed = False
    if any(abs(applied[i][j] - (i == j)) > 1e-4 for i in range(4) for j in range(4)):
        back = applied.inverted()
        followers = [o for o in col.all_objects if o.parent == rig and o.parent_type == "OBJECT"]
        rig.data.transform(back)
        for obj in followers:
            obj.matrix_parent_inverse = back @ obj.matrix_parent_inverse
        changed = True
    scale = Matrix.LocRotScale(None, None, rig.matrix_world.to_scale())
    if rig.parent is not None or any(abs(rig.matrix_world[i][j] - scale[i][j]) > 1e-4
                                     for i in range(4) for j in range(4)):
        rig.parent = None
        rig.matrix_world = scale
        changed = True
    if changed:
        rig.data.update_tag()
        context.view_layer.update()
    return changed


def curve_length(curve_obj):
    spline = curve_obj.data.splines[0]
    return spline.calc_length() * max(curve_obj.matrix_world.to_scale())


def ease(t, kind):
    if kind == "EASE_IN":
        return t * t
    if kind == "EASE_OUT":
        return 1 - (1 - t) * (1 - t)
    if kind == "EASE_BOTH":
        return t * t * (3 - 2 * t)
    return t


def attach_path(context, col, curve_obj, start, end, reverse=False, easing="LINEAR",
                start_distance=0.0, distance=0.0):
    """Follow `curve_obj` from frame `start` to `end`. `distance` 0 = whole curve."""
    if curve_obj is None or curve_obj.type != "CURVE" or not curve_obj.data.splines:
        raise ValueError("Choose a Bezier curve to drive along.")
    rig = vscene.rig_of(col)
    if rig is None:
        raise ValueError("Create the rig first.")
    detach_path(col)
    recentre(context, col)
    master = rig.pose.bones["CTRL_Master"]
    master.location = (0, 0, 0)
    master.rotation_euler = (0, 0, 0)
    keys.remove(rig, lambda p: p.startswith('pose.bones["CTRL_Master"]'))
    curve_obj.data.use_path = True
    curve_obj.data.twist_mode = "Z_UP"
    con = master.constraints.new("FOLLOW_PATH")
    con.name = PATH_CONSTRAINT
    con.target = curve_obj
    con.use_curve_follow = True
    con.use_fixed_location = True
    con.forward_axis = "TRACK_NEGATIVE_Y"
    con.up_axis = "UP_Z"

    length = curve_length(curve_obj)
    f0 = min(1.0, start_distance / length) if length else 0.0
    f1 = 1.0 if distance <= 0 else min(1.0, f0 + distance / length)
    if reverse:  # back along the path, still facing the way the curve points
        f0, f1 = f1, f0
    frames = list(range(start, end + 1))
    span = max(1, end - start)
    values = [f0 + (f1 - f0) * ease((f - start) / span, easing) for f in frames]
    keys.write(rig, keys.bone_path("CTRL_Master", f'constraints["{PATH_CONSTRAINT}"].offset_factor'),
               frames, values)
    context.view_layer.update()
    return con


def detach_path(col):
    rig = vscene.rig_of(col)
    if rig is None:
        return
    master = rig.pose.bones["CTRL_Master"]
    con = master.constraints.get(PATH_CONSTRAINT)
    if con is not None:
        keys.remove(rig, lambda p: PATH_CONSTRAINT in p)
        master.constraints.remove(con)


def drive_from_speed(context, col, start, end):
    """Move CTRL_Master forward by integrating the keyed speed_target channel and
    the CTRL_Speed slider, turning with the keyed Steering channel."""
    rig = vscene.rig_of(col)
    if rig is None:
        raise ValueError("Create the rig first.")
    if PATH_CONSTRAINT in rig.pose.bones["CTRL_Master"].constraints:
        raise ValueError("The car is on a path; detach it before driving from speed.")
    scene = context.scene
    data = vscene.get_data(col)
    wheelbase, max_steer = data["rig"]["wheelbase"], data.get("max_steer") or 0.61
    current = scene.frame_current
    frames = list(range(start, end + 1))
    inputs = []
    for frame in frames:
        scene.frame_set(frame)
        slider = rig.pose.bones["CTRL_Speed"].location.z / 0.3 * (200 / 3.6)
        inputs.append((rig["speed_target"] + slider, max(-1.0, min(1.0, rig["steering"])) * max_steer))
    scene.frame_set(start)
    master = rig.pose.bones["CTRL_Master"]
    x, y, yaw = master.location.x, master.location.y, master.rotation_euler.z
    dt = scene.render.fps_base / scene.render.fps
    xs, ys, yaws = [x], [y], [yaw]
    for speed, steer in inputs[1:]:
        yaw += speed * math.tan(steer) / wheelbase * dt
        x += math.sin(yaw) * speed * dt
        y += -math.cos(yaw) * speed * dt
        xs.append(x), ys.append(y), yaws.append(yaw)
    keys.write(rig, keys.bone_path("CTRL_Master", "location"), frames, xs, index=0)
    keys.write(rig, keys.bone_path("CTRL_Master", "location"), frames, ys, index=1)
    keys.write(rig, keys.bone_path("CTRL_Master", "rotation_euler"), frames, yaws, index=2)
    scene.frame_set(current)


def bake(context, col, start, end, selected_only=False):
    """Bake constraint/driver results of the controllers to plain keyframes."""
    rig = vscene.rig_of(col)
    scene = context.scene
    names = [b.name for b in rig.pose.bones if not selected_only or b.select]
    if not selected_only:
        names = [n for n in names if n.startswith(("CTRL_", "MCH_"))]
    current = scene.frame_current
    frames = list(range(start, end + 1))
    tracks = {n: [] for n in names}
    for frame in frames:
        scene.frame_set(frame)
        for n in names:
            pb = rig.pose.bones[n]
            local = rig.convert_space(pose_bone=pb, matrix=pb.matrix, from_space="POSE", to_space="LOCAL")
            tracks[n].append((local.to_translation(), local.to_euler("XYZ")))
    # drivers and constraints must not apply on top of the baked values
    anim = rig.animation_data
    for fcurve in list(anim.drivers):
        if any(fcurve.data_path.startswith(f'pose.bones["{n}"]') for n in names):
            anim.drivers.remove(fcurve)
    for n in names:
        pb = rig.pose.bones[n]
        for con in list(pb.constraints):
            if con.name in (PATH_CONSTRAINT, "APX_Limit"):
                pb.constraints.remove(con)
    keys.remove(rig, lambda p: PATH_CONSTRAINT in p)
    for n, values in tracks.items():
        for i in range(3):
            keys.write(rig, keys.bone_path(n, "location"), frames, [v[0][i] for v in values], index=i)
            previous, unwrapped = None, []
            for v in values:
                a = v[1][i]
                if previous is not None:
                    a += round((previous - a) / (2 * math.pi)) * 2 * math.pi
                unwrapped.append(a)
                previous = a
            keys.write(rig, keys.bone_path(n, "rotation_euler"), frames, unwrapped, index=i)
    rig["apx_baked"] = True
    scene.frame_set(current)
    return len(names)


def push_to_nla(col, name="APEX Drive"):
    """Move the current action to an NLA track so new keys layer on top."""
    rig = vscene.rig_of(col)
    anim = rig.animation_data if rig else None
    if anim is None or anim.action is None:
        raise ValueError("There is no animation to push down.")
    action = anim.action
    track = anim.nla_tracks.new()
    track.name = name
    track.strips.new(action.name, int(action.frame_range[0]), action)
    anim.action = None


def make_demo_path(context, col, kind="S"):
    """A starter Bezier path from the car's position, to be edited by the user."""
    curve = bpy.data.curves.new("APX_Path", "CURVE")
    curve.dimensions = "3D"
    spline = curve.splines.new("BEZIER")
    points = {"S": [(0, 0), (0, -14), (6, -28), (6, -44)],
              "CORNER": [(0, 0), (0, -18), (12, -30), (30, -30)],
              "STRAIGHT": [(0, 0), (0, -20), (0, -40), (0, -60)]}[kind]
    spline.bezier_points.add(len(points) - 1)
    for p, (x, y) in zip(spline.bezier_points, points):
        p.co = (x, y, 0)
        p.handle_left_type = p.handle_right_type = "AUTO"
    obj = bpy.data.objects.new("APX_Path", curve)
    obj["apx_path"] = col["apx_id"]
    context.scene.collection.objects.link(obj)
    return obj
