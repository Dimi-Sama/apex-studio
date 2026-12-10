# SPDX-License-Identifier: GPL-3.0-or-later
"""The .apxrec recording format and signal processing (no bpy).

{"format": "apxrec", "version": 1, "game": "AC"|"FH6", "vehicle": str,
 "timestamp": iso8601, "rate": Hz, "coordinates": str, "channels": [...],
 "missing": [...], "duration": s, "samples": {"t": [...], channel: [...]}}
"""
import json
import math
from datetime import datetime, timezone
from pathlib import Path

VERSION = 1
COORDINATES = "metres; +Z up, -Y forward, +X left; steering +1 left"
EXPECTED = ("x", "y", "z", "speed", "throttle", "brake", "handbrake", "rpm", "gear", "steering", "drift_angle",
            "slip", "accel", "omega_FL", "omega_FR", "omega_RL", "omega_RR",
            "comp_FL", "comp_FR", "comp_RL", "comp_RR")


def make(game, vehicle, samples):
    """`samples`: list of (time_seconds, dict)."""
    if not samples:
        raise ValueError("Nothing was recorded.")
    t0 = samples[0][0]
    times = [t - t0 for t, _ in samples]
    channels = [c for c in EXPECTED if c in samples[0][1]]
    duration = times[-1]
    return {
        "format": "apxrec", "version": VERSION, "game": game, "vehicle": vehicle,
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "rate": round((len(times) - 1) / duration, 2) if duration > 0 else 0.0,
        "coordinates": COORDINATES, "channels": channels,
        "missing": [c for c in EXPECTED if c not in channels], "duration": duration,
        "samples": {"t": times, **{c: [s.get(c, 0.0) for _, s in samples] for c in channels}},
    }


def save(path, recording):
    Path(path).write_text(json.dumps(recording), "utf-8")


def load(path):
    path = Path(path)
    if path.stat().st_size > 256 * 1024 * 1024:
        raise ValueError("Recording is too large.")
    data = json.loads(path.read_text("utf-8"))
    if not isinstance(data, dict) or data.get("format") != "apxrec":
        raise ValueError("Not an Apex Studio recording.")
    if data.get("version") != VERSION:
        raise ValueError(f"Unsupported recording version {data.get('version')}.")
    samples = data.get("samples", {})
    n = len(samples.get("t", []))
    if n < 2 or any(len(v) != n for v in samples.values()):
        raise ValueError("Recording is empty or inconsistent.")
    return data


def resample(times, values, new_times):
    """Linear interpolation, clamped at both ends."""
    out, j = [], 0
    for t in new_times:
        while j + 1 < len(times) and times[j + 1] <= t:
            j += 1
        if j + 1 >= len(times) or t <= times[j]:
            out.append(values[j])
        else:
            span = times[j + 1] - times[j]
            a = (t - times[j]) / span if span > 0 else 0.0
            out.append(values[j] * (1 - a) + values[j + 1] * a)
    return out


def smooth(values, radius):
    """Centred moving average with edge-preserving shrinking windows."""
    if radius <= 0:
        return list(values)
    n, out = len(values), []
    for i in range(n):
        r = min(radius, i, n - 1 - i)
        window = values[i - r:i + r + 1]
        out.append(sum(window) / len(window))
    return out


def unwrap(angles):
    out, previous = [], None
    for a in angles:
        if previous is not None:
            a += round((previous - a) / (2 * math.pi)) * 2 * math.pi
        out.append(a)
        previous = a
    return out


def reduce_keys(times, values, tolerance):
    """Ramer-Douglas-Peucker on a time series: indices of keys to keep."""
    n = len(values)
    if n <= 2 or tolerance <= 0:
        return list(range(n))
    keep = {0, n - 1}
    stack = [(0, n - 1)]
    while stack:
        a, b = stack.pop()
        span = times[b] - times[a]
        worst, index = tolerance, None
        for i in range(a + 1, b):
            line = values[a] + (values[b] - values[a]) * ((times[i] - times[a]) / span if span else 0.0)
            error = abs(values[i] - line)
            if error > worst:
                worst, index = error, i
        if index is not None:
            keep.add(index)
            stack += [(a, index), (index, b)]
    return sorted(keep)


def headings(xs, ys, speeds):
    """Travel heading (rotation about Z, 0 = facing -Y) along a trajectory."""
    n = len(xs)
    out = [None] * n
    for i in range(n):
        a, b = max(0, i - 1), min(n - 1, i + 1)
        dx, dy = xs[b] - xs[a], ys[b] - ys[a]
        if math.hypot(dx, dy) > 0.02:
            angle = math.atan2(dx, -dy)
            out[i] = angle + math.pi if speeds and speeds[i] < -0.3 else angle
    known = next((v for v in out if v is not None), 0.0)
    for i in range(n):
        if out[i] is None:
            out[i] = known
        known = out[i]
    return unwrap(out)
