# SPDX-License-Identifier: GPL-3.0-or-later
"""Lay a drawn line onto road surfaces (no bpy).

`hits(x, y)` returns every upward surface under that column as (z, normal_z).
The line is followed from its start, so that on a bridge over a road, or in a
tunnel under one, the level already being driven is kept.
"""
import math
from dataclasses import dataclass


@dataclass
class Settings:
    step: float = 2.0        # sampling distance, m
    offset: float = 0.0      # lift above the surface, m
    max_step: float = 1.0    # largest height surprise accepted between samples, m
    bank: bool = True
    half_width: float = 0.8  # lateral probes for the bank, about half a track width
    smoothing: float = 6.0   # window of the height and bank filters, m
    max_slope: float = 0.4


def resample(points, step):
    """Even samples along a polyline of (x, y, z)."""
    out = [tuple(points[0])]
    carry = 0.0
    for a, b in zip(points, points[1:]):
        size = math.dist(a[:2], b[:2])
        if size < 1e-9:
            continue
        at = step - carry
        while at <= size + 1e-9:
            t = at / size
            out.append(tuple(a[i] + (b[i] - a[i]) * t for i in range(3)))
            at += step
        carry = (carry + size) % step
    if math.dist(out[-1][:2], points[-1][:2]) > step * 0.25:
        out.append(tuple(points[-1]))
    else:
        out[-1] = tuple(points[-1])
    return out


def _pick(found, expected, limit, min_up=0.5):
    best = None
    for z, up in found:
        if up < min_up:
            continue
        gap = abs(z - expected)
        if (limit is None or gap <= limit) and (best is None or gap < abs(best - expected)):
            best = z
    return best


def _average(values, radius):
    if radius <= 0 or len(values) < 3:
        return list(values)
    out = []
    for i in range(len(values)):
        r = min(radius, i, len(values) - 1 - i)  # the ends stay exactly where they are
        window = values[i - r:i + r + 1]
        out.append(sum(window) / len(window))
    return out


def project(line, hits, s, start_z=None):
    """Returns (points, bank, report): snapped (x, y, z), bank angle per point
    (radians, positive = left side higher) and what could not be found."""
    samples = resample(line, s.step)
    heights = [None] * len(samples)
    reference = samples[0][2] if start_z is None else start_z
    last, slope, last_at = None, 0.0, 0.0
    travelled = 0.0
    for i, p in enumerate(samples):
        if i:
            travelled += math.dist(p[:2], samples[i - 1][:2])
        found = hits(p[0], p[1])
        if last is None:
            z = _pick(found, reference, None)
        else:
            gap = travelled - last_at
            expected = last + slope * gap
            z = _pick(found, expected, s.max_step + 0.15 * max(0.0, gap - s.step))
        if z is None:
            continue
        if last is not None and travelled > last_at:
            slope = max(-s.max_slope, min(s.max_slope, (z - last) / (travelled - last_at)))
        heights[i], last, last_at = z, z, travelled
    known = [i for i, z in enumerate(heights) if z is not None]
    report = {"samples": len(samples), "missed": len(samples) - len(known), "snapped": len(known)}
    if not known:
        return [tuple(p) for p in samples], [0.0] * len(samples), report

    for i in range(len(heights)):  # fill gaps from the neighbours that were found
        if heights[i] is not None:
            continue
        before = max((k for k in known if k < i), default=None)
        after = min((k for k in known if k > i), default=None)
        if before is None:
            heights[i] = heights[after]
        elif after is None:
            heights[i] = heights[before]
        else:
            t = (i - before) / (after - before)
            heights[i] = heights[before] + (heights[after] - heights[before]) * t

    radius = int(s.smoothing / s.step / 2)
    banks = [0.0] * len(samples)
    if s.bank:
        for i, p in enumerate(samples):
            a, b = samples[max(0, i - 1)], samples[min(len(samples) - 1, i + 1)]
            dx, dy = b[0] - a[0], b[1] - a[1]
            size = math.hypot(dx, dy)
            if size < 1e-6:
                continue
            # travelling along (dx, dy), the left side is (-dy, dx)
            side = (-dy / size * s.half_width, dx / size * s.half_width)
            left = _pick(hits(p[0] + side[0], p[1] + side[1]), heights[i], 0.5)
            right = _pick(hits(p[0] - side[0], p[1] - side[1]), heights[i], 0.5)
            if left is not None and right is not None:
                banks[i] = math.atan2(left - right, 2 * s.half_width)
        limit = math.radians(35)
        banks = [max(-limit, min(limit, v)) for v in _average(banks, radius)]
    heights = _average(heights, radius)
    points = [(p[0], p[1], z + s.offset) for p, z in zip(samples, heights)]
    return points, banks, report
