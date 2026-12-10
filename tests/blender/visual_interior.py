"""Close-up contact sheets of the moving interior.

Run: blender -b --factory-startup --python-exit-code 1 --python tests/blender/visual_interior.py -- OUT AC:id FH6:id ...
Renders contain game assets: keep them out of the repository.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import bpy  # noqa: E402
import numpy as np  # noqa: E402
from mathutils import Vector  # noqa: E402

import apex_studio  # noqa: E402
from apex_studio.core import scene as vscene  # noqa: E402
from apex_studio.importers import builder  # noqa: E402
from apex_studio.importers.assetto_corsa import importer as ac  # noqa: E402
from apex_studio.importers.forza_horizon_6 import importer as fh  # noqa: E402
from apex_studio.rigging import rig as rigging  # noqa: E402
from tests import render_util  # noqa: E402
from tests.bl_common import AC_CARS, FH_MEDIA  # noqa: E402

W, H = 640, 360


def sheet(paths, columns, target):
    images = []
    for path in paths:
        img = bpy.data.images.load(str(path))
        pixels = np.empty(W * H * 4, np.float32)
        img.pixels.foreach_get(pixels)
        images.append(pixels.reshape(H, W, 4))
        bpy.data.images.remove(img)
    while len(images) % columns:
        images.append(np.zeros((H, W, 4), np.float32))
    rows = [np.concatenate(images[i:i + columns], axis=1) for i in range(0, len(images), columns)]
    full = np.concatenate(rows[::-1], axis=0)  # image rows are stored bottom up
    out = bpy.data.images.new("sheet", full.shape[1], full.shape[0], alpha=True)
    out.pixels.foreach_set(full.ravel())
    out.filepath_raw, out.file_format = str(target), "PNG"
    out.save()
    for path in paths:
        Path(path).unlink()


args = sys.argv[sys.argv.index("--") + 1:]
out = Path(args[0])
out.mkdir(parents=True, exist_ok=True)
apex_studio.register()
for spec in args[1:]:
    game, car = spec.split(":")
    bpy.ops.wm.read_homefile(use_empty=True, use_factory_startup=True)
    asset = ac.load(AC_CARS / car) if game == "AC" else fh.load(FH_MEDIA, car, max_texture=1024)
    col = builder.build(asset, bpy.context)
    rig, _ = rigging.build(col, bpy.context)
    render_util.studio(24)
    scene = bpy.context.scene
    scene.render.resolution_x, scene.render.resolution_y = W, H
    data = vscene.get_data(col)
    anchors, parts = data.get("anchors", {}), data.get("movables", {})
    head = Vector(anchors.get("head", (0.35, 0.2, 1.1)))
    side = 1 if head.x >= 0 else -1
    for name, place, power in (("in1", (side * 0.1, head.y, head.z - 0.02), 9),
                               ("in2", (head.x, head.y - 0.5, 0.65), 5)):
        light = bpy.data.lights.new(name, "POINT")
        light.energy, light.shadow_soft_size = power, 0.1
        obj = bpy.data.objects.new(name, light)
        obj.location = place
        scene.collection.objects.link(obj)

    shots = []

    def shot(location, target, lens, **values):
        for key, value in values.items():
            rig[key] = float(value)
        rig.update_tag()
        scene.frame_set(1)
        camera = render_util.camera(location, target, lens)
        camera.data.clip_start = 0.02
        path = out / f"_{car}_{len(shots)}.png"
        render_util.render(path)
        shots.append(path)
        for key in values:
            rig[key] = 1.0 if key == "gear" else 0.0

    if "shifter" in parts:
        knob = Vector(anchors.get("hand_knob", parts["shifter"]["pivot"]))
        eye = knob + Vector((side * 0.12, 0.28, 0.38))
        for gear in (1, 2, 5, -1):
            shot(eye, knob - Vector((0, 0, 0.05)), 38, gear=gear)
    pedal = anchors.get("foot_brake")
    if pedal:
        pedal = Vector(pedal)
        eye = pedal + Vector((side * 0.05, 0.19, 0.08))
        shot(eye, pedal, 26)
        shot(eye, pedal, 26, throttle=1, brake=1, clutch=1)
    outside = Vector((side * 3.4, -0.6, 1.35))
    waist = (0, 0, head.z - 0.25)
    outside.z = head.z + 0.25
    shot(outside, waist, 55)
    shot(outside, waist, 55, window_FL=1, window_RL=1, window_FR=1, window_RR=1)
    door = "open_door_L" if side > 0 else "open_door_R"
    window = "window_FL" if side > 0 else "window_FR"
    if door in rig:
        shot(Vector((side * 3.6, 1.8, 1.5)), (side * 0.9, -0.2, 0.8), 55, **{door: 1, window: 0.5})
    sheet(shots, 3, out / f"{car}.png")
    print("SHEET", car, len(shots))
