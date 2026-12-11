# SPDX-License-Identifier: GPL-3.0-or-later
"""Assetto Corsa AI spline files, fast_lane.ai and pit_lane.ai (no bpy).

Layout, version 7: int32 version, count, lap time, samples; `count` points of
(x, y, z, length, id); int32 extra count and 18 floats per point of which the
speed, left/right half widths and camber are used here.
"""
import math
import struct
from dataclasses import dataclass, field


class AiError(ValueError):
    pass


@dataclass
class AiLine:
    points: list = field(default_factory=list)  # vehicle space (Z up, -Y forward)
    speed: list = field(default_factory=list)   # m/s of the recorded AI, may be empty
    left: list = field(default_factory=list)    # metres to the track edge
    right: list = field(default_factory=list)

    def length(self):
        return sum(math.dist(a, b) for a, b in zip(self.points, self.points[1:]))


def convert(x, y, z):
    return (x, -z, y)


def parse(data):
    if len(data) < 16:
        raise AiError("not an AI line (file too short)")
    version, count, _lap, _samples = struct.unpack_from("<4i", data, 0)
    if version != 7:
        raise AiError(f"unsupported AI line version {version}")
    if not 2 <= count <= 2_000_000 or 16 + count * 20 > len(data):
        raise AiError("truncated or implausible AI line")
    line = AiLine()
    for i in range(count):
        x, y, z = struct.unpack_from("<3f", data, 16 + i * 20)
        if not all(map(math.isfinite, (x, y, z))):
            raise AiError("AI line holds invalid positions")
        line.points.append(convert(x, y, z))
    at = 16 + count * 20
    if at + 4 <= len(data):
        extra = struct.unpack_from("<i", data, at)[0]
        if extra == count and at + 4 + extra * 72 <= len(data):
            for i in range(extra):
                values = struct.unpack_from("<18f", data, at + 4 + i * 72)
                line.speed.append(values[0])
                line.left.append(values[5])
                line.right.append(values[6])
    return line


def portion(points, start=0.0, end=1.0):
    """Points between two fractions of the length (wraps when start > end)."""
    lengths = [0.0]
    for a, b in zip(points, points[1:]):
        lengths.append(lengths[-1] + math.dist(a, b))
    total = lengths[-1]
    low, high = start * total, end * total
    if low <= high:
        return [p for p, d in zip(points, lengths) if low - 1e-6 <= d <= high + 1e-6]
    return ([p for p, d in zip(points, lengths) if d >= low - 1e-6]
            + [p for p, d in zip(points, lengths) if d <= high + 1e-6])


def _off_chord(p, a, b):
    ab = [b[i] - a[i] for i in range(3)]
    size = sum(v * v for v in ab)
    t = 0.0 if size == 0 else max(0.0, min(1.0, sum((p[i] - a[i]) * ab[i] for i in range(3)) / size))
    return math.dist(p, [a[i] + ab[i] * t for i in range(3)])


def simplify(points, tolerance=0.2, spacing=12.0):
    """Indices to keep: Ramer-Douglas-Peucker with a longest allowed gap."""
    if len(points) <= 2:
        return list(range(len(points)))
    keep = {0, len(points) - 1}
    stack = [(0, len(points) - 1)]
    while stack:
        first, last = stack.pop()
        if last - first < 2:
            continue
        worst, index = 0.0, 0
        for i in range(first + 1, last):
            d = _off_chord(points[i], points[first], points[last])
            if d > worst:
                worst, index = d, i
        if worst <= tolerance:
            if math.dist(points[first], points[last]) <= spacing:
                continue
            index = (first + last) // 2
        keep.add(index)
        stack += [(first, index), (index, last)]
    return sorted(keep)
