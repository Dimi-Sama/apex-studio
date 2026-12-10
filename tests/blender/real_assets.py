"""Real installed cars (skipped when a game is absent). Writes timings as JSON.

blender -b --factory-startup --python-exit-code 1 --python tests/blender/real_assets.py -- [out.json]
"""
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import bpy  # noqa: E402

import apex_studio  # noqa: E402
from apex_studio.animation import presets  # noqa: E402
from apex_studio.core import scene as vscene  # noqa: E402
from apex_studio.core import steam  # noqa: E402
from apex_studio.importers import builder  # noqa: E402
from apex_studio.importers.assetto_corsa import importer as ac  # noqa: E402
from apex_studio.importers.forza_horizon_6 import importer as fh  # noqa: E402
from apex_studio.rigging import rig as rigging  # noqa: E402
from apex_studio.style_lab import apply as style  # noqa: E402
from apex_studio.vfx import effects  # noqa: E402

CARS = {
    "AC": ["ks_mazda_miata", "bmw_m3_e30", "ks_toyota_ae86_drift", "bksy_nissan_skyline_r34_vspec",
           "bmw_m2_g87_mlz", "bmw_m3_gt2"],
    "FH6": ["MAZ_Miata_94", "ACU_Integra_23", "TOY_34_SupraMkIV_95", "BMW_E46M3_05", "FER_F40_87",
            "JEE_Wrangler_12", "LAM_Countach_88"],
}
# mods with scrambled geometry: the right result is a refusal
PROTECTED = {"bksy_nissan_skyline_r34_vspec", "bmw_m2_g87_mlz"}
report, failures = [], []


def timed(row, key, func):
    start = time.perf_counter()
    value = func()
    row[key] = round(time.perf_counter() - start, 3)
    return value


apex_studio.register()
for game, cars in CARS.items():
    status = steam.detect(game, ["/mnt/games-ssd/SteamLibrary"])
    if not status.cars_dir:
        print(f"SKIP {game}: {status.state}")
        continue
    for car in cars:
        bpy.ops.wm.read_homefile(use_empty=True, use_factory_startup=True)
        scene = bpy.context.scene
        row = {"game": game, "car": car}
        try:
            root = Path(status.cars_dir)
            asset = timed(row, "parse_s", lambda: ac.load(root / car) if game == "AC" else fh.load(root.parent, car))
            col = timed(row, "build_s", lambda: builder.build(asset, bpy.context))
            row["meshes"] = len(asset.meshes)
            row["triangles"] = int(sum(len(m.triangles) for m in asset.meshes))
            row["textures"] = len(asset.textures)
            row["missing"] = len(asset.diagnostics.missing)
            row["warnings"] = len(asset.diagnostics.warnings)
            row["unloaded_images"] = sum(1 for i in bpy.data.images if i.source == "FILE" and i.size[0] == 0)
            row["validate"] = asset.validate()
            errors, _warnings = rigging.check(col)
            row["rig_errors"] = errors
            rig, _ = timed(row, "rig_s", lambda: rigging.build(col, bpy.context))
            row["wheels"] = {k: [w["radius"].__round__(3), w["width"].__round__(3), w["confidence"]]
                             for k, w in vscene.get_data(col)["wheels"].items()}
            row["movables"] = sorted(vscene.get_data(col)["movables"])
            end = timed(row, "preset_s", lambda: presets.apply(bpy.context, col, "DRIFT", 1))
            row["particles"] = timed(row, "particles_s", lambda: effects.build_particles(bpy.context, col, 1, end))
            timed(row, "flames_s", lambda: effects.build_flames(bpy.context, col, 1, end))
            timed(row, "style_s", lambda: style.apply(bpy.context, col, "RETRO"))
            start = time.perf_counter()
            for f in range(1, 41):
                scene.frame_set(f)
            row["scrub_fps_headless"] = round(40 / (time.perf_counter() - start), 1)
            timed(row, "restore_s", lambda: style.apply(bpy.context, col, "REALISTIC"))
            if row["validate"] or errors or row["unloaded_images"] > 1:
                failures.append(car)
            if car in PROTECTED:
                failures.append(f"{car} (should have been refused)")
        except Exception as exc:
            row["error"] = f"{type(exc).__name__}: {exc}"
            if car not in PROTECTED or "scrambled" not in row["error"]:
                failures.append(car)
        report.append(row)
        print("CAR " + json.dumps(row))

out = sys.argv[sys.argv.index("--") + 1] if "--" in sys.argv else ""
if out:
    Path(out).write_text(json.dumps(report, indent=1))
print(f"REAL: {len(report) - len(failures)}/{len(report)} as expected "
      f"({len(PROTECTED)} protected mods refused); problems: {failures}")
sys.exit(1 if failures else 0)
