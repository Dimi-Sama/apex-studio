# SPDX-License-Identifier: GPL-3.0-or-later
"""Bring a vehicle saved by v0.1 up to the v0.2 rig without reimporting it.

Meshes, materials, transforms, animation, effects and styles stay. When the
source game is installed its files are read again only to learn which existing
meshes are pedals, windows and so on.
"""
from dataclasses import asdict
from pathlib import Path

import bpy
import numpy as np

from ..importers import builder, parts
from ..importers.assetto_corsa import importer as ac
from ..importers.forza_horizon_6 import importer as fh
from ..rigging import manual
from ..rigging import rig as rigging
from . import scene as vscene
from . import steam

PARTS = ("window", "pedal", "shifter", "handbrake", "popup")


def needs_upgrade(col):
    return vscene.get_data(col).get("rig_version", 1) < 2


def _source_asset(data, extra_libraries):
    """The car read again from the game, or (None, why not)."""
    game, car = data.get("source_game"), data.get("vehicle_id", "")
    if game not in ("AC", "FH6"):
        return None, "adopted model: there are no game files to read"
    found = steam.detect(game, extra_libraries)
    if not found.cars_dir:
        return None, f"{game} was not found"
    lod = int("".join(c for c in data.get("lod", "")[:4] if c.isdigit()) or 0)
    try:
        if game == "AC":
            return ac.load(Path(found.cars_dir) / car, lod=lod), ""
        return fh.load(Path(found.cars_dir).parent, car, lod=lod, max_texture=64), ""
    except Exception as exc:  # any unreadable source falls back to geometry
        return None, f"could not read the game files ({exc})"


def _match(col, asset):
    """(matched part meshes, unmatched mesh names). Objects are recognised by
    their source node and vertex count; names are only a tie break, because
    Blender renames duplicates."""
    existing = {}
    for obj in sorted(vscene.objects(col), key=lambda o: o.name):
        existing.setdefault((obj.get("apx_source", ""), len(obj.data.vertices)), []).append(obj)
    matched, missed = [], []
    for mesh in asset.meshes:
        if mesh.movable.split("_")[0] not in PARTS:
            continue
        candidates = existing.get((mesh.node_path[-200:], len(mesh.positions)), [])
        obj = next((o for o in candidates if o.name.startswith(mesh.name[:40])),
                   candidates[0] if candidates else None)
        if obj is None:
            missed.append(mesh.name)
        else:
            candidates.remove(obj)
            matched.append((obj, mesh))
    return matched, missed


def _geometry_fallback(col):
    """Without game files: windows from side glass in doors, pedals by name."""
    found = []
    for obj in vscene.objects(col):
        door = obj.get("apx_movable", "")
        material = obj.active_material
        category = material.get("apx_category", "") if material else ""
        points = vscene.world_points(obj)
        if door.startswith("door_") and category in ("glass", "glass_tint", "lens") and \
                points[:, 2].mean() > 0.65 and parts.is_side_glass(points):
            found.append((obj, {"door_L": "window_FL", "door_R": "window_FR", "door_RL": "window_RL",
                                "door_RR": "window_RR"}[door]))
            continue
        name = obj.name.lower()
        for word, key in (("pedalgas", "pedal_throttle"), ("pedalbrake", "pedal_brake"),
                          ("pedalclutch", "pedal_clutch")):
            if word in name:
                found.append((obj, key))
    return found


def upgrade(context, col, extra_libraries=()):
    """Returns a list of lines describing what was added or could not be."""
    data = vscene.get_data(col)
    report = []
    saved = rigging.remove(col)
    context.view_layer.update()
    asset, why = _source_asset(data, extra_libraries)
    movables = data.setdefault("movables", {})
    if asset is not None:
        matched, missed = _match(col, asset)

        keys = set()
        for obj, mesh in matched:
            obj["apx_role"], obj["apx_movable"] = mesh.role, mesh.movable
            if mesh.weights is not None:
                builder.set_weights(obj, mesh.weights)
            manual._move_to_collection(col, obj, mesh.role)
            keys.add(mesh.movable)
        offset = _offset(col, data, asset)
        for key in keys:
            part = asdict(asset.movables[key])
            part["pivot"] = [float(v) for v in np.array(part["pivot"]) + offset]
            movables[key] = part
        data["anchors"] = {k: [float(x) for x in np.array(v) + offset] for k, v in asset.anchors.items()}
        data["transmission"], data["engine"] = asset.transmission, asset.engine
        report.append(f"Added from the game files: {', '.join(sorted(keys)) or 'no moving interior part'}")
        if missed:
            report.append(f"{len(missed)} part meshes do not exist separately in this scene (for example a pedal "
                          "cut from a shared mesh); reimport the car if you need them")
        vscene.set_data(col, data)
    else:
        vscene.set_data(col, data)
        found = _geometry_fallback(col)
        for obj, key in found:
            obj["apx_movable"] = key
            obj["apx_role"] = manual.PART_ROLES[key.split("_")[0]]
        for key in sorted({k for _o, k in found}):
            manual.recalculate_movable(col, key)
        report.append(f"Game files not used: {why}")
        report.append("Added from geometry: "
                      + (", ".join(sorted({k for _o, k in found})) or "nothing; map parts by hand"))
        data = vscene.get_data(col)
    data = vscene.get_data(col)
    data["rig_version"] = 2
    vscene.set_data(col, data)
    if saved:
        context.view_layer.update()
        rig, warnings = rigging.build(col, context, previous=saved)
        _keep_manual_channels(rig)
        report += warnings
    bpy.context.view_layer.update()
    return report


def _offset(col, data, asset):
    """Where the scene's car sits relative to a fresh import (wheel centres)."""
    old = [np.array(w["center"]) for _k, w in sorted(data.get("wheels", {}).items())]
    new = [np.array(w.center) for _k, w in sorted(asset.wheels.items())]
    if len(old) != len(new) or not old:
        return np.zeros(3)
    return np.mean(old, axis=0) - np.mean(new, axis=0)


def _keep_manual_channels(rig):
    """v0.1 animation authored on gear/rpm/brake keeps priority over estimates."""
    from ..animation import sync

    for name in ("gear", "rpm", "brake", "throttle"):
        if sync.keyed(rig, name):
            rig[f"override_{name}"] = 1.0
    if rig.animation_data and rig.animation_data.action and sync.keyed(rig, "brake_auto"):
        rig["auto_brake"] = 1.0
        if not sync.keyed(rig, "brake"):
            rig["override_brake"] = 0.0
    for name in ("gear", "rpm"):
        if sync.keyed(rig, f"{name}_auto") and not sync.keyed(rig, name):
            rig[f"auto_{name}"] = 1.0
    rig.update_tag()
