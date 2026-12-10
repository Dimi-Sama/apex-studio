# SPDX-License-Identifier: GPL-3.0-or-later
"""The one resolved description of what a vehicle is doing over time (no bpy).

Rig drivers, effects and Sound Lab all follow the same rule for channels that
exist both as a manual and as a generated value: the generated one applies only
when something generated it and the artist has not taken that channel over.
"""
import math
import random
from dataclasses import dataclass, field

WHEELS = ("FL", "FR", "RL", "RR")
RESOLVED = ("gear", "rpm", "throttle", "brake", "clutch")


def resolve(manual, auto, override, has_auto):
    return manual if override or not has_auto else auto


@dataclass
class VehicleState:
    fps: float
    frames: list
    time: list
    position: list              # (x, y, z) of the body
    forward: list               # unit (x, y, z) the car faces
    speed: list                 # signed m/s along the facing direction
    accel: list
    gear: list
    rpm: list
    throttle: list
    brake: list
    clutch: list
    handbrake: list
    steering: list
    wheel_speed: dict           # wheel -> surface speed m/s
    wheel_slip: dict            # wheel -> sliding speed m/s (estimate unless measured)
    engine_running: list
    engine_load: list
    flame: list                 # visible exhaust flame strength
    extra: dict = field(default_factory=dict)   # window_FL, door_L, ... per sample
    shifts: list = field(default_factory=list)  # (time, from gear, to gear)
    backfires: list = field(default_factory=list)  # (time, strength)
    estimated: tuple = ("wheel_slip", "engine_load")

    def __len__(self):
        return len(self.frames)


def engine_load(throttle, rpm, idle, redline, clutch, gear, accel):
    """0..1 how hard the engine works."""
    if rpm <= 0:
        return 0.0
    coupled = 0.0 if gear == 0 else 1 - min(1.0, clutch)
    pull = max(0.0, accel) / 8.0
    load = throttle * (0.55 + 0.45 * coupled) + 0.25 * pull * coupled
    return min(1.0, max(0.0, load))


def backfire_events(times, throttle, rpm, gear, speed, redline=7200.0, seed=11):
    """Deterministic pops: throttle lift-off, upshifts and the rev limiter."""
    rng = random.Random(seed)
    events, last_limit = [], -1e9
    last_lift = -1e9
    for i in range(1, len(times)):
        t = times[i]
        look = max(0, i - 3)
        lifted = max(throttle[look:i]) - throttle[i] > 0.35
        if lifted and rpm[i] > 2500 and t - last_lift > 0.4:
            last_lift = t
            events.append((t, 1.0))
            if rng.random() < 0.7:
                events.append((t + rng.uniform(0.15, 0.35), 0.7))
        elif gear[i] > gear[i - 1] >= 1 and abs(speed[i]) > 5 and t - last_lift > 0.25:
            events.append((t, 0.75))
        elif rpm[i] >= redline * 0.985 and throttle[i] > 0.9 and t - last_limit > 0.18:
            last_limit = t
            events.append((t, rng.uniform(0.3, 0.5)))
    return sorted(events)


def flame_track(times, events, fps, seed=11):
    """Per-sample visible flame strength for the same events the sound uses."""
    rng = random.Random(seed + 1)
    values = [0.0] * len(times)
    if not times:
        return values
    for when, power in events:
        first = min(range(len(times)), key=lambda i: abs(times[i] - when))
        if abs(times[first] - when) > 1.0 / fps:
            continue
        length = max(2, int(fps * rng.uniform(0.08, 0.2)))
        level = power
        for k in range(length):
            # flickers downwards only, so one event is seen (and heard) once
            level = min(level, power * rng.uniform(0.7, 1.0) * (1 - k / (length + 1)))
            if first + k < len(values):
                values[first + k] = max(values[first + k], level)
    return values


def wheel_motion(rows, fps):
    """Surface speed and slip of each wheel from contact points and spin.

    `rows`: per sample dict with "contact" {wheel: (x, y, z)}, "heading" (x, y),
    "roll" {wheel: metres rolled}, "steer" (rad), "handbrake".
    """
    speeds = {k: [0.0] * len(rows) for k in WHEELS}
    slips = {k: [0.0] * len(rows) for k in WHEELS}
    for i in range(1, len(rows)):
        row, prev = rows[i], rows[i - 1]
        for k in WHEELS:
            here, before = row["contact"][k], prev["contact"][k]
            vx, vy = (here[0] - before[0]) * fps, (here[1] - before[1]) * fps
            fx, fy = row["heading"]
            angle = row["steer"] if k[0] == "F" else 0.0
            c, s = math.cos(angle), math.sin(angle)
            wx, wy = fx * c - fy * s, fx * s + fy * c
            along = vx * wx + vy * wy
            across = -vx * wy + vy * wx
            surface = (row["roll"][k] - prev["roll"][k]) * fps
            if k[0] == "R" and row["handbrake"] > 0.5:
                surface = 0.0
            speeds[k][i] = surface
            slips[k][i] = math.hypot(surface - along, across)
    if len(rows) > 1:
        for k in WHEELS:
            speeds[k][0], slips[k][0] = speeds[k][1], slips[k][1]
    return speeds, slips
