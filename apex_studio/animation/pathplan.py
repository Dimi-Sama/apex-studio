# SPDX-License-Identifier: GPL-3.0-or-later
"""Events along a driving path and the motion they produce (no bpy).

Positions are normalised arc length: 0 is the start of the curve, 1 its end.
Editing the curve therefore keeps every event at the same fraction of it.
"""
import math
from dataclasses import dataclass

KINDS = ("SPEED", "DRIFT", "BRAKE", "STOP")
ZONES = ("DRIFT", "BRAKE")
DEFAULTS = {"speed": 60.0, "angle": 25.0, "strength": 1.0, "hold": 2.0, "resume": True, "blend": 6.0,
            "smoke": True, "handbrake": False, "priority": 0}


@dataclass
class Settings:
    fps: float = 24.0
    cruise: float = 50.0  # km/h, speed at the start and where no point says otherwise
    acceleration: float = 3.5  # m/s^2
    deceleration: float = 6.0
    standing_start: bool = False
    samples: int = 1500


def event(kind, at, end=None, ident=1, **values):
    if kind not in KINDS:
        raise ValueError(f"Unknown path event {kind}.")
    out = {"id": ident, "type": kind, "at": min(1.0, max(0.0, float(at))), **DEFAULTS}
    out.update({k: v for k, v in values.items() if k in DEFAULTS})
    if kind in ZONES:
        stop = at + 0.15 if end is None else end
        out["end"] = min(1.0, max(0.0, float(stop)))
        if out["end"] < out["at"]:
            out["at"], out["end"] = out["end"], out["at"]
    return out


def next_id(events):
    return 1 + max((e["id"] for e in events), default=0)


def reverse(events):
    """The same places when the curve is travelled the other way: zones swap
    their ends and left drifts become right drifts."""
    out = []
    for e in events:
        e = dict(e)
        if e["type"] in ZONES:
            e["at"], e["end"] = 1.0 - e["end"], 1.0 - e["at"]
        else:
            e["at"] = 1.0 - e["at"]
        if e["type"] == "DRIFT":
            e["angle"] = -e["angle"]
        out.append(e)
    return sorted(out, key=lambda e: e["at"])


def warnings(events, settings):
    """Contradictions worth telling the artist about."""
    out = []
    drifts = [e for e in events if e["type"] == "DRIFT"]
    for i, a in enumerate(drifts):
        for b in drifts[i + 1:]:
            if a["at"] < b["end"] and b["at"] < a["end"]:
                out.append(f"Drift zones {a['id']} and {b['id']} overlap: the higher priority (then later) wins.")
    for stop in (e for e in events if e["type"] == "STOP"):
        if any(d["at"] <= stop["at"] <= d["end"] for d in drifts):
            out.append(f"Stop {stop['id']} is inside a drift zone.")
    speeds = _profile(events, settings)
    for zone in (e for e in events if e["type"] == "BRAKE"):
        if zone["speed"] > speeds(zone["at"]) + 0.1:
            out.append(f"Braking zone {zone['id']} asks for more speed than the car arrives with.")
    return out


def _profile(events, settings):
    """Target speed (km/h) by position, from the speed points only."""
    points = sorted((e["at"], e["speed"]) for e in events if e["type"] == "SPEED")
    if not points:
        return lambda u: settings.cruise
    if points[0][0] > 0:
        points.insert(0, (0.0, settings.cruise))

    def at(u):
        for (a, v), (b, w) in zip(points, points[1:]):
            if a <= u <= b:
                return v + (w - v) * ((u - a) / (b - a) if b > a else 1.0)
        return points[-1][1] if u > points[-1][0] else points[0][1]

    return at


def _smooth(t):
    t = min(1.0, max(0.0, t))
    return t * t * (3 - 2 * t)


def speed_by_position(length, events, settings):
    """(positions in metres, reachable speed in m/s, achievable under the limits)."""
    n = settings.samples
    s = [length * i / n for i in range(n + 1)]
    profile = _profile(events, settings)
    target = [profile(i / n) / 3.6 for i in range(n + 1)]
    for zone in (e for e in events if e["type"] == "BRAKE"):
        a, b = int(round(zone["at"] * n)), int(round(zone["end"] * n))
        entry, leave = target[a], min(zone["speed"] / 3.6, target[a])
        for i in range(a, b + 1):
            ramp = (i - a) / max(1, b - a)
            target[i] = min(target[i], entry + (leave - entry) * ramp)
    stops = sorted((int(round(e["at"] * n)), e) for e in events if e["type"] == "STOP")
    for i, _e in stops:
        target[i] = 0.0
    ds = length / n
    v = list(target)
    if settings.standing_start:
        v[0] = 0.0
    for i in range(1, n + 1):  # cannot gain speed faster than the engine allows
        v[i] = min(v[i], math.sqrt(v[i - 1] ** 2 + 2 * settings.acceleration * ds))
    for i in range(n - 1, -1, -1):  # and must brake early enough for what comes
        v[i] = min(v[i], math.sqrt(v[i + 1] ** 2 + 2 * settings.deceleration * ds))
    return s, v


def solve(length, events, settings):
    """Per frame: distance (m), speed (m/s), drift angle (rad), handbrake and smoke."""
    if length <= 0.01:
        raise ValueError("The path has no length.")
    s, v = speed_by_position(length, events, settings)
    n = len(s) - 1
    stops = {int(round(e["at"] * n)): e for e in events if e["type"] == "STOP"}
    times, places, t = [0.0], [0.0], 0.0
    last = n
    for i, e in sorted(stops.items()):
        if not e["resume"]:
            last = min(last, i)
    for i in range(0, last + 1):
        if i:
            pace = v[i] + v[i - 1]
            if pace <= 1e-6:
                raise ValueError("The car cannot move: a speed of zero covers part of the path.")
            t += 2 * (s[i] - s[i - 1]) / pace
            times.append(t)
            places.append(s[i])
        if i in stops:
            t += max(0.0, stops[i]["hold"])
            times.append(t)
            places.append(s[i])
    dt = 1.0 / settings.fps
    count = int(math.ceil(t / dt - 1e-9)) + 1
    distance, k = [], 0
    for f in range(count):
        now = min(f * dt, t)
        while k + 1 < len(times) - 1 and times[k + 1] < now:
            k += 1
        a, b = times[k], times[min(k + 1, len(times) - 1)]
        w = (now - a) / (b - a) if b > a else 1.0
        distance.append(places[k] + (places[min(k + 1, len(places) - 1)] - places[k]) * w)
    speed = [0.0] + [(b - a) * settings.fps for a, b in zip(distance, distance[1:])]
    if count > 1 and not settings.standing_start:
        speed[0] = speed[1]
    drift, handbrake, smoke = [0.0] * count, [0.0] * count, [0.0] * count
    zones = sorted((e for e in events if e["type"] == "DRIFT"), key=lambda e: (e["priority"], e["at"]))
    for zone in zones:
        a, b = zone["at"] * length, zone["end"] * length
        blend = max(0.5, min(zone["blend"], (b - a) / 2))
        for f, d in enumerate(distance):
            if not a <= d <= b:
                continue
            w = _smooth((d - a) / blend) * _smooth((b - d) / blend)
            moving = _smooth(speed[f] / 3.0)
            angle = math.radians(zone["angle"]) * zone["strength"]
            drift[f] = angle * w * moving + drift[f] * (1 - w)
            if zone["smoke"]:
                smoke[f] = max(smoke[f], w * moving * min(1.0, abs(zone["angle"]) / 25.0))
            if zone["handbrake"] and d - a < blend * 0.8 and speed[f] > 2:
                handbrake[f] = 1.0
    return {"distance": distance, "speed": speed, "drift": drift, "handbrake": handbrake, "smoke": smoke,
            "duration": t}
