"""Six audio scenarios (A-F) with numeric checks and preview videos.

Run: blender -b --factory-startup --python-exit-code 1 --python tests/blender/audio_scenarios.py -- OUT [--video]
Needs both games. Output contains game-derived audio and renders: never commit or share it.
"""
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import bpy  # noqa: E402
import numpy as np  # noqa: E402

import apex_studio  # noqa: E402
from apex_studio.animation import presets, sync  # noqa: E402
from apex_studio.cinematics import cameras  # noqa: E402
from apex_studio.importers import builder  # noqa: E402
from apex_studio.importers.assetto_corsa import importer as ac  # noqa: E402
from apex_studio.importers.forza_horizon_6 import importer as fh  # noqa: E402
from apex_studio.rigging import rig as rigging  # noqa: E402
from apex_studio.sound_lab import bake, dsp, profiles, render  # noqa: E402
from apex_studio.vfx import effects  # noqa: E402
from tests import render_util  # noqa: E402
from tests.bl_common import AC_CARS, FH_MEDIA  # noqa: E402

args = sys.argv[sys.argv.index("--") + 1:]
OUT = Path(args[0])
OUT.mkdir(parents=True, exist_ok=True)
VIDEO = "--video" in args
apex_studio.register()
summary, failed = {}, []


def fresh():
    bpy.ops.wm.read_homefile(use_empty=True, use_factory_startup=True)
    scene = bpy.context.scene
    scene.render.fps = 24
    return scene


def car(spec, offset=0.0):
    game, name = spec.split(":")
    asset = ac.load(AC_CARS / name) if game == "AC" else fh.load(FH_MEDIA, name, max_texture=512)
    col = builder.build(asset, bpy.context)
    rig, _ = rigging.build(col, bpy.context)
    rig.location.x = offset
    return col, rig


def key(rig, channel, frames, values):
    sync.keys.write(rig, sync.keys.channel_path(channel), frames, values)


def flame_sync(col, manifest, start, end):
    """Each visible flame onset must have a burst in the exhaust stem."""
    state = sync.sample_state(bpy.context, col, start, end)
    onsets = [t for t, _p in state.backfires]
    stem = OUT / manifest["name"] / manifest["files"].get("Exhaust", manifest["files"]["Master"])
    data, rate = dsp.read_wav(stem)
    mono = dsp.highpass(data.mean(1), rate, 900)
    hits = 0
    for t in onsets:
        a = int(t * rate)
        after = np.abs(mono[a:a + int(0.04 * rate)]).max(initial=0)
        before = np.abs(mono[max(0, a - int(0.06 * rate)):max(1, a - int(0.01 * rate))]).max(initial=0)
        hits += bool(after > before * 1.3)
    return {"flames": len(onsets), "heard_at_same_time": hits}


def finish(label, cols, end, settings, scene, camera=True):
    folder = OUT / label
    manifest = bake.bake(bpy.context, cols, 1, end, settings, folder, ac_cars_dir=str(AC_CARS), name=label)
    a = manifest["analysis"]
    row = {"vehicles": manifest["vehicles"], "seconds": round(a["duration"], 3),
           "expected_seconds": round(end / 24, 3), "render_seconds": manifest["seconds_to_render"],
           "events": len(manifest["events"]), "warnings": manifest["warnings"],
           **{k: round(a[k], 4) for k in ("peak", "rms", "dc", "max_step", "centroid_hz", "clipped_samples",
                                          "silent_blocks")}}
    if abs(a["duration"] - end / 24) > 0.002 or a["clipped_samples"] or a["silent"] or a["dc"] > 0.03:
        failed.append(label)
    if VIDEO and camera:
        started = time.perf_counter()
        bake.add_strips(bpy.context, folder, manifest)
        render_util.studio(1)
        scene.render.engine = "BLENDER_WORKBENCH"
        scene.display.shading.color_type = "TEXTURE"
        scene.render.resolution_x, scene.render.resolution_y = 640, 360
        scene.frame_start, scene.frame_end = 1, end
        scene.render.image_settings.media_type = "VIDEO"
        scene.render.ffmpeg.format = "MPEG4"
        scene.render.ffmpeg.codec = "H264"
        scene.render.ffmpeg.audio_codec = "AAC"
        scene.render.filepath = str(OUT / f"{label}.mp4")
        bpy.ops.render.render(animation=True)
        row["video_seconds"] = round(time.perf_counter() - started, 1)
    summary[label] = row
    print("SCENARIO", label, json.dumps(row)[:600])
    return manifest


# A: stationary revving, AC bank with its backfire samples, flames in sync
scene = fresh()
col, rig = car("AC:ks_toyota_supra_mkiv")
end = sync.neutral_rev(bpy.context, col, 1, blips=3, strength=1.0)
effects.build_flames(bpy.context, col, 1, end)
cameras.create(bpy.context, col, "REAR_ROLLING")
manifest = finish("A_stationary_rev", [col], end, render.Settings(perspective="EXHAUST"), scene)
summary["A_stationary_rev"]["flame_sync"] = flame_sync(col, manifest, 1, end)

# B: manual acceleration with shifts
scene = fresh()
col, rig = car("AC:bmw_m3_e30")
end = presets.apply(bpy.context, col, "ACCEL", 1, duration=7.0)
effects.build_flames(bpy.context, col, 1, end)
cameras.create(bpy.context, col, "SIDE_ROLLING")
manifest = finish("B_manual_acceleration", [col], end, render.Settings(), scene)
summary["B_manual_acceleration"]["gear_changes"] = [e for e in manifest["events"] if e[1].startswith("shift")]
summary["B_manual_acceleration"]["flame_sync"] = flame_sync(col, manifest, 1, end)

# C: drift
scene = fresh()
col, rig = car("AC:ks_toyota_ae86_drift")
end = presets.apply(bpy.context, col, "DRIFT", 1, duration=7.0)
effects.build_particles(bpy.context, col, 1, end)
cameras.create(bpy.context, col, "DRIFT_TRACKING")
finish("C_drift", [col], end, render.Settings(), scene)

# D: roadside pass with Doppler
scene = fresh()
col, rig = car("FH6:MAZ_Miata_94")
end = presets.apply(bpy.context, col, "HIGHWAY", 1, duration=6.0)
camera = cameras.create(bpy.context, col, "ROADSIDE")
scene.frame_set(end // 2)
middle = rig.pose.bones["CTRL_Master"].location.copy()
camera.location = (middle.x + 6.0, middle.y, 1.4)
finish("D_roadside_pass", [col], end, render.Settings(perspective="EXTERIOR", fade_in=0.3, fade_out=0.5), scene)
data, rate = dsp.read_wav(OUT / "D_roadside_pass" / "D_roadside_pass_Master.wav")
mono = data.mean(1)
parts = np.array_split(mono, 6)
summary["D_roadside_pass"]["level_by_sixth"] = [round(float(np.sqrt(np.mean(p ** 2))), 4) for p in parts]

# E: interior, driver window opens half way through
scene = fresh()
col, rig = car("FH6:MAZ_Miata_94")
end = presets.apply(bpy.context, col, "CRUISE", 1, duration=8.0)
key(rig, "window_FL", [1, 72, 120, end], [0.0, 0.0, 1.0, 1.0])
cameras.create(bpy.context, col, "DRIVER")
finish("E_interior_window", [col], end, render.Settings(perspective="INTERIOR"), scene)
data, rate = dsp.read_wav(OUT / "E_interior_window" / "E_interior_window_Exhaust.wav")
high = dsp.highpass(data.mean(1), rate, 2000)
summary["E_interior_window"]["high_band_closed_vs_open"] = [
    round(float(np.sqrt(np.mean(high[int(a * rate):int(b * rate)] ** 2))), 5) for a, b in ((0.5, 2.8), (5.3, 7.6))]

# F: two vehicles
scene = fresh()
first, rig_a = car("AC:ks_mazda_miata")
second, rig_b = car("FH6:LAM_Countach_88", 3.0)
end = presets.apply(bpy.context, first, "ACCEL", 1, duration=6.0)
presets.apply(bpy.context, second, "ACCEL", 1, speed=0.8, duration=6.0)
cameras.create(bpy.context, first, "FRONT_ROLLING")
manifest = finish("F_two_vehicles", [first, second], end, render.Settings(), scene)
summary["F_two_vehicles"]["files"] = sorted(manifest["files"])

(OUT / "scenarios.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
print(f"SCENARIOS: {len(summary) - len(failed)}/{len(summary)} numeric checks ok; failed: {failed}")
for label, row in summary.items():
    print(label, {k: row[k] for k in row if k in ("flame_sync", "level_by_sixth", "high_band_closed_vs_open",
                                                  "gear_changes", "files")})
sys.exit(1 if failed else 0)
