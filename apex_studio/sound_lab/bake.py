# SPDX-License-Identifier: GPL-3.0-or-later
"""Sound Lab in Blender: read the shared vehicle state, write WAV files next to
the project and put them in the Sequencer."""
import hashlib
import json
import time
from dataclasses import asdict
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector

from ..animation import sync
from ..core import scene as vscene
from ..materials import pbr
from . import dsp, profiles, render
from .sources import ac, fh6

STRIP_TAG = "apx_audio"
MANIFEST = "apex_audio.json"


def library_folder():
    return pbr.cache_dir().parent / "sound_profiles"


def default_profile(col, ac_cars_dir=""):
    """The best honest source for a vehicle: its AC bank, else a procedural
    voice from what is known about its engine."""
    data = vscene.get_data(col)
    engine = data.get("engine_settings", {})
    if data.get("source_game") == "AC" and ac_cars_dir:
        bank = ac.bank_of(Path(ac_cars_dir) / data.get("vehicle_id", ""))
        ok, why = ac.usable(bank) if bank is not None else (False, "it has no sound bank")
        if ok:
            out = profiles.Profile(
                name=f"AC bank: {data.get('display_name', '')}", kind="ac", bank=str(bank),
                turbo=data.get("engine", {}).get("aspiration") == "turbo",
                notes="Layers inferred from sample names in the car's own bank.")
            if data.get("transmission", {}).get("type") == "sequential":
                out.transmission_sound = "SEQUENTIAL"
        else:
            out = fh6.profile(data)
            out.notes = f"The car's own recordings are not used: {why}. {out.notes}"
    else:
        out = fh6.profile(data)
    out.idle = float(engine.get("idle", out.idle))
    out.redline = float(engine.get("redline", out.redline))
    return out


def get_profile(col, ac_cars_dir=""):
    text = col.get("apx_sound")
    if text:
        return profiles.Profile.from_json(text)
    return default_profile(col, ac_cars_dir)


def set_profile(col, profile):
    col["apx_sound"] = profile.to_json()
    data = vscene.get_data(col)
    # the drivetrain estimate uses the same idle and redline as the sound
    data["engine_settings"] = {"idle": profile.idle, "redline": profile.redline}
    vscene.set_data(col, data)


def decode(path):
    """OGG and FLAC through Blender's audio library."""
    import aud

    sound = aud.Sound(str(path))
    rate, _channels = sound.specs
    return np.asarray(sound.data(), np.float32), int(rate)


def _camera_track(context, state):
    """(positions, right vectors) of the active camera for every state frame."""
    scene = context.scene
    camera = scene.camera
    if camera is None:
        return None
    current, positions, rights = scene.frame_current, [], []
    with vscene.quiet(context):
        for frame in state.frames:
            scene.frame_set(frame)
            matrix = camera.evaluated_get(context.evaluated_depsgraph_get()).matrix_world
            positions.append(tuple(matrix.translation))
            rights.append(tuple((matrix.to_3x3() @ Vector((1, 0, 0))).normalized()))
    scene.frame_set(current)
    return np.array(positions), np.array(rights)


def listener(context, state, perspective):
    """(perspective actually used, listener track or None)."""
    car = np.asarray(state.position, float)
    forward = np.asarray(state.forward, float)
    right = np.cross(forward, (0, 0, 1))
    if perspective == "ROADSIDE":
        middle = len(car) // 2
        point = car[middle] + right[middle] * 7.0 + (0, 0, 1.5)
        away = car[middle] - point
        side = np.cross(away / np.linalg.norm(away), (0, 0, 1))
        return perspective, (np.tile(point, (len(car), 1)), np.tile(side, (len(car), 1)))
    if perspective == "CHASE":
        return perspective, (car - forward * 6.0 + (0, 0, 1.8), right)
    if perspective in ("EXTERIOR", "AUTO"):
        track = _camera_track(context, state)
        if track is None:
            return "EXTERIOR", None
        if perspective == "AUTO":
            local = track[0] - car
            along = np.sum(local * forward, axis=1)
            across = np.sum(local * right, axis=1)
            inside = (np.abs(along) < 1.2) & (np.abs(across) < 0.75) & (local[:, 2] > 0.4) & (local[:, 2] < 1.6)
            if inside.mean() > 0.5:
                return "INTERIOR", None
            return "AUTO", track
        return "EXTERIOR", track
    return perspective, None


def _fingerprint(state, profile, settings):
    digest = hashlib.sha1()
    for values in (state.rpm, state.throttle, state.gear, state.speed, state.engine_load, state.flame):
        digest.update(np.round(np.asarray(values, float), 3).tobytes())
    digest.update(json.dumps([sorted(state.extra.items()), asdict(settings), profile.to_json(),
                              [list(map(float, p)) for p in state.position[::6]]], default=float).encode())
    return digest.hexdigest()


def _safe(name):
    return "".join(c if c.isalnum() or c in "-_" else "_" for c in name)[:48]


def bake(context, cols, start, end, settings, folder, stems=True, ac_cars_dir="", name="apex"):
    """Render the vehicles' audio for [start, end] into `folder`."""
    if end <= start:
        raise ValueError("End must be after Start.")
    started = time.perf_counter()
    folder = Path(folder)
    parts, per_vehicle, report, warnings, events, prints = [], [], [], [], [], []
    for col in cols:
        profile = get_profile(col, ac_cars_dir)
        state = sync.sample_state(context, col, start, end, int(col.get("apx_backfire_seed", settings.seed)))
        perspective, track = listener(context, state, settings.perspective)
        local = render.Settings(**{**asdict(settings), "perspective": perspective})
        samples = render.load_samples(profile, local, decode)
        mono, source, found, notes = render.vehicle_stems(state, profile, local, samples)
        placed = render.place_listener(state, mono, local, track)
        parts.append(placed)
        per_vehicle.append((col, placed))
        report.append({"vehicle": vscene.get_data(col).get("display_name", col.name), "profile": profile.name,
                       "perspective": perspective, **source})
        warnings += notes
        events += [(t, kind) for t, kind in found]
        prints.append(_fingerprint(state, profile, local))
    final, more = render.master(parts, settings)
    warnings += more
    files = {}
    names = list(final) if stems else ["Master"]
    for stem in names:
        if stem != "Master" and not final[stem].any():
            continue
        files[stem] = dsp.write_wav(folder / f"{_safe(name)}_{stem}.wav", final[stem], settings.rate,
                                    settings.bits).name
    if stems and len(per_vehicle) > 1:
        for col, placed in per_vehicle:
            total = sum(placed.values())
            gain = min(1.0, settings.peak / max(float(np.abs(total).max()), 1e-6))
            label = _safe(vscene.get_data(col).get("display_name", col.name))
            files[label] = dsp.write_wav(folder / f"{_safe(name)}_vehicle_{label}.wav", total * gain,
                                         settings.rate, settings.bits).name
    analysis = dsp.analyse(final["Master"], settings.rate)
    out = {
        "frames": [start, end], "fps": context.scene.render.fps / context.scene.render.fps_base,
        "files": files, "vehicles": report, "warnings": warnings, "analysis": analysis,
        "events": sorted((round(float(t), 3), kind) for t, kind in events),
        "fingerprint": hashlib.sha1("".join(prints).encode()).hexdigest(),
        "seconds_to_render": round(time.perf_counter() - started, 3),
        "settings": asdict(settings), "name": name,
        "collections": [c.name for c in cols],
    }
    (folder / f"{_safe(name)}_{MANIFEST}").write_text(json.dumps(out, indent=1), encoding="utf-8")
    return out


def is_stale(context, folder, name="apex", ac_cars_dir=""):
    """Whether the animation or profile changed since the last bake."""
    path = Path(folder) / f"{_safe(name)}_{MANIFEST}"
    if not path.is_file():
        return True
    old = json.loads(path.read_text(encoding="utf-8"))
    settings = render.Settings(**old["settings"])
    prints = []
    for col_name in old["collections"]:
        col = bpy.data.collections.get(col_name)
        if col is None:
            return True
        profile = get_profile(col, ac_cars_dir)
        state = sync.sample_state(context, col, *old["frames"], int(col.get("apx_backfire_seed", settings.seed)))
        perspective, _track = listener(context, state, settings.perspective)
        local = render.Settings(**{**asdict(settings), "perspective": perspective})
        prints.append(_fingerprint(state, profile, local))
    return hashlib.sha1("".join(prints).encode()).hexdigest() != old["fingerprint"]


def remove_strips(scene, name=None):
    """Remove only the strips Apex Studio added."""
    editor = scene.sequence_editor
    if editor is None:
        return 0
    mine = [s for s in editor.strips if STRIP_TAG in s and (name is None or s[STRIP_TAG] == name)]
    sounds = [s.sound for s in mine]
    for strip in mine:
        editor.strips.remove(strip)
    for sound in sounds:
        if sound is not None and sound.users == 0:
            bpy.data.sounds.remove(sound)
    return len(mine)


def add_strips(context, folder, manifest):
    """Put the master (and muted stems) in the Sequencer at the baked frames."""
    scene = context.scene
    folder = Path(folder)
    remove_strips(scene, manifest["name"])
    editor = scene.sequence_editor_create()
    used = [s.channel for s in editor.strips]
    channel = max(used, default=0) + 1
    start = int(manifest["frames"][0])
    order = ["Master"] + [k for k in manifest["files"] if k != "Master"]
    for offset, stem in enumerate(order):
        path = str(folder / manifest["files"][stem])
        if bpy.data.filepath:
            path = bpy.path.relpath(path)
        strip = editor.strips.new_sound(f"APX {stem}", path, channel=channel + offset, frame_start=start)
        strip[STRIP_TAG] = manifest["name"]
        strip.mute = stem != "Master"
    return len(order)
