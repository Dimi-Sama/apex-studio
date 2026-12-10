# SPDX-License-Identifier: GPL-3.0-or-later
"""Turn a recording into editable keyframes on a rigged vehicle."""
import math

from ..animation import drive, keys
from ..core import scene as vscene
from ..core.vehicle import WHEEL_KEYS
from . import recording as rec

# channel: key reduction tolerance
TOLERANCE = {"location": 0.015, "rotation": 0.004, "default": 0.01, "dist": 0.02, "rpm": 60.0, "gear": 0.4}


def apply(context, col, data, start=1, trim_start=0.0, trim_end=0.0, speed=1.0, smoothing=2,
          reduce=True, rotate=0.0, offset=(0.0, 0.0, 0.0), influence=1.0, use_height=False, triggers=True):
    """Write the recording starting at frame `start`, from where the car is now.
    `influence` < 1 blends recorded body motion with the car's current values.
    Returns (end_frame, missing_channels)."""
    rig = vscene.rig_of(col)
    if rig is None:
        raise ValueError("Create the rig first.")
    if drive.PATH_CONSTRAINT in rig.pose.bones["CTRL_Master"].constraints:
        raise ValueError("Detach the car from its path first.")
    scene = context.scene
    fps = scene.render.fps / scene.render.fps_base
    s = data["samples"]
    t0, t1 = s["t"][0] + max(0.0, trim_start), s["t"][-1] - max(0.0, trim_end)
    if t1 - t0 < 1.0 / fps or speed <= 0:
        raise ValueError("Nothing left of the recording after trimming.")
    count = int((t1 - t0) / speed * fps) + 1
    times = [t0 + i * speed / fps for i in range(count)]
    frames = [start + i for i in range(count)]

    def channel(name, default=0.0, radius=smoothing):
        if name not in s:
            return [default] * count
        return rec.smooth(rec.resample(s["t"], s[name], times), radius)

    vspeed = channel("speed")
    master = rig.pose.bones["CTRL_Master"]
    scene.frame_set(start)
    bx, by, bz = master.location
    byaw = master.rotation_euler.z

    if "x" in s:
        xs, ys, zs = channel("x"), channel("y"), channel("z")
        travel = rec.headings(xs, ys, vspeed)
    else:  # no positions: dead-reckon straight ahead
        travel = [0.0] * count
        xs, ys, zs = [0.0] * count, [0.0] * count, [0.0] * count
        for i in range(1, count):
            ys[i] = ys[i - 1] - vspeed[i] / fps * speed
    turn = byaw - travel[0] + rotate
    c, d = math.cos(turn), math.sin(turn)
    x0, y0, z0 = xs[0], ys[0], zs[0]
    px = [bx + offset[0] + c * (x - x0) - d * (y - y0) for x, y in zip(xs, ys)]
    py = [by + offset[1] + d * (x - x0) + c * (y - y0) for x, y in zip(xs, ys)]
    pz = [bz + offset[2] + ((z - z0) if use_height else 0.0) for z in zs]
    yaw = [h + turn for h in travel]

    def put(path, values, tolerance, index=0):
        if influence < 1.0:
            curve = keys.fcurve(rig, path, index)
            if len(curve.keyframe_points):
                values = [curve.evaluate(f) * (1 - influence) + v * influence for f, v in zip(frames, values)]
        keep = rec.reduce_keys(frames, values, tolerance if reduce else 0.0)
        keys.write(rig, path, [frames[0], frames[-1]], [values[0], values[-1]], index=index)
        keys.write(rig, path, [frames[i] for i in keep], [values[i] for i in keep], index=index, clear=False)

    location = keys.bone_path("CTRL_Master", "location")
    for index, values in enumerate((px, py, pz)):
        put(location, values, TOLERANCE["location"], index)
    put(keys.bone_path("CTRL_Master", "rotation_euler"), yaw, TOLERANCE["rotation"], 2)

    def prop(name, values, tolerance=TOLERANCE["default"]):
        put(keys.channel_path(name), values, tolerance)

    for name in ("throttle", "brake", "handbrake", "steering"):
        if name in s:
            prop(name, channel(name))
    for name in ("rpm", "gear"):
        if name in s:
            prop(name, channel(name, radius=0), TOLERANCE[name])
    prop("drift_angle", channel("drift_angle"), TOLERANCE["rotation"])
    # recorded values win over anything generated from the motion
    for name in ("throttle", "brake", "rpm", "gear"):
        if name in s and f"override_{name}" in rig:
            rig[f"override_{name}"] = 1.0

    for key in WHEEL_KEYS:
        radius = rig[f"radius_{key}"]
        omega = channel(f"omega_{key}", radius=1) if f"omega_{key}" in s else [v / radius for v in vspeed]
        total, travelled = 0.0, [0.0]
        for i in range(1, count):
            total += (omega[i - 1] + omega[i]) / 2 * radius * speed / fps
            travelled.append(total)
        prop(f"dist_{key}", travelled, TOLERANCE["dist"])

    if all(f"comp_{k}" in s for k in WHEEL_KEYS):
        geometry = vscene.get_data(col)["rig"]
        comp = {}
        for key in WHEEL_KEYS:
            values = channel(f"comp_{key}")
            mean = sum(values) / len(values)
            comp[key] = [v - mean for v in values]
        heave = [-(comp["FL"][i] + comp["FR"][i] + comp["RL"][i] + comp["RR"][i]) / 4 for i in range(count)]
        pitch = [((comp["RL"][i] + comp["RR"][i]) - (comp["FL"][i] + comp["FR"][i])) / 2 / geometry["wheelbase"]
                 for i in range(count)]
        roll = [((comp["FR"][i] + comp["RR"][i]) - (comp["FL"][i] + comp["RL"][i])) / 2 / geometry["track_front"]
                for i in range(count)]
        prop("ride_height", heave, 0.003)
        prop("pitch_auto", pitch, 0.002)
        prop("roll_auto", roll, 0.002)

    if triggers and "slip" in s:
        slip = channel("slip", radius=3)
        prop("smoke", [min(1.0, max(0.0, (v - 1.0) / 1.5)) if abs(vspeed[i]) > 1 else 0.0
                       for i, v in enumerate(slip)])
    rig.update_tag()
    scene.frame_end = max(scene.frame_end, frames[-1])
    scene.frame_set(start)
    return frames[-1], list(data.get("missing", []))
