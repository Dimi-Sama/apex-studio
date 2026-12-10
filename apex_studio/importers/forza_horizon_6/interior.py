# SPDX-License-Identifier: GPL-3.0-or-later
"""Pedals, gear lever, handbrake, pop-ups, windows and transmission of an FH6 car."""
import re

import numpy as np

from ...core.vehicle import MovablePart
from .. import parts

PEDALS = (("gas", "pedal_throttle", "boneGas"), ("brake", "pedal_brake", "boneBrake"),
          ("clutch", "pedal_clutch", "boneClutch"))
ANCHORS = {"anchor_gas": "foot_throttle", "anchor_brake": "foot_brake", "anchor_clutch": "foot_clutch",
           "anchor_lefthand": "hand_wheel_L", "anchor_righthand": "hand_wheel_R", "anchor_shifter": "hand_knob"}
WINDOW_KEYS = {"door_L": "window_FL", "door_R": "window_FR", "door_RL": "window_RL", "door_RR": "window_RR"}


def apply(asset, bones, shift, metadata):
    """`bones`: skeleton positions in vehicle space before grounding by `shift`."""
    bones = {k: v + shift for k, v in bones.items()}

    named = {}
    for word, key, _bone in PEDALS:
        members = [m for m in asset.meshes if f"pedal{word}" in m.name.lower()]
        if members:
            named[key] = float(np.vstack([m.positions for m in members])[:, 0].mean())
    # some cars keep one pedal in the shared "pedals" mesh
    shared = [m for m in asset.meshes if ".pedals_" in m.name.lower() or m.name.lower().startswith("pedals_a.pedals")]
    extra = parts.split_pedals(asset, shared, named) if named else {}
    for word, key, bone in PEDALS:
        members = [m for m in asset.meshes if f"pedal{word}" in m.name.lower()] + extra.get(key, [])
        if not members:
            continue
        for m in members:
            m.role, m.movable = "pedal", key
        points = np.vstack([m.positions for m in members])
        asset.movables[key] = parts.pedal_part(key, points, bones.get(bone),
                                               "game pedal bone" if bone in bones else "geometry estimate",
                                               0.95 if bone in bones else 0.6)

    _shifter(asset, bones)

    levers = [m for m in asset.meshes if "handbrake" in m.name.lower() or m.bone.startswith("boneHandBrake")]
    pivot = next((v for k, v in bones.items() if k.startswith("boneHandBrake")), None)
    if levers and pivot is not None:
        for m in levers:
            m.role, m.movable = "handbrake", "handbrake"
        asset.movables["handbrake"] = MovablePart("handbrake", tuple(map(float, pivot)), (1.0, 0.0, 0.0),
                                                  parts.HANDBRAKE_ANGLE, 0.85, "game handbrake bone")

    for side in "LR":
        bone = f"boneHeadlight{side}"
        members = [m for m in asset.meshes if m.bone == bone]
        if members and bone in bones:
            for m in members:
                m.movable = f"popup_{side}"
            asset.movables[f"popup_{side}"] = MovablePart(
                f"popup_{side}", tuple(map(float, bones[bone])), (1.0, 0.0, 0.0), parts.POPUP_ANGLE, 0.85,
                "game headlight bone")

    _windows(asset)
    for bone, name in ANCHORS.items():
        if bone in bones:
            asset.anchors[name] = tuple(float(v) for v in bones[bone])
    parts.driver_anchors(asset)
    _metadata(asset, metadata)


def _shifter(asset, bones):
    knob = bones.get("anchor_shifter")
    members = [m for m in asset.meshes
               if "shifterassy" in m.name.lower() and "base" not in m.name.lower()]
    if knob is None or not members:
        return
    near = []
    for m in members:
        labels = parts.components(m.positions, m.triangles)
        keep = np.zeros(len(m.positions), dtype=bool)
        for label in np.unique(labels):
            island = labels == label
            centre = m.positions[island].mean(0)
            if np.hypot(*(centre[:2] - knob[:2])) < 0.09 and centre[2] < knob[2] + 0.08:
                keep |= island
        if keep.any():
            near.append((m, keep))
    if not near:
        return
    bottom = min(float(m.positions[k, 2].min()) for m, k in near)
    part = parts.lever_part(knob, bottom, "game shifter anchor", 0.9)
    for m, keep in near:
        m.role, m.movable = "shifter", "shifter"
        m.weights = parts.lever_weights(m.positions, bottom, float(knob[2])) * keep
    asset.movables["shifter"] = part


def _windows(asset):
    groups = {}
    for m in asset.meshes:
        leaf = m.node_path.replace("\\", "/").lower().split("/")[-1]
        pane = re.match(r"glass(lf|rf|lr|rr)", leaf) or (
            asset.materials[m.material].category in ("glass", "glass_tint") and parts.is_side_glass(m.positions))
        if pane and m.movable in WINDOW_KEYS and m.bone.startswith("boneDoor"):
            groups.setdefault(m.movable, []).append(m)
    for door, members in groups.items():
        points = np.vstack([m.positions for m in members])
        if not parts.is_side_glass(points):
            continue
        key = WINDOW_KEYS[door]
        panels = [m.positions for m in asset.meshes if m.movable == door and m.role == "door"]
        part = parts.window_part(key, points, np.vstack(panels) if panels else None, door)
        for m in members:
            m.role, m.movable = "window", key
        asset.movables[key] = part
        note = parts.slide_report(part, float(np.ptp(points[:, 2])))
        if note:
            asset.diagnostics.warn(note)


def _metadata(asset, meta):
    """Transmission and engine facts from media/Audio/ModularCars (plain XML)."""
    gears_ui = meta.get("GearsInternal", "")
    crack = meta.get("GearCrack", "")
    clutch = "pedal_clutch" in asset.movables
    if "Stick" in gears_ui or (crack == "Manual" and clutch):
        kind = "manual"
    elif re.search("Paddle|Sequential", gears_ui + crack):
        kind = "sequential"
    elif re.search("Tiptronic|Automatic", gears_ui) or crack in ("DCT", "DSG"):
        kind = "automatic"
    else:
        kind = "manual" if clutch else "unknown"
    count = 5 if 0 < asset.year < 2000 else 6
    source = "game audio configuration" if gears_ui or crack else "pedal layout"
    asset.transmission = {"type": kind, "gears": count, "source": f"{source}; gear count estimated"}
    engine = meta.get("Engine", "")
    match = re.match(r"G_(I3|I4|I5|I6|V6|V8|V10|V12|F4|F6|F12|W16|R\d?)([A-Z]*)_", engine)
    if match:
        aspiration = "turbo" if "T" in match.group(2) else "supercharged" if "S" in match.group(2) else "natural"
        asset.engine = {"layout": match.group(1), "aspiration": aspiration, "source": "FH6 engine mapping",
                        "backfire": meta.get("Backfire", ""), "samples": engine}
    elif engine.startswith("E_"):
        asset.engine = {"layout": "electric", "aspiration": "none", "source": "FH6 engine mapping"}


def read_metadata(media, car_id):
    """Plain XML properties of a car's stock audio setup; {} when absent."""
    out = {}
    folder = media / "Audio" / "ModularCars"
    for suffix in ("Model", "Engine"):
        try:
            text = (folder / f"{car_id}-{suffix}.xml").read_text("utf-8-sig", "replace")
        except OSError:
            continue
        out.update(dict(re.findall(r'<Property Name="(\w+)" Value="([^"]*)"', text)))
        out.update({k: v for k, v in re.findall(r'<Channel Name="(Engine|Exhaust|Intake)" Stock="([^"]*)"', text)})
    return out
