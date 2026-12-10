"""Upgrade a scene really saved by v0.1.0.

Run: blender -b --factory-startup --python-exit-code 1 --python tests/blender/migration.py -- OLD.blend
OLD.blend is made with the v0.1.0 sources (never committed: it contains game assets).
"""
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import bpy  # noqa: E402
import numpy as np  # noqa: E402

import apex_studio  # noqa: E402
from apex_studio.animation import keys  # noqa: E402
from apex_studio.core import scene as vscene  # noqa: E402
from apex_studio.core import upgrade  # noqa: E402

old = sys.argv[sys.argv.index("--") + 1]
apex_studio.register()
bpy.ops.wm.open_mainfile(filepath=old, load_ui=False)
scene = bpy.context.scene
FRAMES = (1, 37, 60, 99)


def vehicles():
    return [c for c in bpy.data.collections if "apx_id" in c and "apx_vehicle" in c]


def snapshot(col, names=None):
    """Body mesh positions, animation curves and materials."""
    rig = vscene.rig_of(col)
    poses = {}
    for f in FRAMES:
        scene.frame_set(f)
        depsgraph = bpy.context.evaluated_depsgraph_get()
        for obj in vscene.objects(col):
            wanted = obj.name in names if names else obj.get("apx_role") in ("body", "tyre", "rim", "door")
            if wanted:
                m = obj.evaluated_get(depsgraph).matrix_world
                poses[f, obj.name] = np.array(m @ obj.data.vertices[0].co)
    curves = {c.data_path: len(c.keyframe_points) for _h, cs in keys.all_fcurves(rig.animation_data.action)
              for c in cs}
    materials = {o.name: [s.material.name for s in o.material_slots if s.material] for o in vscene.objects(col)}
    modifiers = {o.name: [m.name for m in o.modifiers] for o in vscene.objects(col)}
    particles = sorted(o.name for o in col.all_objects if o.particle_systems)
    return poses, curves, materials, modifiers, particles


failed = []
assert vehicles(), "no vehicle in the file"
for col in vehicles():
    print("==", col.name, "needs upgrade:", upgrade.needs_upgrade(col))
    assert upgrade.needs_upgrade(col)
    poses, curves, materials, modifiers, particles = snapshot(col)
    for line in upgrade.upgrade(bpy.context, col):
        print("  ", line)
    after = snapshot(col, {name for _f, name in poses})
    drift = max(float(np.linalg.norm(after[0][k] - v)) for k, v in poses.items())
    lost = {k: n for k, n in curves.items() if after[1].get(k) != n}
    changed = [k for k, v in materials.items() if after[2].get(k) != v]
    dropped = [k for k, v in modifiers.items() if not set(v) <= set(after[3].get(k, []))]
    rig = vscene.rig_of(col)
    bad = [d.data_path for d in rig.animation_data.drivers
           if not d.driver.is_valid or not d.driver.is_simple_expression]
    print(f"   body drift {drift:.5f} m, curves lost {lost}, materials changed {len(changed)}, "
          f"modifiers lost {len(dropped)}, invalid drivers {bad}")
    print("   movables:", sorted(vscene.get_data(col)["movables"]))
    ok = drift < 2e-3 and not lost and not changed and not dropped and not bad and after[4] == particles
    ok = ok and not upgrade.needs_upgrade(col) and "gear_res" in rig
    if not ok:
        failed.append(col.name)

out = Path(tempfile.mkdtemp(prefix="apex_mig_")) / "upgraded.blend"
bpy.ops.wm.save_as_mainfile(filepath=str(out))
bpy.ops.wm.open_mainfile(filepath=str(out))
print(f"MIGRATION: {'FAILED ' + str(failed) if failed else 'OK'}")
sys.exit(1 if failed else 0)
