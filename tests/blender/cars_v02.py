"""Interior and audio on real installed cars; skips what is not installed.

Run: blender -b --factory-startup --python-exit-code 1 --python tests/blender/cars_v02.py -- OUT [ids...]
Reads game files only; writes a JSON report and short WAVs to OUT (never commit them).
"""
import json
import sys
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import bpy  # noqa: E402

import apex_studio  # noqa: E402
from apex_studio.animation import presets, sync  # noqa: E402
from apex_studio.core import scene as vscene  # noqa: E402
from apex_studio.importers import builder  # noqa: E402
from apex_studio.importers.assetto_corsa import importer as ac  # noqa: E402
from apex_studio.importers.forza_horizon_6 import importer as fh  # noqa: E402
from apex_studio.rigging import interior  # noqa: E402
from apex_studio.rigging import rig as rigging  # noqa: E402
from apex_studio.sound_lab import bake, render  # noqa: E402
from tests.bl_common import AC_CARS, FH_MEDIA  # noqa: E402

# nohesi_bmw_m3_g80 and bksy_nissan_skyline_r34_vspec were listed here: their geometry is scrambled
# (protected), the importer refuses them and real_assets.py checks that refusal.
CARS = [("AC", c) for c in ("ks_mazda_miata", "ks_toyota_ae86_drift", "bmw_m3_e30", "bmw_m3_gt2",
                            "ks_toyota_supra_mkiv", "ks_maserati_quattroporte")]
CARS += [("FH6", c) for c in ("MAZ_Miata_94", "FER_F40_87", "BMW_M3_21", "AUD_RS6Avant_21")]

args = sys.argv[sys.argv.index("--") + 1:]
out = Path(args[0])
out.mkdir(parents=True, exist_ok=True)
wanted = args[1:]
apex_studio.register()
report, failed = [], []
for game, car in CARS + [(("AC" if (AC_CARS / c).is_dir() else "FH6"), c) for c in wanted
                         if c not in [x[1] for x in CARS]]:
    if wanted and car not in wanted:
        continue
    exists = (AC_CARS / car).is_dir() if game == "AC" else (FH_MEDIA / "Cars" / f"{car}.zip").is_file()
    if not exists:
        report.append({"game": game, "car": car, "skipped": "not installed"})
        continue
    bpy.ops.wm.read_homefile(use_empty=True, use_factory_startup=True)
    scene = bpy.context.scene
    started = time.perf_counter()
    row = {"game": game, "car": car}
    try:
        asset = ac.load(AC_CARS / car) if game == "AC" else fh.load(FH_MEDIA, car, max_texture=256)
        col = builder.build(asset, bpy.context)
        rig, warnings = rigging.build(col, bpy.context)
        parts = interior.capabilities(col)
        presets.apply(bpy.context, col, "ACCEL", 1)
        shifts = sync.generate(bpy.context, col, 1, 96)
        wheel = vscene.get_data(col)["movables"].get("steering_wheel", {}).get("pivot", [0])
        bad = [d.data_path for d in rig.animation_data.drivers
               if not d.driver.is_valid or not d.driver.is_simple_expression]
        profile = bake.get_profile(col, str(AC_CARS))
        audio = bake.bake(bpy.context, [col], 1, 96, render.Settings(), out / car, stems=False,
                          ac_cars_dir=str(AC_CARS), name=car)
        row.update({
            "drive_side": "LHD" if wheel[0] > 0.05 else "RHD" if wheel[0] < -0.05 else "unknown/centre",
            "transmission": interior.gear_settings(col)["type"], "gears": interior.gear_settings(col)["gears"],
            "lever": "shifter" in parts, "pedals": sorted(k[6:] for k in parts if k.startswith("pedal")),
            "windows": sorted(k[-2:] for k in parts if k.startswith("window")),
            "handbrake": "handbrake" in parts, "popups": sorted(k for k in parts if k.startswith("popup")),
            "doors": sorted(k for k in vscene.get_data(col)["movables"] if k.startswith("door")),
            "shifts": shifts, "invalid_drivers": bad,
            "audio": profile.kind, "audio_source": audio["vehicles"][0].get("source", ""),
            "audio_detail": {k: v for k, v in audio["vehicles"][0].items()
                             if k not in ("vehicle", "profile", "perspective", "source")},
            "audio_check": {k: round(audio["analysis"][k], 3) for k in ("peak", "rms", "dc", "max_step",
                                                                        "centroid_hz")},
            "seconds": round(time.perf_counter() - started, 1), "rig_warnings": warnings,
        })
        if bad or audio["analysis"]["silent"] or audio["analysis"]["clipped_samples"]:
            failed.append(car)
    except Exception:
        row["error"] = traceback.format_exc()[-1500:]
        failed.append(car)
    report.append(row)
    print("CAR", json.dumps(row))
(out / "cars_v02.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
print(f"CARS: {len(report) - len(failed)}/{len(report)} ran cleanly; failed: {failed}")
sys.exit(1 if failed else 0)
