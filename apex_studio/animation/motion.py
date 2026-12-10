# SPDX-License-Identifier: GPL-3.0-or-later
"""Pure motion solving (no bpy): wheel travel, steering and weight transfer
from a sampled trajectory. Deterministic, so a bake is repeatable."""
import math
from dataclasses import dataclass


@dataclass
class Settings:
    fps: float = 24.0
    wheelbase: float = 2.5
    max_steer: float = 0.61
    auto_steer: bool = True
    counter_steer: float = 1.0
    stiffness: float = 3.0  # suspension natural frequency, Hz
    damping: float = 0.55  # damping ratio
    pitch_gain: float = 0.0035  # rad per m/s^2
    roll_gain: float = 0.0050
    redline: float = 7000.0
    idle: float = 900.0


def _smooth(values, radius):
    if radius <= 0:
        return list(values)
    out = []
    for i in range(len(values)):
        window = values[max(0, i - radius):i + radius + 1]
        out.append(sum(window) / len(window))
    return out


def _spring(target, s):
    """Second-order damper following `target`, integrated with sub-steps."""
    omega = 2 * math.pi * s.stiffness
    x, v, out = (target[0] if target else 0.0), 0.0, []
    steps = max(1, int(math.ceil(240 / s.fps)))
    dt = 1.0 / s.fps / steps
    for goal in target:
        for _ in range(steps):
            v += (omega * omega * (goal - x) - 2 * s.damping * omega * v) * dt
            x += v * dt
        out.append(x)
    return out


def _wrap(a):
    return (a + math.pi) % (2 * math.pi) - math.pi


def gear_rpm(speed, s):
    """A plausible gear and engine speed for a road speed (not a drivetrain sim)."""
    if speed < -0.3:
        return -1, s.idle + min(1.0, -speed / 12.0) * (s.redline - s.idle) * 0.5
    tops = (14.0, 25.0, 37.0, 50.0, 64.0, 80.0)
    if speed < 0.3:
        return 0, s.idle
    for gear, top in enumerate(tops, 1):
        if speed <= top or gear == len(tops):
            low = 0.0 if gear == 1 else tops[gear - 2] * 0.75
            frac = min(1.0, max(0.0, (speed - low) / (top - low)))
            floor = s.idle if gear == 1 else s.redline * 0.5
            return gear, floor + frac * (s.redline * 0.95 - floor)


def solve(samples, wheels, s, handbrake=None, intensity=None, drift=None):
    """`samples`: per frame (x, y, heading) of the body, `wheels`: {key: (dx, dy)}
    wheel offsets in the car frame (forward -Y, left +X). `heading` is the yaw of
    the car (rotation about +Z, 0 = facing -Y). Returns per-frame channel lists."""
    n = len(samples)
    handbrake = handbrake or [0.0] * n
    intensity = intensity or [1.0] * n
    drift = drift or [0.0] * n
    dt = 1.0 / s.fps
    keys = list(wheels)
    out = {f"dist_{k}": [0.0] * n for k in keys}
    speed, travel_heading = [0.0] * n, [0.0] * n

    def world(i, offset):
        x, y, h = samples[i]
        dx, dy = offset
        return x + dx * math.cos(h) - dy * math.sin(h), y + dx * math.sin(h) + dy * math.cos(h)

    def forward(h):
        return math.sin(h), -math.cos(h)

    for i in range(1, n):
        mx, my = samples[i][0] - samples[i - 1][0], samples[i][1] - samples[i - 1][1]
        mean = samples[i - 1][2] + _wrap(samples[i][2] - samples[i - 1][2]) / 2
        fx, fy = forward(mean)
        speed[i] = (mx * fx + my * fy) / dt
        moved = math.hypot(mx, my)
        if moved > 1e-4:
            angle = math.atan2(mx, -my)
            travel_heading[i] = angle if speed[i] >= 0 else _wrap(angle + math.pi)
        else:
            travel_heading[i] = travel_heading[i - 1] if i > 1 else samples[i][2]
    if n > 1:
        speed[0], travel_heading[0] = speed[1], travel_heading[1]

    # path curvature (positive = left) and the steering that follows it
    curvature = [0.0] * n
    for i in range(1, n):
        ds = abs(speed[i]) * dt
        if ds > 0.01:
            curvature[i] = _wrap(travel_heading[i] - travel_heading[i - 1]) / ds
            if speed[i] < 0:
                curvature[i] = -curvature[i]
    curvature = _smooth(curvature, 3)
    steer = []
    for i in range(n):
        angle = math.atan(curvature[i] * s.wheelbase) - drift[i] * s.counter_steer
        steer.append(max(-s.max_steer, min(s.max_steer, angle)))
    steer = _smooth(steer, 2)

    for key in keys:
        track = out[f"dist_{key}"]
        front = key.startswith("F")
        for i in range(1, n):
            a, b = world(i - 1, wheels[key]), world(i, wheels[key])
            mean = samples[i - 1][2] + _wrap(samples[i][2] - samples[i - 1][2]) / 2
            fx, fy = forward(mean + (steer[i] if front and s.auto_steer else 0.0))
            rolled = (b[0] - a[0]) * fx + (b[1] - a[1]) * fy
            if not front and handbrake[i] > 0.5:
                rolled = 0.0
            track[i] = track[i - 1] + rolled

    speed_s = _smooth(speed, 2)
    accel = [0.0] * n
    for i in range(1, n):
        accel[i] = (speed_s[i] - speed_s[i - 1]) / dt
    if n > 1:
        accel[0] = accel[1]
    accel = _smooth(accel, 2)

    def clamp(v, limit):
        return max(-limit, min(limit, v))

    pitch = [clamp(accel[i] * s.pitch_gain * intensity[i], 0.06) for i in range(n)]
    roll = [clamp(speed_s[i] ** 2 * curvature[i] * s.roll_gain * intensity[i], 0.08) for i in range(n)]
    brake, gears, rpms = [], [], []
    for i in range(n):
        slowing = -accel[i] * (1 if speed_s[i] >= 0 else -1)
        brake.append(max(0.0, min(1.0, (slowing - 1.0) / 5.0)) if abs(speed_s[i]) > 0.5 else 0.0)
        gear, rpm = gear_rpm(speed_s[i], s)
        gears.append(float(gear))
        rpms.append(rpm)
    out.update(speed=speed_s, accel=accel, pitch_auto=_spring(pitch, s), roll_auto=_spring(roll, s),
               brake_auto=brake, gear_auto=gears, rpm_auto=rpms)
    if s.auto_steer:
        out["steering_auto"] = [a / s.max_steer for a in steer]
    return out
