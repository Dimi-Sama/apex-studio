# SPDX-License-Identifier: GPL-3.0-or-later
"""Sample a rig into the shared VehicleState and generate drivetrain channels
(gear shifts, clutch, throttle, rpm, lever motion) as ordinary keyframes."""
import json
import math

from mathutils import Vector

from ..core import scene as vscene
from ..core.vehicle import WHEEL_KEYS
from ..rigging import interior
from . import drivetrain, gearbox, keys, state

GENERATED = ("gear_auto", "rpm_auto", "throttle_auto", "clutch_auto", "lever_x_auto", "lever_y_auto")
READ = ("gear", "gear_auto", "rpm", "rpm_auto", "throttle", "throttle_auto", "brake", "brake_auto", "brake_res",
        "clutch", "clutch_res", "gear_res", "rpm_res", "throttle_res", "handbrake", "steering", "steering_auto",
        "engine_running", "exhaust_flame", "exhaust_flame_auto", "smoke", "wheel_spin", "wheel_spin_front",
        "dist_FL", "dist_FR", "dist_RL", "dist_RR", "window_FL", "window_FR", "window_RL", "window_RR",
        "headlights_up", "drift_angle", "lights_indicator_l", "lights_indicator_r", "lights_hazard")


def keyed(rig, name):
    anim = rig.animation_data
    if anim is None or anim.action is None:
        return False
    path = keys.channel_path(name)
    return any(c.data_path == path for _holder, curves in keys.all_fcurves(anim.action) for c in curves)


def engine_settings(col):
    data = vscene.get_data(col)
    s = data.get("engine_settings", {})
    return float(s.get("idle", 900.0)), float(s.get("redline", 7200.0))


def box_for(col, rig):
    idle, redline = engine_settings(col)
    gears = interior.gear_settings(col)["gears"]
    radius = (rig.get("radius_RL", 0.31) + rig.get("radius_RR", 0.31)) / 2
    return drivetrain.Box(speeds=gears, wheel_radius=radius, idle=idle, redline=redline)


def sample_rows(context, col, start, end):
    with vscene.quiet(context):
        return _read_rows(context, col, start, end)


def _read_rows(context, col, start, end):
    """Evaluate the rig frame by frame."""
    scene = context.scene
    rig = vscene.rig_of(col)
    if rig is None:
        raise ValueError("Create the rig first.")
    data = vscene.get_data(col)
    max_steer = data.get("max_steer") or 0.61
    movables = [f"open_{k}" for k in data.get("movables", {}) if k.startswith(("door", "hood", "trunk"))]
    rest = {k: rig.data.bones[f"MCH_Spin_{k}"].head_local.copy() for k in WHEEL_KEYS}
    steer_rest = {k: rig.data.bones[f"MCH_Steer_{k}"].matrix_local.inverted() for k in WHEEL_KEYS}
    drift_rest = rig.data.bones["MCH_Drift"].matrix_local.inverted()
    current, rows = scene.frame_current, []
    rig.update_tag()  # values set by scripts must reach the evaluated copy
    for frame in range(start, end + 1):
        scene.frame_set(frame)
        depsgraph = context.evaluated_depsgraph_get()
        ev = rig.evaluated_get(depsgraph)
        row = {n: float(ev.get(n, 0.0)) for n in READ}
        row.update({n: float(ev.get(n, 0.0)) for n in movables})
        row["frame"] = frame
        move = ev.matrix_world @ ev.pose.bones["MCH_Drift"].matrix @ drift_rest
        origin = move @ Vector((0, 0, 0))
        facing = (move.to_3x3() @ Vector((0, -1, 0))).normalized()
        row["position"] = (origin.x, origin.y, origin.z)
        row["facing"] = (facing.x, facing.y, facing.z)
        row["heading"] = (facing.x, facing.y)
        row["contact"] = {}
        for k in WHEEL_KEYS:
            centre = ev.matrix_world @ ev.pose.bones[f"MCH_Steer_{k}"].matrix @ steer_rest[k] @ rest[k]
            row["contact"][k] = (centre.x, centre.y, centre.z - rig[f"radius_{k}"])
        spin = {"F": row["wheel_spin_front"], "R": row["wheel_spin"]}
        row["roll"] = {k: row[f"dist_{k}"] + spin[k[0]] for k in WHEEL_KEYS}
        wheel = ev.pose.bones["CTRL_Steering"].rotation_euler.z
        angle = (row["steering"] + row["steering_auto"]) * max_steer + wheel
        row["steer"] = max(-max_steer, min(max_steer, angle))
        row["handbrake"] = max(row["handbrake"], ev.pose.bones["CTRL_Handbrake"].location.z / 0.3)
        row["lever"] = tuple(ev.pose.bones[n].rotation_euler.y for n in ("MCH_Shift_Roll", "MCH_Shift_Pitch")
                             if n in ev.pose.bones)
        steering_wheel = ev.pose.bones.get("MCH_SteeringWheel")
        row["wheel_angle"] = steering_wheel.rotation_euler[1] if steering_wheel else row["steer"] * 14.0
        rows.append(row)
    scene.frame_set(current)
    return rows


def _fps(scene):
    return scene.render.fps / scene.render.fps_base


def _kinematics(rows, fps):
    speed = [0.0] * len(rows)
    for i in range(1, len(rows)):
        a, b = rows[i - 1]["position"], rows[i]["position"]
        fx, fy = rows[i]["heading"]
        speed[i] = ((b[0] - a[0]) * fx + (b[1] - a[1]) * fy) * fps
    if len(rows) > 1:
        speed[0] = speed[1]
    radius = max(1, int(fps / 12))
    smooth = [sum(speed[max(0, i - radius):i + radius + 1]) / len(speed[max(0, i - radius):i + radius + 1])
              for i in range(len(speed))]
    accel = [0.0] * len(rows)
    for i in range(1, len(rows)):
        accel[i] = (smooth[i] - smooth[i - 1]) * fps
    if len(rows) > 1:
        accel[0] = accel[1]
    return smooth, accel


def sample_state(context, col, start, end, seed=11, rows=None):
    """The resolved VehicleState of frames [start, end]."""
    fps = _fps(context.scene)
    rows = rows or sample_rows(context, col, start, end)
    times = [(r["frame"] - rows[0]["frame"]) / fps for r in rows]
    speed, accel = _kinematics(rows, fps)
    wheel_speed, wheel_slip = state.wheel_motion(rows, fps)
    idle, redline = engine_settings(col)
    col_ = {k: [r[k] for r in rows] for k in rows[0] if isinstance(rows[0][k], float)}
    running = [v > 0.5 for v in col_["engine_running"]]
    gear = [int(round(v)) for v in col_["gear_res"]]
    rpm = [r if on else 0.0 for r, on in zip(col_["rpm_res"], running)]
    throttle = [t if on else 0.0 for t, on in zip(col_["throttle_res"], running)]
    load = [state.engine_load(throttle[i], rpm[i], idle, redline, col_["clutch_res"][i], gear[i],
                              accel[i] * (1 if speed[i] >= 0 else -1)) for i in range(len(rows))]
    flame = [max(a, b) for a, b in zip(col_["exhaust_flame"], col_["exhaust_flame_auto"])]
    if any(flame):  # the sound follows exactly the flames that are visible
        backfires = [(times[i], flame[i]) for i in range(len(rows))
                     if flame[i] > 0.05 and (i == 0 or flame[i - 1] <= 0.05 or flame[i] > flame[i - 1] + 0.25)]
    else:
        backfires = state.backfire_events(times, throttle, rpm, gear, speed, redline, seed)
    shifts = [(times[i], gear[i - 1], gear[i]) for i in range(1, len(rows))
              if gear[i] != gear[i - 1] and gear[i] != 0]
    shifts = [(t, _previous_gear(gear, times, t, old), new) for t, old, new in shifts]
    extra = {k: v for k, v in col_.items() if k.startswith(("window_", "open_", "lights_", "headlights", "smoke"))}
    return state.VehicleState(
        fps=fps, frames=[r["frame"] for r in rows], time=times, position=[r["position"] for r in rows],
        forward=[r["facing"] for r in rows], speed=speed, accel=accel, gear=gear, rpm=rpm, throttle=throttle,
        brake=col_["brake_res"], clutch=col_["clutch_res"], handbrake=col_["handbrake"], steering=col_["steer"],
        wheel_speed=wheel_speed, wheel_slip=wheel_slip, engine_running=running, engine_load=load, flame=flame,
        extra=extra, shifts=shifts, backfires=backfires)


def _previous_gear(gears, times, when, fallback):
    """The last engaged gear before `when` (skipping the pass through neutral)."""
    for t, g in zip(reversed(times), reversed(gears)):
        if t < when and g != 0:
            return g
    return fallback


def generate(context, col, start, end, style="SPORT", rev_match=True, rows=None):
    """Write gear, clutch, throttle, rpm and lever motion for [start, end].

    Keyed manual gear and throttle are taken as the intent and kept untouched;
    keyed manual rpm, clutch and brake override the generated values.
    """
    rig = vscene.rig_of(col)
    if rig is None:
        raise ValueError("Create the rig first.")
    if "gear_res" not in rig:
        raise ValueError("This rig is from an older version: use Upgrade Vehicle first.")
    fps = _fps(context.scene)
    keys.remove(rig, {keys.channel_path(n) for n in GENERATED if n not in ("gear_auto", "rpm_auto")}.__contains__)
    rows = rows or sample_rows(context, col, start, end)
    frames = [r["frame"] for r in rows]
    times = [(f - frames[0]) / fps for f in frames]
    speed, accel = _kinematics(rows, fps)
    wheel_speed, _slip = state.wheel_motion(rows, fps)
    settings = interior.gear_settings(col)
    box = box_for(col, rig)

    brake = [max(r["brake"], r["brake_auto"]) for r in rows]
    if keyed(rig, "throttle"):
        throttle = [r["throttle"] for r in rows]
    else:
        throttle = drivetrain.estimate_throttle(speed, accel, brake)
    driven = [(wheel_speed["RL"][i] + wheel_speed["RR"][i]) / 2 for i in range(len(rows))]
    if keyed(rig, "gear"):
        gears = [int(round(r["gear"])) for r in rows]
    else:
        gears = drivetrain.choose_gears(times, speed, throttle, box)
    kind = settings["type"] if settings["type"] != "unknown" else "automatic"
    plan = gearbox.plan(times, gears, throttle, kind, interior.lever_positions(settings),
                        gearbox.STYLES.get(style, 0.42), rev_match, missed=style == "MISSED")
    clutch = plan["clutch"]
    if kind == "manual":  # hold the pedal at rest in gear, let it out to pull away
        for i, v in enumerate(speed):
            if plan["gear"][i] in (1, -1) and abs(v) < 3.5 and abs(driven[i]) < 4.0:
                t = max(0.0, abs(v) / 3.5)
                clutch[i] = max(clutch[i], 1.0 - t * t * (3 - 2 * t))
    rpm = drivetrain.engine_speed(times, driven, plan["gear"], clutch, plan["throttle"], box)

    tracks = {"gear_auto": plan["gear"], "rpm_auto": rpm, "throttle_auto": plan["throttle"],
              "clutch_auto": clutch, "lever_x_auto": plan["lever_x"], "lever_y_auto": plan["lever_y"]}
    for name, values in tracks.items():
        keys.write(rig, keys.channel_path(name), frames, values,
                   interpolation="CONSTANT" if name == "gear_auto" else "LINEAR")
    for name in ("gear", "throttle", "rpm", "brake", "lever"):
        rig[f"auto_{name}"] = 1.0
    rig["auto_clutch"] = 1.0 if kind == "manual" or any(clutch) else 0.0
    for name in ("rpm", "clutch", "brake"):
        if keyed(rig, name):
            rig[f"override_{name}"] = 1.0
    col["apx_shifts"] = json.dumps([[round(times[0] + t, 4), a, b] for t, a, b in plan["shifts"]])
    rig.update_tag()
    context.scene.frame_set(context.scene.frame_current)
    return len(plan["shifts"])


def neutral_rev(context, col, start, blips=2, strength=0.85):
    """Throttle blips with the gearbox in neutral (the car does not move)."""
    rig = vscene.rig_of(col)
    fps = _fps(context.scene)
    frames, values = [], []
    for i in range(int(fps * 1.2 * blips) + 1):
        u = (i / fps) % 1.2
        frames.append(start + i)
        values.append(strength * max(0.0, math.sin(min(1.0, u / 0.45) * math.pi)) if u < 0.45 else 0.0)
    keys.write(rig, keys.channel_path("throttle"), frames, values)
    keys.write(rig, keys.channel_path("gear"), frames, [0.0] * len(frames), interpolation="CONSTANT")
    generate(context, col, start, frames[-1])
    return frames[-1]


def clear(col):
    """Remove generated drivetrain motion only; manual keys stay."""
    rig = vscene.rig_of(col)
    if rig is None:
        return 0
    count = keys.remove(rig, {keys.channel_path(n) for n in GENERATED}.__contains__)
    for name in GENERATED:
        if name in rig:
            rig[name] = 1.0 if name == "gear_auto" else (900.0 if name == "rpm_auto" else 0.0)
    for name in ("gear", "rpm", "throttle", "brake", "clutch", "lever"):
        if f"auto_{name}" in rig:
            rig[f"auto_{name}"] = 0.0
    rig.update_tag()
    return count
