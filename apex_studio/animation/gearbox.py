# SPDX-License-Identifier: GPL-3.0-or-later
"""Gear lever layouts, shift paths and shift timing (no bpy).

A lever position is (column, row) as the driver sees it: column -1 is to the
driver's left, row +1 is forward, (x, 0) is the neutral gate.
"""
import math

SPACING_X, SPACING_Y = 0.045, 0.055  # metres at the knob per column / row

H_FORWARD = {
    4: {1: (-0.5, 1), 2: (-0.5, -1), 3: (0.5, 1), 4: (0.5, -1)},
    5: {1: (-1, 1), 2: (-1, -1), 3: (0, 1), 4: (0, -1), 5: (1, 1)},
    6: {1: (-1, 1), 2: (-1, -1), 3: (0, 1), 4: (0, -1), 5: (1, 1), 6: (1, -1)},
    7: {1: (-1, 1), 2: (-1, -1), 3: (0, 1), 4: (0, -1), 5: (1, 1), 6: (1, -1), 7: (2, 1)},
}
REVERSE_PLACES = ("DEFAULT", "LEFT_UP", "LEFT_DOWN", "RIGHT_DOWN", "BEYOND_UP")
SELECTOR = {"P": (0, 1.5), "R": (0, 0.5), "N": (0, -0.5), "D": (0, -1.5)}

STYLES = {  # seconds for a manual shift
    "CASUAL": 0.75, "SPORT": 0.42, "RACE": 0.24, "MISSED": 1.1,
}


def reverse_place(speeds, where):
    columns = [c for c, _ in H_FORWARD[speeds].values()]
    left, right = min(columns), max(columns)
    if where == "LEFT_UP":
        return (left - 1, 1)
    if where == "LEFT_DOWN":
        return (left - 1, -1)
    if where == "BEYOND_UP":
        return (right + 1, 1)
    if where == "RIGHT_DOWN" or speeds in (5, 7):
        return (right, -1) if speeds in (5, 7) else (right + 1, -1)
    return (right + 1, -1) if speeds == 4 else (left - 1, 1)


def layout(speeds=6, reverse="DEFAULT", custom=None):
    """{gear: (column, row)} including neutral (0) and reverse (-1)."""
    speeds = min(7, max(4, int(speeds)))
    out = {0: (0.0, 0.0), -1: reverse_place(speeds, reverse), **H_FORWARD[speeds]}
    for gear, place in (custom or {}).items():
        out[int(gear)] = (float(place[0]), float(place[1]))
    return out


def path(a, b):
    """Waypoints from lever position `a` to `b`, always through the neutral gate."""
    points = [a]
    if abs(a[0] - b[0]) < 1e-6:
        points.append(b)
    else:
        points += [(a[0], 0.0), (b[0], 0.0), b]
    out = [points[0]]
    for p in points[1:]:
        if math.dist(p, out[-1]) > 1e-6:
            out.append(p)
    return out


def along(points, u):
    """Position at fraction `u` of a polyline, by arc length in metres."""
    if len(points) == 1 or u <= 0:
        return points[0]
    if u >= 1:
        return points[-1]
    lengths = [math.hypot((q[0] - p[0]) * SPACING_X, (q[1] - p[1]) * SPACING_Y)
               for p, q in zip(points, points[1:])]
    target = u * sum(lengths)
    for (p, q), length in zip(zip(points, points[1:]), lengths):
        if target <= length and length > 0:
            f = target / length
            return (p[0] + (q[0] - p[0]) * f, p[1] + (q[1] - p[1]) * f)
        target -= length
    return points[-1]


def _smooth(t):
    t = min(1.0, max(0.0, t))
    return t * t * (3 - 2 * t)


def _window(u, a, b, c, d):
    """Rises over [a, b], holds, falls over [c, d]."""
    return _smooth((u - a) / (b - a)) * (1 - _smooth((u - c) / (d - c)))


def plan(times, gears, throttle, kind="manual", positions=None, duration=0.42, rev_match=True,
         missed=False):
    """Turn a stepped gear track into physical shifts.

    Returns a dict of per-sample lists: gear (0 while the lever is in neutral),
    clutch, throttle, lever_x, lever_y, and `shifts` [(time, from, to)] at the
    moment the new gear engages.
    """
    positions = positions or layout()
    n = len(times)
    gears = [int(round(g)) for g in gears]
    out_gear, clutch, gas = list(gears), [0.0] * n, list(throttle)

    def rest(g):
        if kind == "sequential":
            return (0.0, 0.0)
        if kind == "automatic":
            return SELECTOR["D" if g > 0 else "R" if g < 0 else "N"]
        return positions.get(g, positions[max(positions)])

    lever = [rest(g) for g in gears]
    changes = [i for i in range(1, n) if gears[i] != gears[i - 1]]
    shifts = []
    for index, i in enumerate(changes):
        old, new, when = gears[i - 1], gears[i], times[i]
        length = duration * (1.6 if missed and index == 0 else 1.0)
        if kind == "sequential":
            length = min(0.16, duration)
        if kind == "automatic":
            length = duration if (old > 0) != (new > 0) or (old < 0) != (new < 0) else 0.25
        start = when - length * 0.55
        if index:
            start = max(start, times[changes[index - 1]] + length * 0.2)
        end = start + length
        engage = start + length * 0.7
        shifts.append((engage, old, new))
        route = path(rest(old), rest(new))
        for j in range(n):
            t = times[j]
            if t < start or t > end:
                continue
            u = (t - start) / max(length, 1e-6)
            if kind == "automatic":
                if (old > 0 and new > 0):  # internal change: only a brief torque cut
                    gas[j] = throttle[j] * (1 - 0.3 * _window(u, 0.2, 0.4, 0.6, 0.9))
                    out_gear[j] = old if t < engage else new
                else:
                    lever[j] = along(route, _smooth(u))
                    out_gear[j] = old if t < engage else new
                continue
            if kind == "sequential":
                tap = _window(u, 0.0, 0.4, 0.55, 1.0)
                lever[j] = (0.0, -0.8 * tap if new > old else 0.8 * tap)
                gas[j] = throttle[j] * (1 - _window(u, 0.0, 0.2, 0.5, 0.9))
                out_gear[j] = old if t < engage else new
                if old == 0 or new == 0:
                    clutch[j] = max(clutch[j], _window(u, 0.0, 0.25, 0.7, 1.0))
                continue
            clutch[j] = max(clutch[j], _window(u, 0.05, 0.3, 0.7, 0.98))
            move = _smooth((u - 0.28) / 0.44)
            if missed and index == 0:  # hesitate at the gate, back out, then go
                move = _smooth((u - 0.2) / 0.25) * 0.62 - _window(u, 0.45, 0.55, 0.55, 0.65) * 0.2
                move += _smooth((u - 0.66) / 0.14) * 0.38
            lever[j] = along(route, move)
            out_gear[j] = old if move <= 0.02 else (new if move >= 0.98 else 0)
            gas[j] = throttle[j] * (1 - _window(u, 0.0, 0.18, 0.72, 0.98))
            if rev_match and 0 < new < old:
                gas[j] = max(gas[j], 0.55 * _window(u, 0.35, 0.45, 0.52, 0.66))
    return {"gear": out_gear, "clutch": clutch, "throttle": gas,
            "lever_x": [p[0] for p in lever], "lever_y": [p[1] for p in lever], "shifts": shifts}
