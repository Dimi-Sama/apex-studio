# SPDX-License-Identifier: GPL-3.0-or-later
"""Pedals, gear lever, handbrake, pop-ups, windows and transmission of an AC car."""
import re

import numpy as np

from ...core.vehicle import MovablePart
from .. import parts
from . import ac_data, ksanim

LEVER_NAME = re.compile(r"gear_?knob|gear_?lever|gear_?stick|gear_?shift|shifter(?!_?pad)|"
                        r"^gear_?(leather|rubber|boot)", re.I)
BOOT_NAME = re.compile(r"guaina|cuffia|gaiter|int_shift_base|(gear|shift)\w{0,8}(boot|rubber|leather)", re.I)
PEDAL_NAME = re.compile(r"pedal|pedali|clutch_?p|brake_?p|throttle_?p|accelerator", re.I)


def apply(asset, model, car_dir):
    nodes = {}
    for node in model.nodes:
        nodes.setdefault(node.name, node)
    anim = car_dir / "animations"
    _pedals(asset)
    _shifter(asset, nodes, anim)
    _handbrake(asset, nodes)
    _popups(asset, model, nodes, anim)
    _windows(asset)
    parts.driver_anchors(asset)
    _transmission(asset, car_dir)


def _under(mesh, name):
    return name in mesh.node_path.split("/")


def _position(node):
    m = node.matrix[3, :3]
    return np.array([m[0], -m[2], m[1]], dtype=float)


def _pedals(asset):
    candidates = [m for m in asset.meshes if not m.wheel and not m.movable
                  and PEDAL_NAME.search(f"{m.node_path} {m.material}")
                  and float(m.positions[:, 2].max()) < 0.9 and float(m.positions[:, 1].mean()) < 0.2]
    parts.split_pedals(asset, candidates, {})
    for key in parts.PEDAL_TRAVEL:
        members = [m for m in asset.meshes if m.movable == key]
        if members:
            points = np.vstack([m.positions for m in members])
            asset.movables[key] = parts.pedal_part(key, points, source="separate pedal geometry")


def _shifter(asset, nodes, anim):
    moving = [n for n in ksanim.moving_nodes(anim / "car_shift.ksanim")
              if n in nodes and not re.search(r"paddle|wheel|steer|cockpit", n, re.I)]
    interior = [m for m in asset.meshes if m.role in ("interior", "body") and not m.movable and not m.wheel]
    members = [m for m in interior
               if any(_under(m, n) for n in moving) or LEVER_NAME.search(m.node_path.split("/")[-1])
               or LEVER_NAME.search((m.node_path.split("/") + ["", ""])[-2])]
    # keep only what sits together around the lever, not paddles or buttons
    members = [m for m in members if np.ptp(m.positions, axis=0).max() < 0.6]
    if not members:
        return
    knob_point = max(members, key=lambda m: m.positions[:, 2].max())
    top = knob_point.positions[np.argmax(knob_point.positions[:, 2])]
    members = [m for m in members if np.hypot(*(m.positions.mean(0)[:2] - top[:2])) < 0.2]
    points = np.vstack([m.positions for m in members])
    knob_z = float(points[:, 2].max()) - 0.02
    holders = [n for n in moving if any(_under(m, n) for m in members)]
    if holders:
        pivot_node = max(holders, key=lambda n: sum(_under(m, n) for m in members))
        pivot = _position(nodes[pivot_node])
        source, confidence = "AC gear shift animation", 0.9
    else:
        pivot, source, confidence = None, "gear lever names", 0.65
    centre = points[points[:, 2] > knob_z - 0.04].mean(0)
    bottom = float(pivot[2]) if pivot is not None and 0.05 < knob_z - pivot[2] < 0.6 else float(points[:, 2].min())
    part = parts.lever_part((centre[0], centre[1], knob_z), bottom, source, confidence)
    for m in members:
        m.role, m.movable = "shifter", "shifter"
        boot = BOOT_NAME.search(f"{m.node_path.split('/')[-1]} {m.material}")
        m.weights = parts.boot_weights(m.positions) if boot else parts.lever_weights(m.positions, bottom, knob_z)
    for m in asset.meshes:
        if m.movable or m.wheel or not BOOT_NAME.search(f"{m.node_path.split('/')[-1]} {m.material}"):
            continue
        near = np.hypot(*(m.positions.mean(0)[:2] - top[:2])) < 0.12
        if near and np.ptp(m.positions, axis=0).max() < 0.3 and m.positions[:, 2].max() < knob_z:
            m.role, m.movable = "shifter", "shifter"
            m.weights = parts.boot_weights(m.positions)
    asset.movables["shifter"] = part


def _handbrake(asset, nodes):
    members = [m for m in asset.meshes if not m.movable and m.role in ("interior", "body")
               and re.search(r"hand_?brake|freno_?a_?mano|(?<![a-z])e_?brake", m.node_path, re.I)]
    if not members:
        return
    points = np.vstack([m.positions for m in members])
    centre = points.mean(0)
    if abs(centre[0]) > 0.35 or centre[2] > 0.8:  # a handbrake sits low, between the seats
        asset.diagnostics.warn("A part named like a handbrake is not where one would be; left in place.")
        return
    named = [n for name, n in nodes.items() if re.fullmatch(r"hand_?brake\d*", name, re.I)]
    pivot = _position(named[0]) if named else np.array(
        [points[:, 0].mean(), points[:, 1].max(), points[:, 2].min()])
    if np.linalg.norm(pivot - points.mean(0)) > 0.5:
        pivot = np.array([points[:, 0].mean(), points[:, 1].max(), points[:, 2].min()])
    forward = points[:, 1].mean() < pivot[1]
    for m in members:
        m.role, m.movable = "handbrake", "handbrake"
    asset.movables["handbrake"] = MovablePart(
        "handbrake", tuple(map(float, pivot)), (1.0, 0.0, 0.0),
        parts.HANDBRAKE_ANGLE if forward else -parts.HANDBRAKE_ANGLE, 0.8 if named else 0.6,
        "handbrake node" if named else "geometry estimate")


def _popups(asset, model, nodes, anim):
    """Lamp pods that lights.ksanim raises."""
    for name, frames in ksanim.parse(anim / "lights.ksanim").items():
        node = nodes.get(name)
        if node is None:
            continue
        axis, angle = ksanim.rotation(frames)
        if axis is None or angle < 0.2:
            continue
        members = [m for m in asset.meshes if _under(m, name) and not m.wheel and not m.movable]
        if not members:
            continue
        points = np.vstack([m.positions for m in members])
        centre = points.mean(0)
        if centre[1] > -0.8:  # only front lamps pop up
            continue
        pivot = _position(node)
        side = "L" if centre[0] > 0 else "R"
        key = f"popup_{side}"
        for m in members:
            m.movable = key
        # raise the front of the pod whatever the source's sign convention
        sign = -1.0 if centre[1] < pivot[1] else 1.0
        asset.movables[key] = MovablePart(key, tuple(map(float, pivot)), (1.0, 0.0, 0.0),
                                          sign * min(angle, 1.2), 0.8, "AC light animation")


def _windows(asset):
    keys = {"door_L": "window_FL", "door_R": "window_FR", "door_RL": "window_RL", "door_RR": "window_RR"}
    for door, key in keys.items():
        panes = [m for m in asset.meshes if m.movable == door
                 and asset.materials[m.material].category in ("glass", "glass_tint", "lens")
                 and float(m.positions[:, 2].mean()) > 0.65 and parts.is_side_glass(m.positions)]
        if not panes:
            continue
        points = np.vstack([m.positions for m in panes])
        body = [m.positions for m in asset.meshes if m.movable == door and m not in panes]
        part = parts.window_part(key, points, np.vstack(body) if body else None, door)
        for m in panes:
            m.role, m.movable = "window", key
        asset.movables[key] = part
        note = parts.slide_report(part, float(np.ptp(points[:, 2])))
        if note:
            asset.diagnostics.warn(note)


def _transmission(asset, car_dir):
    ui = ac_data.read_json(car_dir / "ui" / "ui_car.json")
    tags = " ".join(str(t) for t in ui.get("tags", []) or []).lower()
    box = ac_data.read_ini(car_dir / "data" / "drivetrain.ini").get("GEARS", {})
    count = ac_data.fnum(box, "COUNT")
    source = []
    if re.search(r"sequential", tags):
        kind = "sequential"
    elif re.search(r"semi-?auto|paddle", tags):
        kind = "sequential"
    elif re.search(r"\bautomatic\b", tags):
        kind = "automatic"
    elif re.search(r"manual|h-?pattern|stick", tags):
        kind = "manual"
    else:
        kind = "manual" if "pedal_clutch" in asset.movables else "unknown"
    source.append("ui_car.json tags" if kind != "unknown" else "not stated by the car")
    if count:
        source.append("gear count from drivetrain.ini")
    else:
        count = 5 if 0 < asset.year < 2000 else 6
        source.append("gear count estimated")
    asset.transmission = {"type": kind, "gears": int(count), "source": "; ".join(source)}
    layout = re.search(r"\b(i3|i4|i5|i6|v6|v8|v10|v12|flat ?4|flat ?6|boxer|rotary|wankel)\b", tags)
    if layout:
        word = layout.group(1).replace(" ", "")
        word = {"flat4": "F4", "flat6": "F6", "boxer": "F4", "rotary": "R2", "wankel": "R2"}.get(word, word.upper())
        asset.engine = {"layout": word, "aspiration": "turbo" if "turbo" in tags else "natural",
                        "source": "ui_car.json tags"}
    elif "turbo" in tags:
        asset.engine = {"layout": "", "aspiration": "turbo", "source": "ui_car.json tags"}
