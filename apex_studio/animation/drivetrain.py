# SPDX-License-Identifier: GPL-3.0-or-later
"""Approximate gear selection, throttle and engine speed (no bpy).

Used when no measured data exists. These are plausible estimates for animation
and sound, not a drivetrain simulation.
"""
import math
from dataclasses import dataclass


@dataclass
class Box:
    ratios: tuple = (3.40, 2.10, 1.48, 1.13, 0.91, 0.75, 0.63)
    reverse: float = 3.30
    final: float = 4.10
    speeds: int = 6
    wheel_radius: float = 0.31
    idle: float = 900.0
    redline: float = 7200.0

    def rpm(self, speed, gear):
        """Engine speed of a coupled drivetrain; 0 in neutral."""
        if gear == 0:
            return 0.0
        ratio = self.reverse if gear < 0 else self.ratios[min(gear, self.speeds, len(self.ratios)) - 1]
        return abs(speed) / (2 * math.pi * max(0.05, self.wheel_radius)) * 60.0 * ratio * self.final


def choose_gears(times, speed, throttle, box, hold=0.9):
    """A stepped gear track from signed road speed."""
    gears, current, changed = [], 0, -1e9
    for i, t in enumerate(times):
        v = speed[i]
        soon = any(abs(speed[j]) > 0.4 for j in range(i, len(times)) if times[j] - t <= 0.5)
        if v < -0.3:
            wanted = -1
        elif abs(v) < 0.3:
            wanted = (1 if soon and v >= -0.05 else 0)
        else:
            wanted = max(1, current)
            up = box.redline * (0.62 + 0.30 * throttle[i])
            down = box.redline * (0.28 + 0.12 * throttle[i])
            if t - changed >= hold:
                if wanted < box.speeds and box.rpm(v, wanted) > up:
                    wanted += 1
                elif wanted > 1 and box.rpm(v, wanted) < down and box.rpm(v, wanted - 1) < up * 0.95:
                    wanted -= 1
            if current <= 0:  # joining at speed: take the gear that fits
                wanted = next((g for g in range(1, box.speeds + 1) if box.rpm(v, g) < up), box.speeds)
        if wanted != current:
            changed = t
            current = wanted
        gears.append(current)
    return gears


def estimate_throttle(speed, accel, brake):
    out = []
    for v, a, b in zip(speed, accel, brake):
        direction = 1.0 if v >= 0 else -1.0
        push = a * direction
        if b > 0.05 or push < -1.0 or abs(v) < 0.2:
            out.append(0.0)
        else:
            out.append(min(1.0, max(0.0, 0.1 + abs(v) / 120.0 + push / 6.0)))
    return out


def engine_speed(times, wheel_speed, gear, clutch, throttle, box, running=None):
    """rpm per sample: follows the wheels when coupled, free-revs otherwise."""
    out, rpm = [], box.idle
    previous = times[0] if times else 0.0
    for i, t in enumerate(times):
        dt, previous = max(0.0, t - previous), t
        free = box.idle + throttle[i] * (box.redline * 0.93 - box.idle)
        coupled = box.rpm(wheel_speed[i], gear[i])
        engaged = 0.0 if gear[i] == 0 else 1.0 - min(1.0, clutch[i])
        # below idle in gear the clutch slips: the engine never stalls here
        slip_floor = box.idle + throttle[i] * 1800.0
        target = engaged * max(coupled, slip_floor) + (1 - engaged) * free
        tau = 0.06 if engaged > 0.8 else (0.14 if target > rpm else 0.38)
        rpm = target if i == 0 else rpm + (target - rpm) * (1 - math.exp(-dt / tau))
        value = min(box.redline, max(box.idle * 0.85, rpm))
        if running is not None and not running[i]:
            value = 0.0
        out.append(value)
    return out
