# SPDX-License-Identifier: GPL-3.0-or-later
"""Animation presets. Each one writes ordinary keyframes the artist can edit,
then runs Solve Motion so wheels and suspension match."""
import math

from ..core import scene as vscene
from . import drive, keys


def _smooth(t):
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)


def _window(t, a, b, fade=0.08):
    """1 inside [a, b] with soft edges."""
    return _smooth((t - a) / fade) * _smooth((b - t) / fade)


# Each preset: duration (s), moves the car?, and a function
#   f(t seconds, u = t/duration, p) -> dict(v=forward m/s, w=yaw rad/s, plus channels)
# Channel names match rigging.channels; "open_*" drive hinged parts.

def _showcase(t, u, p):
    return {"v": 1.2 * p["speed"], "w": 0.0, "steering": 0.8 * math.sin(u * 2 * math.pi) * p["dir"],
            "lights_head": 1.0, "lights_drl": 1.0}


def _cruise(t, u, p):
    return {"v": 8.0 * p["speed"], "w": 0.04 * math.sin(u * 2 * math.pi) * p["dir"], "throttle": 0.25}


def _highway(t, u, p):
    lane = _window(u, 0.35, 0.5) - _window(u, 0.55, 0.7)
    return {"v": 33.0 * p["speed"], "w": 0.06 * lane * p["dir"] * p["intensity"], "throttle": 0.5, "lights_head": 1.0}


def _accel(t, u, p):
    v = 40.0 * p["speed"] * _smooth((u - 0.2) / 0.9) * 1.2
    launch = _window(u, 0.2, 0.42)
    return {"v": v, "w": 0.0, "throttle": 1.0 if u > 0.18 else 0.0,
            "wheel_spin_rate": 12.0 * launch * p["intensity"], "smoke": launch,
            "exhaust_flame": _window(u, 0.55, 0.6, 0.01) + _window(u, 0.8, 0.85, 0.01)}


def _brake(t, u, p):
    v = 28.0 * p["speed"] * (1.0 - _smooth((u - 0.35) / 0.4))
    braking = _window(u, 0.35, 0.75, 0.03)
    return {"v": v, "w": 0.0, "brake": braking, "brake_heat": _smooth((u - 0.35) / 0.4) * 0.9,
            "lights_hazard": 1.0 if u > 0.72 else 0.0, "smoke": 0.6 * _window(u, 0.55, 0.73) * p["intensity"]}


def _burnout(t, u, p):
    on = _window(u, 0.12, 0.85)
    return {"v": 0.0, "w": 0.0, "wheel_spin_rate": 22.0 * on * p["speed"], "smoke": on * p["intensity"],
            "throttle": on, "brake": on, "rpm": 900 + 5800 * on,
            "pitch": 0.012 * math.sin(t * 38.0) * on * p["intensity"],
            "exhaust_flame": _window(u, 0.84, 0.9, 0.01)}


def _rolling_burnout(t, u, p):
    on = _window(u, 0.1, 0.85)
    return {"v": 4.0 * p["speed"], "w": 0.12 * math.sin(t * 2.4) * on * p["dir"],
            "wheel_spin_rate": 18.0 * on, "smoke": on * p["intensity"], "throttle": on, "rpm": 900 + 5500 * on}


def _drift(t, u, p):
    on = _window(u, 0.15, 0.85, 0.15)
    d = p["dir"]
    return {"v": 16.0 * p["speed"], "w": 0.55 * on * d * p["speed"], "drift_angle": 0.55 * on * d * p["intensity"],
            "smoke": on, "throttle": 0.8, "wheel_spin_rate": 6.0 * on,
            "exhaust_flame": _window(u, 0.5, 0.54, 0.01)}


def _donut(t, u, p):
    on = _window(u, 0.08, 0.92, 0.1)
    d = p["dir"]
    return {"v": 5.0 * on * p["speed"], "w": 2.2 * on * d * p["speed"], "drift_angle": 0.5 * on * d,
            "wheel_spin_rate": 16.0 * on, "smoke": on * p["intensity"], "throttle": on, "rpm": 900 + 5000 * on}


def _reverse_park(t, u, p):
    d = p["dir"]
    turn = _window(u, 0.05, 0.45, 0.12) - _window(u, 0.5, 0.9, 0.12)
    v = -2.2 * p["speed"] * _window(u, 0.03, 0.95, 0.15)
    return {"v": v, "w": 0.42 * turn * d * p["speed"], "gear": -1.0, "brake": _smooth((u - 0.93) / 0.04)}


def _jump(t, u, p):
    # take off at u=0.3, land at u=0.65 on a ballistic arc
    air = (u - 0.3) / 0.35
    z = 4 * air * (1 - air) * 1.6 * p["intensity"] if 0 < air < 1 else 0.0
    land = math.exp(-max(0.0, u - 0.65) * 14) * math.cos(max(0.0, u - 0.65) * 70) if u >= 0.65 else 0.0
    nose = (0.16 * (1 - 2 * air) if 0 < air < 1 else 0.0)
    return {"v": 20.0 * p["speed"], "w": 0.0, "z": z, "ride_height": -0.09 * land * p["intensity"],
            "pitch": nose * p["intensity"] - 0.05 * land, "throttle": 0.7,
            "droop": -0.1 if 0 < air < 1 else 0.07 * land}


def _suspension(t, u, p):
    k = p["intensity"]
    phase = u * 4
    return {"v": 0.0, "w": 0.0,
            "ride_height": (0.07 * math.sin(phase * math.pi) if phase < 1 else 0.0) * k,
            "pitch": (0.06 * math.sin((phase - 1) * 2 * math.pi) if 1 <= phase < 2 else 0.0) * k,
            "roll": (0.07 * math.sin((phase - 2) * 2 * math.pi) if 2 <= phase < 3 else 0.0) * k,
            "steering": math.sin((phase - 3) * 2 * math.pi) * p["dir"] if phase >= 3 else 0.0}


def _doors(t, u, p):
    return {"v": 0.0, "w": 0.0, "lights_interior": _window(u, 0.1, 0.9),
            "open_door_L": _window(u, 0.08, 0.75, 0.18), "open_door_R": _window(u, 0.18, 0.85, 0.18),
            "open_door_RL": _window(u, 0.2, 0.7, 0.18), "open_door_RR": _window(u, 0.3, 0.8, 0.18),
            "open_hood": _window(u, 0.3, 0.9, 0.2), "open_trunk": _window(u, 0.4, 0.95, 0.2)}


def _engine_start(t, u, p):
    blip = math.exp(-((u - 0.35) / 0.07) ** 2) + 0.7 * math.exp(-((u - 0.65) / 0.05) ** 2)
    running = 1.0 if u > 0.22 else 0.0
    return {"v": 0.0, "w": 0.0, "rpm": (900 + 4500 * blip * p["intensity"]) * running,
            "roll": 0.008 * math.sin(t * 45) * math.exp(-abs(u - 0.25) * 12), "lights_dash": running,
            "lights_drl": running, "lights_head": 1.0 if u > 0.78 else 0.0,
            "exhaust_flame": _window(u, 0.37, 0.41, 0.01) + _window(u, 0.67, 0.7, 0.01)}


PRESETS = {
    "SHOWCASE": ("Showcase", 8.0, _showcase),
    "CRUISE": ("Slow Cruise", 6.0, _cruise),
    "HIGHWAY": ("Highway Drive", 6.0, _highway),
    "ACCEL": ("Hard Acceleration", 4.0, _accel),
    "BRAKE": ("Emergency Brake", 4.0, _brake),
    "BURNOUT": ("Burnout", 5.0, _burnout),
    "ROLLING_BURNOUT": ("Rolling Burnout", 5.0, _rolling_burnout),
    "DRIFT": ("Drift", 5.0, _drift),
    "DONUT": ("Donut", 6.0, _donut),
    "REVERSE_PARK": ("Reverse Parking", 6.0, _reverse_park),
    "JUMP": ("Jump + Landing", 4.0, _jump),
    "SUSPENSION": ("Suspension Showcase", 6.0, _suspension),
    "DOORS": ("Door Opening", 6.0, _doors),
    "ENGINE_START": ("Engine Start", 4.0, _engine_start),
}


def apply(context, col, name, start, speed=1.0, intensity=1.0, direction=1, duration=0.0):
    """Write preset `name` from frame `start`; returns the end frame."""
    rig = vscene.rig_of(col)
    if rig is None:
        raise ValueError("Create the rig first.")
    if drive.PATH_CONSTRAINT in rig.pose.bones["CTRL_Master"].constraints:
        raise ValueError("The car is on a path. Detach it before applying a driving preset.")
    _label, seconds, func = PRESETS[name]
    seconds = duration or seconds
    scene = context.scene
    fps = scene.render.fps / scene.render.fps_base
    end = start + int(round(seconds * fps))
    frames = list(range(start, end + 1))
    p = {"speed": speed, "intensity": intensity, "dir": 1 if direction >= 0 else -1}

    scene.frame_set(start)
    master = rig.pose.bones["CTRL_Master"]
    x, y, z = master.location
    yaw = master.rotation_euler.z
    rows, xs, ys, zs, yaws, spin, travelled = [], [], [], [], [], [], rig["wheel_spin"]
    for i, frame in enumerate(frames):
        t = i / fps
        row = func(t, t / seconds, p)
        if i:
            yaw += row.get("w", 0.0) / fps
            v = row.get("v", 0.0)  # yaw is the direction of travel; drift_angle adds body slip
            x += math.sin(yaw) * v / fps
            y += -math.cos(yaw) * v / fps
        travelled += row.get("wheel_spin_rate", 0.0) / fps
        spin.append(travelled)
        xs.append(x)
        ys.append(y)
        zs.append(z + row.get("z", 0.0))
        yaws.append(yaw)
        rows.append(row)

    location = keys.bone_path("CTRL_Master", "location")
    for index, values in enumerate((xs, ys, zs)):
        keys.write(rig, location, frames, values, index=index)
    keys.write(rig, keys.bone_path("CTRL_Master", "rotation_euler"), frames, yaws, index=2)

    names = sorted({k for r in rows for k in r} - {"v", "w", "z", "droop", "wheel_spin_rate"})
    for channel in names:
        if channel not in rig:  # e.g. a rear door this car does not have
            continue
        base = 1.0 if channel == "gear" else (900.0 if channel == "rpm" else 0.0)
        keys.write(rig, keys.channel_path(channel), frames, [r.get(channel, base) for r in rows])
    if any("wheel_spin_rate" in r for r in rows):
        keys.write(rig, keys.channel_path("wheel_spin"), frames, spin)
    if any("droop" in r for r in rows):  # wheels hang in the air, compress on landing
        for key in ("FL", "FR", "RL", "RR"):
            keys.write(rig, keys.bone_path(f"CTRL_Suspension_{key}", "location"), frames,
                       [r.get("droop", 0.0) for r in rows], index=2)

    drive.solve(context, col, start, end, auto_steer="steering" not in names)
    scene.frame_start = min(scene.frame_start, start)
    scene.frame_end = max(scene.frame_end, end)
    return end


def clear_animation(col):
    """Remove all animation on the rig (channels and controllers); paths detach."""
    rig = vscene.rig_of(col)
    if rig is None:
        return 0
    drive.detach_path(col)
    count = keys.remove(rig, lambda path: True)
    for pb in rig.pose.bones:
        if pb.name.startswith("CTRL_"):
            pb.location = (0, 0, 0)
            pb.rotation_euler = (0, 0, 0)
    from ..rigging import channels

    for name, spec in channels.CHANNELS.items():
        if name in rig:
            rig[name] = spec[0]
    for name in [k for k in rig.keys() if k.startswith("open_")]:
        rig[name] = 0.0
    rig.update_tag()
    return count
