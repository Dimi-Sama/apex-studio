"""Run: blender -b --factory-startup --python-exit-code 1 --python tests/blender/integration.py
Uses only synthetic cars, so it needs no game files."""
import math
import subprocess
import sys
import tempfile
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import bpy  # noqa: E402
from mathutils import Vector  # noqa: E402

import apex_studio  # noqa: E402
from apex_studio.animation import drive, presets  # noqa: E402
from apex_studio.core import scene as vscene  # noqa: E402
from apex_studio.importers import builder  # noqa: E402
from apex_studio.importers.assetto_corsa import importer as ac  # noqa: E402
from apex_studio.rigging import rig as rigging  # noqa: E402
from apex_studio.style_lab import apply as style  # noqa: E402
from apex_studio.vfx import effects  # noqa: E402
from tests.unit import fixtures  # noqa: E402

TMP = Path(tempfile.mkdtemp(prefix="apex_it_"))
results = []


def check(name):
    def wrap(func):
        try:
            func()
            results.append((name, "PASS", ""))
        except Exception:
            results.append((name, "FAIL", traceback.format_exc()))
        return func

    return wrap


def close(a, b, tol=1e-4):
    assert abs(a - b) <= tol, f"{a} != {b}"


def frame(f):
    bpy.context.scene.frame_set(f)
    bpy.context.view_layer.update()


bpy.ops.wm.read_factory_settings(use_empty=True)
apex_studio.register()
scene = bpy.context.scene
scene.render.fps = 24
car_dir = fixtures.ac_car_folder(TMP)
cars = {}


@check("register / unregister / register")
def _():
    apex_studio.unregister()
    assert not hasattr(bpy.types.Scene, "apex")
    apex_studio.register()
    assert hasattr(bpy.types.Scene, "apex")


@check("import builds organised vehicle with materials")
def _():
    col = builder.build(ac.load(car_dir), bpy.context)
    cars["a"] = col
    names = {c.name.split(".")[0] for c in col.children_recursive}
    assert {"Geometry", "Body", "Wheels"} <= names, names
    assert len(vscene.objects(col)) == 5
    assert all("apx_spec" in o.active_material for o in vscene.objects(col))


@check("rig keeps rest pose and is idempotent")
def _():
    col = cars["a"]
    bpy.context.view_layer.update()
    before = {o.name: o.matrix_world.translation.copy() for o in vscene.objects(col)}
    rigging.build(col, bpy.context)
    rigging.build(col, bpy.context)
    bpy.context.view_layer.update()
    assert sum(o.type == "ARMATURE" for o in col.all_objects) == 1
    for o in vscene.objects(col):
        assert (o.matrix_world.translation - before[o.name]).length < 1e-5, o.name
    rig = vscene.rig_of(col)
    for f in rig.animation_data.drivers:
        assert f.driver.is_valid and f.driver.is_simple_expression, f.driver.expression


@check("wheels spin from distance, steering is Ackermann, suspension moves")
def _():
    col = cars["a"]
    rig = vscene.rig_of(col)
    r = rig["radius_FL"]
    rig["dist_FL"], rig["steering"] = r * math.pi, 1.0
    rig.update_tag()
    bpy.context.view_layer.update()
    bones = rig.pose.bones
    close(bones["MCH_Spin_FL"].rotation_euler.x, math.pi)
    left, right = bones["MCH_Steer_FL"].rotation_euler.z, bones["MCH_Steer_FR"].rotation_euler.z
    assert left > right > 0, (left, right)
    # both front wheel axes meet the rear axle line at the same point
    data = vscene.get_data(col)["rig"]
    close(1 / math.tan(right) - 1 / math.tan(left), data["track_front"] / data["wheelbase"], 1e-3)
    rig["dist_FL"], rig["steering"], rig["susp_FL"] = 0.0, 0.0, 0.05
    rig.update_tag()
    bpy.context.view_layer.update()
    close(bones["MCH_Steer_FL"].location.z, 0.05)
    rig["susp_FL"] = 0.0
    rig.update_tag()


@check("path driving: follows curve, scrubbing is exact in any order")
def _():
    col = cars["a"]
    rig = vscene.rig_of(col)
    path = drive.make_demo_path(bpy.context, col, "CORNER")
    drive.attach_path(bpy.context, col, path, 1, 49)
    drive.solve(bpy.context, col, 1, 49)

    def state():
        mv = rig.matrix_world @ rig.pose.bones["MCH_Drift"].matrix @ rig.data.bones["MCH_Drift"].matrix_local.inverted()
        return (mv @ Vector((0, 0, 0))).copy(), rig.pose.bones["MCH_Spin_RL"].rotation_euler.x

    forward = {}
    for f in range(1, 50):
        frame(f)
        forward[f] = state()
    for f in (37, 5, 49, 1, 20):
        frame(f)
        pos, spin = state()
        assert (pos - forward[f][0]).length < 1e-5 and abs(spin - forward[f][1]) < 1e-6, f
    assert (forward[49][0] - Vector((30, -30, 0))).length < 0.05, forward[49][0]
    assert forward[49][1] > forward[1][1] + 50  # ~54 m on a 0.31 m wheel


@check("solve keeps hand-made keys; clear removes only solved channels")
def _():
    col = cars["a"]
    rig = vscene.rig_of(col)
    drive.detach_path(col)
    rig["roll"] = 0.05
    rig.keyframe_insert('["roll"]', frame=3)
    drive.solve(bpy.context, col, 1, 20)
    drive.clear(col)
    from apex_studio.animation import keys

    paths = {c.data_path for _h, curves in keys.all_fcurves(rig.animation_data.action) for c in curves}
    assert '["roll"]' in paths and '["dist_FL"]' not in paths, paths


@check("bake reproduces the driven pose")
def _():
    col = cars["a"]
    presets.clear_animation(col)
    rig = vscene.rig_of(col)
    presets.apply(bpy.context, col, "DRIFT", 1)
    frame(60)
    before = [o.matrix_world.copy() for o in vscene.objects(col)]
    drive.bake(bpy.context, col, 1, 121)
    frame(1)
    frame(60)
    for a, o in zip(before, vscene.objects(col)):
        assert (a.translation - o.matrix_world.translation).length < 1e-3, o.name
    presets.clear_animation(col)
    rigging.build(col, bpy.context)


@check("style switching keeps originals and does not duplicate")
def _():
    col = cars["a"]
    originals = {o.name: o.active_material for o in vscene.objects(col)}
    for name in ("RETRO", "RETRO", "MANGA", "ANIME"):
        style.apply(bpy.context, col, name, "UNIVERSAL")
    variants = [m for m in bpy.data.materials if m.get("apx_original")]
    assert len(variants) == len(set(originals.values())), len(variants)
    assert all(o.active_material["apx_original"] == originals[o.name] for o in vscene.objects(col))
    assert max(sum(m.name.startswith("APX_Outline") for m in o.modifiers) for o in vscene.objects(col)) == 1
    assert scene.view_settings.view_transform == "Standard"
    style.apply(bpy.context, col, "REALISTIC")
    assert {o.name: o.active_material for o in vscene.objects(col)} == originals
    assert not any(o.modifiers for o in vscene.objects(col))
    assert scene.view_settings.view_transform != "Standard"


@check("effects are scrub-safe and do not accumulate")
def _():
    col = cars["a"]
    presets.apply(bpy.context, col, "BURNOUT", 1)
    first = effects.build_particles(bpy.context, col, 1, 121)
    effects.build_flames(bpy.context, col, 1, 121)
    count = len(col.all_objects)
    assert effects.build_particles(bpy.context, col, 1, 121) == first > 100
    effects.build_flames(bpy.context, col, 1, 121)
    assert len(col.all_objects) == count, (len(col.all_objects), count)
    assert effects.build_brake_heat(bpy.context, col, 1, 121) >= 0
    puff = next(o for o in col.all_objects if o.get("apx_vfx") == "particles")

    def verts(f):
        frame(f)
        dg = bpy.context.evaluated_depsgraph_get()
        geometry = puff.evaluated_get(dg).evaluated_geometry()
        mesh = geometry.mesh
        return len(mesh.vertices) if mesh else 0

    late = verts(60)
    assert verts(1) < late and verts(60) == late, (verts(1), late)
    effects.clear_all(col)
    assert not [o for o in col.all_objects if o.get("apx_vfx")]


@check("manual reassignment uses rest positions even when the car is posed")
def _():
    col = cars["a"]
    from apex_studio.rigging import manual

    centre = list(vscene.get_data(col)["wheels"]["FL"]["center"])
    rig = vscene.rig_of(col)
    rig["ride_height"], rig["steering"], rig["susp_FL"] = 0.2, 1.0, 0.1
    rig.update_tag()
    bpy.context.view_layer.update()
    manual.assign(col, vscene.objects(col, wheel="FL"), wheel="FL")
    after = vscene.get_data(col)["wheels"]["FL"]["center"]
    assert max(abs(a - b) for a, b in zip(centre, after)) < 1e-3, (centre, after)
    rig = vscene.rig_of(col)
    assert rig["steering"] == 1.0
    rig["ride_height"], rig["steering"], rig["susp_FL"] = 0.0, 0.0, 0.0


@check("two vehicles stay independent")
def _():
    a = cars["a"]
    b = builder.build(ac.load(car_dir, skin="blue"), bpy.context)
    cars["b"] = b
    rigging.build(b, bpy.context)
    assert a["apx_id"] != b["apx_id"]
    ra, rb = vscene.rig_of(a), vscene.rig_of(b)
    presets.clear_animation(a)
    presets.apply(bpy.context, b, "CRUISE", 1)
    frame(100)
    assert ra.pose.bones["CTRL_Master"].location.length < 1e-6
    assert rb.pose.bones["CTRL_Master"].location.length > 5
    a.apex.paint_color = (0, 1, 0)
    b.apex.paint_color = (0, 0, 1)
    style.apply(bpy.context, a, "RETRO")
    assert not any(o.active_material.get("apx_original") for o in vscene.objects(b))
    style.apply(bpy.context, a, "REALISTIC")


@check("duplicated vehicle is independent")
def _():
    col = cars["a"]
    from apex_studio.core import duplicate

    presets.clear_animation(col)
    presets.apply(bpy.context, col, "CRUISE", 1)
    twin = duplicate.duplicate(bpy.context, col)
    assert twin["apx_id"] != col["apx_id"]
    ra, rb = vscene.rig_of(col), vscene.rig_of(twin)
    assert ra != rb and rb.animation_data.action != ra.animation_data.action
    frame(100)
    assert abs(ra.pose.bones["CTRL_Master"].location.y - rb.pose.bones["CTRL_Master"].location.y) < 1e-5
    assert abs(rb.matrix_world.translation.x - ra.matrix_world.translation.x - 2.5) < 1e-5
    mats = lambda c: {o.active_material for o in vscene.objects(c)}
    assert not mats(col) & mats(twin)
    assert len(vscene.objects(twin)) == len(vscene.objects(col))
    presets.clear_animation(twin)
    frame(100)
    assert ra.pose.bones["CTRL_Master"].location.length > 5 > rb.pose.bones["CTRL_Master"].location.length


@check("headlight beams follow the light channel")
def _():
    col = cars["a"]
    assert effects.build_headlights(bpy.context, col) == 2
    assert effects.build_headlights(bpy.context, col) == 2
    beams = [o for o in col.all_objects if o.get("apx_vfx") == "headlight"]
    assert len(beams) == 2
    rig = vscene.rig_of(col)
    presets.clear_animation(col)
    rig["lights_head"] = 1.0
    rig.update_tag()
    frame(2)
    assert all(o.data.energy > 50 for o in beams)
    forward = -(beams[0].matrix_world.to_3x3() @ Vector((0, 0, 1)))
    assert forward.y < -0.95, forward
    effects.clear_all(col)


@check("undo restores the previous state")
def _():
    col = cars["a"]
    vid = col["apx_id"]
    bpy.context.view_layer.objects.active = vscene.rig_of(col)
    scene.apex.active_vehicle = vid
    bpy.ops.ed.undo_push(message="before")
    assert bpy.ops.apex.unrig() == {"FINISHED"}
    bpy.ops.ed.undo_push(message="unrig")
    bpy.ops.ed.undo()
    col = vscene.collection_of(vid, bpy.context.scene)
    assert col is not None and vscene.rig_of(col) is not None
    cars["a"] = col


@check("saved file works without the add-on")
def _():
    col = cars["a"]
    presets.clear_animation(col)
    presets.apply(bpy.context, col, "CRUISE", 1)
    effects.build_flames(bpy.context, col, 1, 145)
    style.apply(bpy.context, col, "ANIME")
    frame(100)
    rig = vscene.rig_of(col)
    expected = rig.pose.bones["MCH_Spin_RL"].rotation_euler.x
    assert expected > 10
    blend = TMP / "scene.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(blend))
    script = TMP / "reopen.py"
    script.write_text(f"""
import bpy, sys
bpy.context.scene.frame_set(100)
rig = bpy.data.objects[{rig.name!r}]
value = rig.pose.bones["MCH_Spin_RL"].rotation_euler.x
assert abs(value - {expected!r}) < 1e-5, value
assert not hasattr(bpy.types.Scene, "apex")
print("REOPEN_OK")
""")
    out = subprocess.run([bpy.app.binary_path, "-b", "--factory-startup", "--disable-autoexec", str(blend),
                          "--python-exit-code", "1", "--python", str(script)], capture_output=True, text=True)
    assert "REOPEN_OK" in out.stdout, out.stdout[-2000:] + out.stderr[-2000:]


apex_studio.unregister()
for name, status, detail in results:
    print(f"{status}  {name}")
    if detail:
        print(detail)
failed = sum(status == "FAIL" for _n, status, _d in results)
print(f"INTEGRATION: {len(results) - failed}/{len(results)} passed")
sys.exit(1 if failed else 0)
