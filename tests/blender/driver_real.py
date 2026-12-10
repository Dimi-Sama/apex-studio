# SPDX-License-Identifier: GPL-3.0-or-later
"""Real characters in real cars. Local only: needs your own models and games.

    blender -b --factory-startup --disable-autoexec --python-exit-code 1 \
        --python tests/blender/driver_real.py -- OUT [--chars DIR] [--textures DIR]
        [--cars AC:bmw_m3_e30 ...] [--only NAME ...] [--video]
"""
import argparse
import json
import math
import sys
import time
from pathlib import Path

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import apex_studio  # noqa: E402
from apex_studio.animation import keys, sync  # noqa: E402
from apex_studio.core import scene as vscene  # noqa: E402
from apex_studio.driver_studio import animate, binding, cabin, character, diagnostics  # noqa: E402
from apex_studio.importers import builder  # noqa: E402
from apex_studio.importers.assetto_corsa import importer as ac  # noqa: E402
from apex_studio.importers.forza_horizon_6 import importer as fh6  # noqa: E402
from apex_studio.rigging import rig as rigging  # noqa: E402
from tests import render_util  # noqa: E402
from tests.bl_common import AC_CARS, FH_MEDIA, ROOT  # noqa: E402

args = argparse.ArgumentParser()
args.add_argument("out")
args.add_argument("--chars", default=str(ROOT / "test_assets/characters"))
args.add_argument("--textures", default="")
args.add_argument("--cars", nargs="*", default=["AC:bmw_m3_e30"])
args.add_argument("--only", nargs="*", default=[])
args.add_argument("--video", action="store_true")
args = args.parse_args(sys.argv[sys.argv.index("--") + 1:])
OUT = Path(args.out)
OUT.mkdir(parents=True, exist_ok=True)
apex_studio.register()

END = 96


def load_car(spec):
    game, car = spec.split(":")
    if game == "AC":
        asset = ac.load(AC_CARS / car)
    else:
        asset = fh6.load(FH_MEDIA, car)
    col = builder.build(asset, bpy.context)
    rigging.build(col, bpy.context)
    return col


def texture_folder(name):
    """The folder under --textures that matches a model file name."""
    if not args.textures:
        return ""
    words = {w for w in name.lower().replace("_", " ").split() if len(w) > 2}
    for folder in sorted(Path(args.textures).iterdir()):
        low = folder.name.lower()
        if folder.is_dir() and any(w in low or low in w for w in words):
            return str(folder)
    return args.textures


def drive_car(col):
    """A short manual drive: pull away, shift up twice, brake, turn."""
    rig = vscene.rig_of(col)
    for name, frames, values in (("gear", [1, 30, 58, 86], [1, 2, 3, 2]),
                                 ("throttle", [1, 24, 30, 36, 52, 58, 64, 72, 78, 96],
                                  [0.7, 0.9, 0.2, 0.9, 0.9, 0.2, 0.9, 0.9, 0.0, 0.0]),
                                 ("brake", [1, 72, 78, 92, 96], [0, 0, 0.8, 0.8, 0]),
                                 ("steering", [1, 40, 56, 72, 96], [0, 0, 0.35, -0.2, 0])):
        keys.write(rig, keys.channel_path(name), frames, values,
                   interpolation="CONSTANT" if name == "gear" else "LINEAR")
    travel, rows = 0.0, []
    for frame in range(1, END + 1):
        speed = 4.0 + 8.0 * min(1.0, frame / 70) - (6.0 * max(0, frame - 74) / 22)
        travel += speed / 24
        rows.append(travel)
    keys.write(rig, "location", list(range(1, END + 1)), [-v for v in rows], index=1)
    for wheel in ("FL", "FR", "RL", "RR"):
        keys.write(rig, keys.channel_path(f"dist_{wheel}"), list(range(1, END + 1)), rows)
    sync.generate(bpy.context, col, 1, END, "SPORT")


def contact_errors(context, root):
    """Distance from wrist and ankle to where they should be, this frame."""
    arm = root["apx_char"]
    depsgraph = context.evaluated_depsgraph_get()
    ev = arm.evaluated_get(depsgraph)
    helpers = binding.helpers_of(root)
    mapping = character.mapping_of(arm)
    out = {}
    for end in ("hand_L", "hand_R", "foot_L", "foot_R"):
        bone = ev.matrix_world @ ev.pose.bones[mapping.roles[end]].matrix
        target = helpers[end].evaluated_get(depsgraph).matrix_world
        out[end] = (bone.translation - target.translation).length
    return out


def limb_angles(context, root):
    arm = root["apx_char"]
    ev = arm.evaluated_get(context.evaluated_depsgraph_get())
    mapping = character.mapping_of(arm)
    out = {}
    for name, chain in (("elbow", ("upper_arm", "forearm", "hand")), ("knee", ("thigh", "shin", "foot"))):
        for side in "LR":
            a, b, c = (ev.pose.bones[mapping.roles[f"{r}_{side}"]].head for r in chain)
            out[f"{name}_{side}"] = math.degrees((a - b).angle(c - b))
    return out


def shots(col, root, folder, frames):
    scene = bpy.context.scene
    folder.mkdir(parents=True, exist_ok=True)
    seat = cabin.seat(col, binding.info(root)["seat"])["point"]
    rig = vscene.rig_of(col)
    x, y, z = seat
    views = {
        "side": ((x + 2.8, y - 0.2, z + 0.35), (x, y - 0.2, z + 0.12), 60, {"door", "glass", "body", "window",
                                                                              "light", "hood"}),
        "front": ((x * 0.3, y - 2.5, z + 0.85), (x * 0.7, y, z + 0.28), 62, set()),
        "over": ((x - 0.3, y + 0.22, z + 0.72), (x + 0.02, y - 0.45, z + 0.05), 20, set()),
        "feet": ((x - 0.42, y - 0.05, z + 0.3), (x + 0.02, y - 0.72, z - 0.22), 22, set()),
    }
    light = bpy.data.lights.new("cabin", "POINT")
    light.energy = 5
    lamp = bpy.data.objects.new("cabin", light)
    scene.collection.objects.link(lamp)
    for frame in frames:
        scene.frame_set(frame)
        offset = rig.matrix_world.translation.copy()
        lamp.location = Vector((x, y - 0.35, z + 0.55)) + offset
        for name, (pos, target, lens, hide) in views.items():
            cam = render_util.camera(Vector(pos) + offset, Vector(target) + offset, lens)
            cam.data.clip_start = 0.02
            for obj in vscene.objects(col):
                obj.hide_render = obj.get("apx_role") in hide
            scene.render.resolution_x, scene.render.resolution_y = 640, 480
            scene.render.engine = "BLENDER_EEVEE"
            scene.eevee.taa_render_samples = 8
            scene.render.filepath = str(folder / f"{name}_{frame:03d}.png")
            bpy.ops.render.render(write_still=True)
    for obj in vscene.objects(col):
        obj.hide_render = False


def video(col, root, path):
    scene = bpy.context.scene
    seat = Vector(cabin.seat(col, binding.info(root)["seat"])["point"])
    cam = render_util.camera(seat + Vector((-0.3, 0.22, 0.72)), seat + Vector((0.02, -0.45, 0.05)), 20)
    cam.data.clip_start = 0.02
    cam.parent = vscene.rig_of(col)
    scene.frame_start, scene.frame_end = 1, END
    scene.render.resolution_x, scene.render.resolution_y = 640, 480
    image = scene.render.image_settings
    image.media_type = "VIDEO"
    scene.render.ffmpeg.format, scene.render.ffmpeg.codec = "MPEG4", "H264"
    scene.render.filepath = str(path)
    bpy.ops.render.render(animation=True)
    image.media_type = "IMAGE"


report = []
files = [c for c in character.catalogue(args.chars)
         if not args.only or any(o.lower() in c["name"].lower() for o in args.only)]
if not files:
    print("DRIVER: no character files found in", args.chars)
for entry in files:
    for spec in args.cars:
        row = {"character": entry["name"], "format": entry["format"], "car": spec}
        report.append(row)
        tag = f"{entry['name']}__{spec.split(':')[1]}".replace(" ", "_")
        try:
            bpy.ops.wm.read_homefile(use_empty=True, use_factory_startup=True)
            scene = bpy.context.scene
            scene.render.fps = 24
            col = load_car(spec)
            render_util.studio(12)
            t = time.perf_counter()
            arm, notes = character.import_character(bpy.context, entry["path"], texture_folder(entry["name"]))
            row["import_s"] = round(time.perf_counter() - t, 2)
            mapping = character.mapping_of(arm)
            row.update(family=mapping.family, confidence=mapping.confidence, missing=mapping.missing,
                       notes=notes)
            for obj in character.meshes_of(arm):
                if "weapon" in obj.name.lower():
                    obj.hide_render = True
            t = time.perf_counter()
            root = binding.assign(bpy.context, col, arm, "DRIVER")
            row["seat_s"] = round(time.perf_counter() - t, 2)
            row["seating"] = binding.info(root)["report"]
            drive_car(col)
            t = time.perf_counter()
            row["events"] = animate.generate(bpy.context, root, 1, END)
            row["animate_s"] = round(time.perf_counter() - t, 2)
            worst, bends, previous, jump = {}, {}, None, 0.0
            for frame in range(1, END + 1):
                scene.frame_set(frame)
                for k, v in contact_errors(bpy.context, root).items():
                    worst[k] = max(worst.get(k, 0.0), v)
                angles = limb_angles(bpy.context, root)
                for k, v in angles.items():
                    low, high = bends.get(k, (v, v))
                    bends[k] = (min(low, v), max(high, v))
                if previous:
                    jump = max(jump, max(abs(angles[k] - previous[k]) for k in angles))
                previous = angles
            row["worst_contact_m"] = {k: round(v, 4) for k, v in worst.items()}
            row["joint_range_deg"] = {k: [round(a), round(b)] for k, (a, b) in bends.items()}
            row["largest_joint_step_deg"] = round(jump, 1)
            scene.frame_set(1)
            row["clipping"] = diagnostics.clipping(bpy.context, root)
            row["warnings"] = diagnostics.warnings(bpy.context, root)
            weights = {}
            for frame in range(1, END + 1):
                scene.frame_set(frame)
                for name in ("w_knob", "w_brake", "w_clutch"):
                    if root[name] > weights.get(name, (0.0, 1))[0]:
                        weights[name] = (root[name], frame)
            frames = sorted({1, *(f for _, f in weights.values())})
            shots(col, root, OUT / tag, frames)
            row["frames_rendered"] = frames
            if args.video:
                video(col, root, OUT / f"{tag}.mp4")
            probe = (1, 30, 58, 82)

            def wrists():
                out = []
                for frame in probe:
                    scene.frame_set(frame)
                    ev = arm.evaluated_get(bpy.context.evaluated_depsgraph_get())
                    roles = character.mapping_of(arm).roles
                    out += [(ev.matrix_world @ ev.pose.bones[roles[e]].matrix).translation.copy()
                            for e in ("hand_L", "hand_R", "foot_L", "foot_R")]
                return out

            live = wrists()
            t = time.perf_counter()
            animate.bake(bpy.context, root, 1, END)
            row["bake_s"] = round(time.perf_counter() - t, 2)
            row["bake_error_m"] = round(max((a - b).length for a, b in zip(live, wrists())), 4)
            blend = OUT / f"{tag}.blend"
            name = arm.name
            bpy.ops.wm.save_as_mainfile(filepath=str(blend), compress=True)
            bpy.ops.wm.open_mainfile(filepath=str(blend), use_scripts=False)
            scene, arm = bpy.context.scene, bpy.data.objects[name]
            root = binding.binding_of(arm, scene)
            row["reopen_error_m"] = round(max((a - b).length for a, b in zip(live, wrists())), 4)
            binding.release(bpy.context, root)
            row["released_clean"] = not arm.constraints and not any(
                c.name.startswith("APX") for b in arm.pose.bones for c in b.constraints)
            print("OK", tag, json.dumps({k: row[k] for k in ("worst_contact_m", "bake_error_m")}))
        except Exception as exc:  # report and carry on
            import traceback

            traceback.print_exc()
            row["error"] = f"{type(exc).__name__}: {exc}"
            print("FAIL", tag, row["error"])
(OUT / "driver_real.json").write_text(json.dumps(report, indent=1, ensure_ascii=False))
print(f"DRIVER: {sum('error' not in r for r in report)}/{len(report)} combinations ran")
