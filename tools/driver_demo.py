"""Local demo clips of Driver Studio with your own characters and games.

    blender -b --factory-startup --disable-autoexec --python-exit-code 1 \
        --python tools/driver_demo.py -- OUT CHARACTER_DIR TEXTURE_ROOT [CLIP ...]

The results contain game and character assets: keep them to yourself.
"""
import json
import math
import sys
import time
from pathlib import Path

import bpy
from mathutils import Vector

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import apex_studio  # noqa: E402
from apex_studio.animation import keys, sync  # noqa: E402
from apex_studio.core import scene as vscene  # noqa: E402
from apex_studio.driver_studio import animate, binding, cabin, character  # noqa: E402
from apex_studio.importers import builder  # noqa: E402
from apex_studio.importers.assetto_corsa import importer as ac  # noqa: E402
from apex_studio.rigging import rig as rigging  # noqa: E402
from apex_studio.sound_lab import bake, render  # noqa: E402
from apex_studio.style_lab import apply as style  # noqa: E402
from apex_studio.vfx import effects, particles  # noqa: E402,F401
from tests import render_util  # noqa: E402
from tests.bl_common import AC_CARS  # noqa: E402

OUT, CHARS, TEX = (Path(a) for a in sys.argv[sys.argv.index("--") + 1:][:3])
WANTED = sys.argv[sys.argv.index("--") + 4:]
OUT.mkdir(parents=True, exist_ok=True)
apex_studio.register()
END = 120


def new_scene(car):
    bpy.ops.wm.read_homefile(use_empty=True, use_factory_startup=True)
    scene = bpy.context.scene
    scene.render.fps = 24
    col = builder.build(ac.load(AC_CARS / car), bpy.context)
    rigging.build(col, bpy.context)
    render_util.studio(12)
    return scene, col, vscene.rig_of(col)


def person(name):
    entry = next(e for e in character.catalogue(CHARS) if name.lower() in e["name"].lower())
    words = name.lower().split()
    folder = next((f for f in TEX.iterdir() if any(w in f.name.lower() for w in words)), TEX)
    arm, _ = character.import_character(bpy.context, entry["path"], str(folder))
    for mesh in character.meshes_of(arm):
        if "weapon" in mesh.name.lower():
            mesh.hide_render = True
            mesh.hide_set(True)
    return arm


def drive(col, rig, gears=((1, 1), (36, 2), (72, 3), (104, 2)), curve=0.0, drift=False):
    frames = list(range(1, END + 1))
    keys.write(rig, keys.channel_path("gear"), [f for f, _ in gears], [g for _, g in gears],
               interpolation="CONSTANT")
    throttle, brake, steer = [], [], []
    for f in frames:
        lifting = any(abs(f - g) < 5 for g, _ in gears[1:])
        throttle.append(0.0 if f > 96 else 0.15 if lifting else 0.9)
        brake.append(0.85 if 96 < f < 114 else 0.0)
        steer.append(curve * math.sin(f / 17.0) if curve else 0.0)
    keys.write(rig, keys.channel_path("throttle"), frames, throttle)
    keys.write(rig, keys.channel_path("brake"), frames, brake)
    keys.write(rig, keys.channel_path("steering"), frames, steer)
    x = y = travel = 0.0
    xs, ys, yaws, travels = [], [], [], []
    for f in frames:
        speed = 5.0 + 9.0 * min(1.0, f / 90) - 8.0 * min(1.0, max(0, f - 96) / 20)
        yaw = (0.5 * math.sin(f / 22.0) if curve else 0.0)
        x, y = x + math.sin(yaw) * speed / 24, y - math.cos(yaw) * speed / 24
        travel += speed / 24
        xs.append(x), ys.append(y), yaws.append(yaw), travels.append(travel)
    keys.write(rig, "location", frames, xs, index=0)
    keys.write(rig, "location", frames, ys, index=1)
    keys.write(rig, "rotation_euler", frames, yaws, index=2)
    for wheel in ("FL", "FR", "RL", "RR"):
        keys.write(rig, keys.channel_path(f"dist_{wheel}"), frames, travels)
    if drift:
        keys.write(rig, keys.channel_path("drift_angle"), frames,
                   [0.42 * math.sin(f / 19.0) for f in frames])
        keys.write(rig, keys.channel_path("smoke"), frames, [0.9 if 20 < f < 100 else 0.0 for f in frames])
        keys.write(rig, keys.channel_path("wheel_spin"), frames, [f * 0.25 for f in frames])
    sync.generate(bpy.context, col, 1, END, "SPORT")


def camera(col, rig, seat, position, target, lens):
    x, y, z = cabin.seat(col, seat)["point"]
    mirror = 1.0 if x >= 0 else -1.0
    place = Vector((x + position[0] * mirror, y + position[1], z + position[2]))
    aim = Vector((x + target[0] * mirror, y + target[1], z + target[2]))
    cam = render_util.camera(place, aim, lens)
    cam.data.clip_start = 0.02
    cam.parent = rig
    light = bpy.data.lights.new("cabin", "POINT")
    light.energy = 4
    lamp = bpy.data.objects.new("cabin", light)
    bpy.context.scene.collection.objects.link(lamp)
    lamp.parent, lamp.location = rig, (x, y - 0.35, z + 0.55)
    return cam


VIEWS = {
    "over": ((-0.3, 0.22, 0.72), (0.02, -0.45, 0.05), 20),
    "shifter": ((-0.12, 0.12, 0.7), (-0.22, -0.4, 0.05), 26),
    "feet": ((-0.42, -0.05, 0.3), (0.02, -0.72, -0.22), 22),
    "dash": ((-0.55, -1.0, 0.65), (0.0, 0.0, 0.3), 26),
}


def render_view(scene, path, video=True, frame=1):
    scene.frame_start, scene.frame_end = 1, END
    scene.render.resolution_x, scene.render.resolution_y = 640, 360
    scene.render.engine = "BLENDER_EEVEE"
    scene.eevee.taa_render_samples = 8
    image = scene.render.image_settings
    if video:
        image.media_type = "VIDEO"
        f = scene.render.ffmpeg
        f.format, f.codec, f.audio_codec = "MPEG4", "H264", "AAC"
        scene.render.filepath = str(path)
        bpy.ops.render.render(animation=True)
        image.media_type = "IMAGE"
    else:
        scene.frame_set(frame)
        scene.render.filepath = str(path)
        bpy.ops.render.render(write_still=True)


def seat_and_animate(col, arm, seat="DRIVER", **options):
    root = binding.assign(bpy.context, col, arm, seat, options or None)
    animate.generate(bpy.context, root, 1, END)
    return root


def clip_manual():
    scene, col, rig = new_scene("bmw_m3_e30")
    seat_and_animate(col, person("Kafka"))
    drive(col, rig)
    animate.generate(bpy.context, binding.bindings(scene)[0], 1, END)
    keys.write(rig, keys.channel_path("exhaust_flame"), [35, 36, 40, 71, 72, 76], [0, 1, 0, 0, 1, 0])
    effects.build_flames(bpy.context, col, 1, END)
    manifest = bake.bake(bpy.context, [col], 1, END, render.Settings(perspective="INTERIOR"), OUT / "audio_manual",
                         ac_cars_dir=str(AC_CARS), name="manual")
    bake.add_strips(bpy.context, OUT / "audio_manual", manifest)
    scene.camera = camera(col, rig, "DRIVER", *VIEWS["shifter"])
    render_view(scene, OUT / "B_manual_shifting.mp4")
    scene.camera = camera(col, rig, "DRIVER", *VIEWS["feet"])
    render_view(scene, OUT / "E_pedals.mp4")
    bpy.ops.wm.save_as_mainfile(filepath=str(OUT / "B_manual.blend"), compress=True)


def clip_rhd():
    scene, col, rig = new_scene("ks_toyota_supra_mkiv")
    arm = person("Perlica")
    root = seat_and_animate(col, arm)
    drive(col, rig)
    animate.generate(bpy.context, root, 1, END)
    scene.camera = camera(col, rig, "DRIVER", *VIEWS["over"])
    render_view(scene, OUT / "C_right_hand_drive.mp4")


def clip_drift():
    scene, col, rig = new_scene("ks_toyota_ae86_drift")
    arm = person("ZZZ")
    root = seat_and_animate(col, arm, "DRIVER", lean_gain=1.6, grip_angle=78.0)
    drive(col, rig, curve=0.5, drift=True)
    animate.generate(bpy.context, root, 1, END)
    scene.camera = camera(col, rig, "DRIVER", *VIEWS["dash"])
    render_view(scene, OUT / "D_drift_cornering.mp4")


def clip_two():
    scene, col, rig = new_scene("bmw_m3_e30")
    one, two = person("Lynae"), person("Lucia")
    first = seat_and_animate(col, one)
    second = seat_and_animate(col, two, "PASSENGER", recline=18.0, hands="LAP", gaze_in=45.0)
    drive(col, rig, curve=0.15)
    for root in (first, second):
        animate.generate(bpy.context, root, 1, END)
    x, y, z = cabin.seat(col, "DRIVER")["point"]
    cam = render_util.camera((0.05, y - 1.7, z + 0.75), (0.0, y, z + 0.32), 40)
    cam.parent = rig
    scene.camera = cam
    for name, (px, power) in {"a": (0.35, 5), "b": (-0.35, 5)}.items():
        light = bpy.data.lights.new(name, "POINT")
        light.energy = power
        lamp = bpy.data.objects.new(name, light)
        scene.collection.objects.link(lamp)
        lamp.parent, lamp.location = rig, (px, y - 0.55, z + 0.55)
    render_view(scene, OUT / "F_driver_and_passenger.mp4")
    render_view(scene, OUT / "G_realistic.png", video=False, frame=40)
    style.apply(bpy.context, col, "RETRO")
    render_view(scene, OUT / "G_cel.png", video=False, frame=40)
    style.apply(bpy.context, col, "REALISTIC")
    blend = OUT / "F_two_occupants.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(blend), compress=True)

    # the same file with the extension disabled must give the same pose
    def pose():
        scene = bpy.context.scene
        scene.frame_set(60)
        out = []
        for name in sorted(o.name for o in scene.objects if o.type == "ARMATURE"):
            ev = bpy.data.objects[name].evaluated_get(bpy.context.evaluated_depsgraph_get())
            out += [(ev.matrix_world @ ev.pose.bones[b].matrix).translation.copy()
                    for b in ("ORG-hand.L", "ORG-hand.R", "ORG-foot.R", "head") if b in ev.pose.bones]
        return out

    with_it = pose()
    apex_studio.unregister()
    bpy.ops.wm.open_mainfile(filepath=str(blend), use_scripts=False)
    worst = max((a - b).length for a, b in zip(with_it, pose()))
    print(f"DEMO extension disabled: largest difference {worst:.6f} m over {len(with_it)} points")
    apex_studio.register()


def clip_path():
    from apex_studio.animation import path_tools

    scene, col, rig = new_scene("bmw_m3_e30")
    seat_and_animate(col, person("Kafka"))
    curve = path_tools.new_curve(bpy.context, col, [(0, 0, 0), (0, -25, 0), (12, -50, 0), (12, -80, 0)])
    scene.apex.path, scene.apex.start = curve, 1
    scene.apex_path.cruise, scene.apex_path.do_audio = 45.0, True
    for kind, values in (("SPEED", {"at": 20, "speed": 70}), ("DRIFT", {"at": 35, "end": 60, "angle": 25}),
                         ("BRAKE", {"at": 62, "end": 78, "speed": 20}), ("STOP", {"at": 92, "hold": 1.5})):
        bpy.ops.apex.path_event_add(kind=kind, **values)
    bpy.ops.wm.save_as_mainfile(filepath=str(OUT / "J_path.blend"), compress=True)  # audio needs a folder
    t = time.perf_counter()
    bpy.ops.apex.bake_everything()
    print("DEMO path", scene.apex_path.report.replace("\n", " | "), f"in {time.perf_counter() - t:.1f} s")
    global END
    END = scene.apex.end
    (x, y, z) = (0.0, 0.0, 0.0)
    cam = render_util.camera((x + 5.5, y - 6.5, z + 2.4), (0.0, 0.0, 0.7), 40)
    cam.parent = rig
    cam.parent_type, cam.parent_bone = "BONE", "MCH_Body"
    bone = rig.data.bones["MCH_Body"]
    frame = bone.matrix_local.copy()
    frame.translation = bone.tail_local
    cam.matrix_parent_inverse = frame.inverted()
    scene.camera = cam
    render_view(scene, OUT / "J_path_bake_everything.mp4")
    scene.camera = camera(col, rig, "DRIVER", *VIEWS["dash"])
    render_view(scene, OUT / "J_path_driver.mp4")
    bpy.ops.wm.save_as_mainfile(filepath=str(OUT / "J_path.blend"), compress=True)


def benchmark():
    out = {}
    for count in (1, 2, 4):
        scene, col, rig = new_scene("bmw_m3_e30" if count <= 2 else "ks_porsche_panamera")
        names = ["Kafka", "Perlica", "ZZZ", "Lynae"][:count]
        seats = ["DRIVER", "PASSENGER", "REAR_LEFT", "REAR_RIGHT"]
        people = [person(n) for n in names]
        t = time.perf_counter()
        roots = []
        for arm, seat in zip(people, seats):
            try:
                roots.append(binding.assign(bpy.context, col, arm, seat))
            except ValueError as exc:
                print("DEMO seat refused:", seat, exc)
        row = {"seat_s": round(time.perf_counter() - t, 3), "seated": len(roots)}
        drive(col, rig)
        t = time.perf_counter()
        rows = sync.sample_rows(bpy.context, col, 1, END)
        for root in roots:
            animate.generate(bpy.context, root, 1, END, rows=rows)
        row["animate_s"] = round(time.perf_counter() - t, 3)
        t = time.perf_counter()
        for f in range(1, END + 1):
            scene.frame_set(f)
        row["evaluation_fps_headless"] = round(END / (time.perf_counter() - t), 1)
        t = time.perf_counter()
        animate.bake_all(bpy.context, roots, 1, END)
        row["bake_s"] = round(time.perf_counter() - t, 3)
        if count == 4:
            for root in roots:
                animate.unbake(bpy.context, root)
            x, y, z = cabin.seat(col, "DRIVER")["point"]
            cam = render_util.camera((x + 2.7, y + 0.35, z + 0.45), (x, y + 0.45, z + 0.15), 45)
            cam.parent = rig
            scene.camera = cam
            for obj in vscene.objects(col):
                obj.hide_render = obj.get("apx_role") in {"door", "glass", "body", "window", "light", "hood"}
            render_view(scene, OUT / "F_four_seats.png", video=False, frame=20)
        out[f"{count}"] = row
        print("DEMO bench", count, json.dumps(row))
    (OUT / "benchmark.json").write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    for name, func in (("manual", clip_manual), ("rhd", clip_rhd), ("drift", clip_drift), ("two", clip_two),
                       ("path", clip_path),
                       ("bench", benchmark)):
        if not WANTED or name in WANTED:
            func()
            print("DEMO done", name)
