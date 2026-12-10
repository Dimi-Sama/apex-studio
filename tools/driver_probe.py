"""Steering and shifting probe: contact numbers and a hand close-up clip.

    blender -b --factory-startup --disable-autoexec --python tools/driver_probe.py -- \
        OUT CHARACTER_DIR TEXTURE_ROOT NAME [CAR] [video|sheet]

Results contain game and character assets: keep them to yourself.
"""
import json
import sys
from pathlib import Path

import bpy

ARGS = sys.argv[sys.argv.index("--") + 1:]
NAME, CAR, MODE = ARGS[3], (ARGS[4:5] or ["bmw_m3_e30"])[0], (ARGS[5:6] or ["video"])[0]
sys.argv = sys.argv[:sys.argv.index("--") + 4]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import driver_demo as demo  # noqa: E402
from apex_studio.animation import keys, sync  # noqa: E402
from apex_studio.core import scene as vscene  # noqa: E402
from apex_studio.driver_studio import animate, binding, diagnostics  # noqa: E402

END = demo.END = 144
scene, col, rig = demo.new_scene(CAR)
frames = list(range(1, END + 1))


def wheel(f):  # road steer: gentle, full lock left, full lock right, centre
    knots = ((1, 0), (16, 0), (30, 0.12), (40, 0), (64, 1.0), (76, 1.0), (104, -1.0), (112, -1.0), (128, 0), (144, 0))
    for (a, u), (b, v) in zip(knots, knots[1:]):
        if a <= f <= b:
            t = (f - a) / (b - a)
            return u + (v - u) * t * t * (3 - 2 * t)
    return 0.0


keys.write(rig, keys.channel_path("steering"), frames, [wheel(f) for f in frames])
keys.write(rig, keys.channel_path("gear"), [1, 20, 128], [1, 2, 3], interpolation="CONSTANT")
keys.write(rig, keys.channel_path("throttle"), frames, [0.5] * END)
sync.generate(bpy.context, col, 1, END, "SPORT")
arm = demo.person(NAME)
root = binding.assign(bpy.context, col, arm, "DRIVER")
counts = animate.generate(bpy.context, root, 1, END)
report = {"counts": counts, "contacts": diagnostics.contacts(bpy.context, root, 1, END),
          "seat": binding.info(root)["report"]}
print("PROBE", json.dumps(report), flush=True)
for obj in vscene.objects(col):
    obj.hide_render = obj.hide_render or obj.get("apx_role") in {"door", "glass", "body", "window", "light", "hood"}
scene.camera = demo.camera(col, rig, "DRIVER", (-0.62, -0.28, 0.55), (0.02, -0.36, 0.14), 30)
out = demo.OUT / f"probe_{NAME}_{CAR}"
if MODE == "video":
    demo.render_view(scene, out.with_suffix(".mp4"))
