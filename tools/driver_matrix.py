"""Contact numbers and seated stills for every character x car pair given.

    blender -b --factory-startup --disable-autoexec --python tools/driver_matrix.py -- \
        OUT CHARACTER_DIR TEXTURE_ROOT NAME:CAR [NAME:CAR ...]

CAR is an Assetto Corsa folder name, or fh6:NAME. Results contain game and
character assets: keep them to yourself.
"""
import json
import sys
from pathlib import Path

import bpy

ARGS = sys.argv[sys.argv.index("--") + 1:]
PAIRS = ARGS[3:]
sys.argv = sys.argv[:sys.argv.index("--") + 4]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import driver_demo as demo  # noqa: E402
from apex_studio.animation import keys, sync  # noqa: E402
from apex_studio.core import scene as vscene  # noqa: E402
from apex_studio.core import steam  # noqa: E402
from apex_studio.driver_studio import animate, binding, diagnostics  # noqa: E402
from apex_studio.importers import builder  # noqa: E402
from apex_studio.importers.forza_horizon_6 import importer as fh6  # noqa: E402
from apex_studio.rigging import interior  # noqa: E402
from apex_studio.rigging import rig as rigging  # noqa: E402

END = demo.END = 144
FH_MEDIA = Path(steam.detect("FH6").cars_dir or ".").parent
rows = []


def scene_for(car):
    if not car.startswith("fh6:"):
        return demo.new_scene(car)
    bpy.ops.wm.read_homefile(use_empty=True, use_factory_startup=True)
    scene = bpy.context.scene
    scene.render.fps = 24
    col = builder.build(fh6.load(FH_MEDIA, car[4:]), bpy.context)
    rigging.build(col, bpy.context)
    demo.render_util.studio(12)
    return scene, col, vscene.rig_of(col)


for pair in PAIRS:
    name, car = pair.split(":", 1)
    row = {"character": name, "car": car}
    try:
        scene, col, rig = scene_for(car)
        frames = list(range(1, END + 1))
        steer = [0 if f < 20 else min(1.0, (f - 20) / 30) if f < 70 else max(-1.0, 1.0 - (f - 70) / 20)
                 if f < 120 else min(0.0, -1.0 + (f - 120) / 20) for f in frames]
        keys.write(rig, keys.channel_path("steering"), frames, steer)
        keys.write(rig, keys.channel_path("gear"), [1, 30, 128], [1, 2, 1], interpolation="CONSTANT")
        keys.write(rig, keys.channel_path("throttle"), frames, [0.5] * END)
        sync.generate(bpy.context, col, 1, END, "SPORT")
        arm = demo.person(name)
        root = binding.assign(bpy.context, col, arm, "DRIVER")
        row["counts"] = animate.generate(bpy.context, root, 1, END)
        found = diagnostics.contacts(bpy.context, root, 1, END)
        row["contact_cm"] = {k: v["max_cm"] for k, v in found.items()}
        row["hand_step_cm"] = max(found[k]["max_step_cm"] for k in ("hand_L", "hand_R"))
        info = binding.info(root)
        row.update(gearbox=interior.gear_settings(col)["type"], rhd=info["shift_hand"] == "L",
                   unreachable=info["report"]["unreachable"], lean_deg=info["report"]["lean_deg"],
                   grip_used=info["report"].get("grip_angle_used"), seat_shift=info["report"]["seat_shift"],
                   leg_reach=info["report"]["leg_reach"],
                   virtual_pedals=info["virtual_pedals"], controls=info["controls"])
        for obj in vscene.objects(col):
            obj.hide_render = obj.hide_render or obj.get("apx_role") in {"door", "glass", "window"}
        stem = f"{name}_{car.replace(':', '_')}"
        for view, position, target, lens in (("side", (0.75, -0.25, 0.4), (0.0, -0.3, 0.2), 30),
                                             ("front", (-0.12, -1.0, 0.62), (0.0, -0.1, 0.3), 32)):
            for obj in vscene.objects(col):
                if obj.get("apx_role") == "body":
                    obj.hide_render = True
            scene.camera = demo.camera(col, rig, "DRIVER", position, target, lens)
            demo.render_view(scene, demo.OUT / f"{stem}_{view}.png", video=False, frame=1)
    except Exception as exc:  # report and go on with the other pairs
        row["error"] = f"{type(exc).__name__}: {exc}"
    rows.append(row)
    print("MATRIX", json.dumps(row), flush=True)
(demo.OUT / "matrix.json").write_text(json.dumps(rows, indent=1))
