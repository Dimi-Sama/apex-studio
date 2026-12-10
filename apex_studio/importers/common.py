# SPDX-License-Identifier: GPL-3.0-or-later
"""Source-independent classification helpers shared by importers (no bpy)."""
import re

import numpy as np

_CATEGORY_RULES = [
    ("glass", r"glass|window|windscreen|windshield|vetro|^gls"),
    ("carbon", r"carbon"),
    ("chrome", r"chrome|mirror_finish"),
    ("tyre", r"tyre|\btire|tire_|tread"),
    ("disc", r"brake.?dis[ck]|rotor"),
    ("caliper", r"caliper"),
    ("leather", r"leather|(?<!base)skin_seat"),
    ("fabric", r"fabric|alcantara|cloth|nylon|felt|carpet|stitch|seatbelt"),
    ("rubber", r"rubber|gomma"),
    ("rim", r"\brim|rim_|wheelpaint|\blip\b|center_cap"),
    ("display", r"digital|screen|display|lcd|nav\b"),
    ("black", r"blackhole|zero.?black|backfac"),
    ("plastic", r"plastic|plastik"),
    ("metal", r"metal|steel|alum|titanium|iron|anodi|gunmetal|screw|rivet|lug"),
    ("paint", r"car_?paint|\bpaint\b|body_?paint|ext_?paint|carrozzeria|bodywork"),
    ("interior", r"\bint\b|int_|interior|cockpit|dash|seat"),
]


def category_from_name(text, default="generic"):
    t = text.lower()
    # painted trim is metal/plastic, not body paint
    if re.search(r"paint(ed)?_?metal|metal_?paint", t):
        return "metal"
    for category, pattern in _CATEGORY_RULES:
        if re.search(pattern, t):
            return category
    return default


def light_group(text, centre):
    """Light group of a lamp mesh from its names and vehicle-space position."""
    t = text.lower()
    left = centre[0] > 0
    if re.search(r"indicator|blinker|\bturn|arrow|freccia|marker", t):
        return "indicator_l" if left else "indicator_r"
    if re.search(r"fog", t):
        return "fog"
    if re.search(r"drl|daytime", t):
        return "drl"
    if re.search(r"revers|retro|backup", t):
        return "reverse"
    if re.search(r"brake|stop|chmsl|third", t):
        return "brake"
    rear = centre[1] > 0
    if re.search(r"tail|rear_?light|taillight", t):
        return "tail"
    if re.search(r"high.?beam|abbagliant", t):
        return "high"
    if re.search(r"head.?light|front_?light|beam|\blhl|\brhl|headlight", t):
        return "tail" if rear else "head"
    if re.search(r"light|lamp|led|faro|luci", t):
        return "tail" if rear else "head"
    return ""


def cluster_points(points, radius=0.12):
    """Greedy clustering; returns cluster centres (used to find exhaust tips)."""
    clusters = []
    for p in points:
        for c in clusters:
            if np.linalg.norm(c[0] / c[1] - p) < radius:
                c[0] += p
                c[1] += 1
                break
        else:
            clusters.append([p.copy(), 1])
    return [tuple(c[0] / c[1]) for c in clusters if c[1] >= 8]


def find_exhausts(meshes, name_of):
    """Rear-most openings of meshes whose names mention the exhaust."""
    tips = []
    rear_end = max((m.positions[:, 1].max() for m in meshes if len(m.positions)), default=0.0)
    for m in meshes:
        if not re.search(r"exhaust|muffler|tail.?pipe|scarico", name_of(m), re.I):
            continue
        p = m.positions
        if not len(p) or p[:, 1].max() < rear_end - 0.65:
            continue
        rear = p[p[:, 1] > p[:, 1].max() - 0.03]
        tips += list(rear)
    return sorted(cluster_points(np.array(tips)) if tips else [], key=lambda c: -c[1])[:6]


def hinge_for(kind, positions, wheel_side=0):
    """Estimate (pivot, axis, open_angle) for a door/hood/trunk from its bbox."""
    lo, hi = positions.min(0), positions.max(0)
    mid = (lo + hi) / 2
    if kind == "door":
        side = 1 if mid[0] > 0 else -1
        pivot = (side * max(abs(lo[0]), abs(hi[0])) * 0.93, float(lo[1]) + 0.04, float(mid[2]))
        return pivot, (0.0, 0.0, 1.0), side * -1.15
    if kind == "hood":
        pivot = (0.0, float(hi[1]) - 0.02, float(hi[2]) - 0.03)
        return pivot, (1.0, 0.0, 0.0), -0.9
    if kind == "trunk":
        pivot = (0.0, float(lo[1]) + 0.02, float(hi[2]) - 0.03)
        return pivot, (1.0, 0.0, 0.0), 1.1
    return tuple(float(v) for v in mid), (1.0, 0.0, 0.0), 0.0
