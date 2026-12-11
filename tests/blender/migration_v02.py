"""A scene made by Apex Studio 0.2 must open unchanged and accept a driver.

    git worktree add /tmp/apx02 f00886c      # the 0.2.0 sources
    blender -b --factory-startup --python-exit-code 1 \\
        --python tests/blender/migration_v02.py -- make /tmp/apx02 OUT.blend
    blender -b --factory-startup --python-exit-code 1 --python tests/blender/migration_v02.py -- check OUT.blend

Needs Assetto Corsa. OUT.blend holds game assets: never commit or share it.
"""
import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
args = sys.argv[sys.argv.index("--") + 1:]
mode = args[0]
sys.path.insert(0, args[1] if mode == "make" else str(ROOT))

import bpy  # noqa: E402

import apex_studio  # noqa: E402
from apex_studio.animation import keys, presets  # noqa: E402
from apex_studio.core import scene as vscene  # noqa: E402
from apex_studio.core import steam  # noqa: E402

apex_studio.register()
AC = Path(steam.detect("AC").cars_dir or ".")


def state():
    """Everything an update must not change."""
    scene = bpy.context.scene
    def full(path):
        return os.path.normpath(bpy.path.abspath(path))

    out = {"curves": {}, "objects": {}, "materials": sorted(m.name for m in bpy.data.materials),
           "strips": sorted((s.name, s.frame_start, full(s.sound.filepath))
                            for s in (scene.sequence_editor.strips_all if scene.sequence_editor else [])
                            if s.type == "SOUND")}
    cars = vscene.vehicle_collections(scene)
    for col in cars:
        for obj in col.all_objects:
            data = obj.animation_data
            if data and data.action:
                digest = hashlib.sha1()
                for _h, curves in keys.all_fcurves(data.action):
                    for c in sorted(curves, key=lambda c: (c.data_path, c.array_index)):
                        digest.update(f"{c.data_path}{c.array_index}".encode())
                        digest.update(",".join(f"{p.co.x:.3f}:{p.co.y:.4f}" for p in c.keyframe_points).encode())
                out["curves"][obj.name] = digest.hexdigest()
    for frame in (1, 40, 90):
        scene.frame_set(frame)
        for col in cars:
            for obj in col.all_objects:
                if obj.type == "MESH" and not obj.get("apx_vfx"):
                    out["objects"][f"{frame}:{obj.name}"] = [round(v, 3) for row in obj.matrix_world for v in row]
    out["version"] = apex_studio.__version__
    return json.loads(json.dumps(out))


if mode == "make":
    from apex_studio.importers import builder
    from apex_studio.importers.assetto_corsa import importer as ac
    from apex_studio.rigging import rig as rigging
    from apex_studio.sound_lab import bake, render
    from apex_studio.style_lab import apply as style
    from apex_studio.vfx import effects

    assert apex_studio.__version__ == "0.2.0", apex_studio.__version__
    bpy.ops.wm.read_homefile(use_empty=True, use_factory_startup=True)
    scene = bpy.context.scene
    scene.render.fps = 24
    col = builder.build(ac.load(AC / "bmw_m3_e30"), bpy.context)
    rig, _ = rigging.build(col, bpy.context)
    end = presets.apply(bpy.context, col, "DRIFT", 1)
    keys.write(rig, keys.channel_path("window_FL"), [1, 40, 80], [0, 1, 0])
    effects.build_flames(bpy.context, col, 1, end)
    style.apply(bpy.context, col, "RETRO")
    folder = Path(tempfile.mkdtemp())
    manifest = bake.bake(bpy.context, [col], 1, end, render.Settings(), folder, ac_cars_dir=str(AC), name="old")
    bake.add_strips(bpy.context, folder, manifest)
    scene.frame_start, scene.frame_end = 1, end
    old = state()
    bpy.ops.wm.save_as_mainfile(filepath=args[2])
    Path(args[2] + ".json").write_text(json.dumps(old))
    print(f"MIGRATION 0.2: made with {old['version']}, {len(old['curves'])} animated, {len(old['strips'])} strips")
else:
    from apex_studio.driver_studio import animate, binding
    from tests import driver_fixtures as fixtures

    old = json.loads(Path(args[1] + ".json").read_text())
    bpy.ops.wm.open_mainfile(filepath=args[1], use_scripts=False)
    now = state()
    problems = [k for k in ("curves", "objects", "materials", "strips") if now[k] != old[k]]
    col = vscene.vehicle_collections(bpy.context.scene)[0]
    arm = fixtures.rigify()
    root = binding.assign(bpy.context, col, arm)
    counts = animate.generate(bpy.context, root, 1, bpy.context.scene.frame_end)
    after = state()
    after["materials"] = [m for m in after["materials"] if m in old["materials"]]
    problems += [f"{k} changed by seating" for k in ("curves", "objects", "materials", "strips") if after[k] != old[k]]
    print("MIGRATION 0.2:", "OK" if not problems else f"FAILED {problems}", counts,
          binding.info(root)["report"]["unreachable"])
    sys.exit(1 if problems else 0)
