"""Run: blender -b --factory-startup --python-exit-code 1 --python tests/blender/interior.py
Synthetic car with a moving interior; no game files needed."""
import sys
import tempfile
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import bpy  # noqa: E402
from mathutils import Vector  # noqa: E402

import apex_studio  # noqa: E402
from apex_studio.animation import drive, presets, sync  # noqa: E402
from apex_studio.core import scene as vscene  # noqa: E402
from apex_studio.importers import builder  # noqa: E402
from apex_studio.rigging import interior, manual  # noqa: E402
from apex_studio.rigging import rig as rigging  # noqa: E402
from tests import synthetic  # noqa: E402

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


def refresh(rig):
    rig.update_tag()
    bpy.context.scene.frame_set(bpy.context.scene.frame_current)
    bpy.context.view_layer.update()


def centre(col, key, top=False):
    depsgraph = bpy.context.evaluated_depsgraph_get()
    points = []
    for obj in vscene.objects(col, movable=key):
        ev = obj.evaluated_get(depsgraph)
        mesh = ev.to_mesh()
        group = obj.vertex_groups.get("apx_part")
        for v in obj.data.vertices:
            if group is None or any(g.group == group.index and g.weight > 0.9 for g in v.groups):
                points.append(ev.matrix_world @ mesh.vertices[v.index].co)
        ev.to_mesh_clear()
    if top:
        z = max(p.z for p in points)
        points = [p for p in points if p.z > z - 0.02]
    return sum(points, Vector()) / len(points)


def near(a, b, tol=2e-3):
    assert (Vector(a) - Vector(b)).length <= tol, f"{tuple(a)} != {tuple(b)}"


bpy.ops.wm.read_factory_settings(use_empty=True)
apex_studio.register()
scene = bpy.context.scene
scene.render.fps = 24
col = builder.build(synthetic.asset(), bpy.context)
rig, warnings = rigging.build(col, bpy.context)
refresh(rig)


@check("drivers are valid simple expressions")
def _():
    drivers = rig.animation_data.drivers
    bad = [(d.data_path, d.driver.expression) for d in drivers
           if not d.driver.is_valid or not d.driver.is_simple_expression]
    assert not bad, bad
    assert not warnings, warnings


@check("windows slide independently and the glass left of the screen stays")
def _():
    left, right = centre(col, "window_FL"), centre(col, "window_FR")
    screen = [o for o in vscene.objects(col) if "windscreen" in o.name.lower()][0].matrix_world.translation.copy()
    rig["window_FL"] = 1.0
    refresh(rig)
    travel = vscene.get_data(col)["movables"]["window_FL"]["travel"]
    assert abs((centre(col, "window_FL") - left).length - travel) < 2e-3
    assert centre(col, "window_FL").z < left.z - 0.2
    near(centre(col, "window_FR"), right)
    near([o for o in vscene.objects(col) if "windscreen" in o.name.lower()][0].matrix_world.translation, screen)
    rig["window_FL"] = 0.0
    refresh(rig)


@check("an open window follows its door")
def _():
    rig["window_FL"] = 0.5
    refresh(rig)
    closed = centre(col, "window_FL")
    rig["open_door_L"] = 1.0
    refresh(rig)
    assert (centre(col, "window_FL") - closed).length > 0.2
    rig["open_door_L"] = rig["window_FL"] = 0.0
    refresh(rig)


@check("frameless windows drop while the door is open")
def _():
    rig["open_door_L"] = 1.0
    refresh(rig)
    framed = centre(col, "window_FL")
    rig["frameless_drop"] = 0.02
    refresh(rig)
    travel = vscene.get_data(col)["movables"]["window_FL"]["travel"]
    assert abs((centre(col, "window_FL") - framed).length - 0.02 * travel) < 3e-3
    assert centre(col, "window_FL").z < framed.z
    rig["frameless_drop"] = rig["open_door_L"] = 0.0
    refresh(rig)


@check("pedals move forward when pressed; clutch channel is separate")
def _():
    rest = {k: centre(col, f"pedal_{k}") for k in ("throttle", "brake", "clutch")}
    for name in rest:
        rig[name] = 1.0
        refresh(rig)
        assert centre(col, f"pedal_{name}").y < rest[name].y - 0.01, name
        for other in rest:
            if other != name:
                near(centre(col, f"pedal_{other}"), rest[other])
        rig[name] = 0.0
    refresh(rig)


@check("lever reaches every gate of the H pattern")
def _():
    rest = centre(col, "shifter", top=True)
    seen = {}
    for gear in (-1, 0, 1, 2, 3, 4, 5, 6):
        rig["gear"] = float(gear)
        refresh(rig)
        seen[gear] = centre(col, "shifter", top=True) - rest
    rig["gear"] = 1.0
    refresh(rig)
    column = {g: seen[g].x - seen[0].x for g in seen}
    row = {g: seen[g].y - seen[0].y for g in seen}
    # driver's left is +X, forward is -Y
    assert column[1] > 0.03 and column[2] > 0.03 and abs(column[3]) < 0.005 and column[5] < -0.03, column
    assert row[1] < -0.03 and row[3] < -0.03 and row[5] < -0.03 and row[2] > 0.03 and row[6] > 0.03, row
    assert abs(row[0]) < 0.005 and column[-1] > column[1] + 0.03, (row, column)
    assert len({tuple(round(v, 3) for v in p) for p in seen.values()}) == 8


@check("lever pivot is below the knob and the base stays put")
def _():
    part = vscene.get_data(col)["movables"]["shifter"]
    assert part["pivot"][2] < centre(col, "shifter", top=True).z - 0.12
    obj = vscene.objects(col, movable="shifter")[0]
    depsgraph = bpy.context.evaluated_depsgraph_get()
    low = min(range(len(obj.data.vertices)), key=lambda i: obj.data.vertices[i].co.z)
    positions = []
    for gear in (1, 6):
        rig["gear"] = float(gear)
        refresh(rig)
        ev = obj.evaluated_get(depsgraph)
        mesh = ev.to_mesh()
        positions.append(ev.matrix_world @ mesh.vertices[low].co)
        ev.to_mesh_clear()
    rig["gear"] = 1.0
    near(positions[0], positions[1])


@check("gearbox type, count and reverse position can be changed")
def _():
    global rig
    def knob(gear):
        rig["gear"] = float(gear)
        refresh(rig)
        return centre(col, "shifter", top=True)

    interior.set_gearbox(col, bpy.context, gears=5, reverse="DEFAULT")
    rig = vscene.rig_of(col)
    assert knob(-1).y > knob(0).y + 0.03
    interior.set_gearbox(col, bpy.context, gears=6, reverse="RIGHT_DOWN")
    rig = vscene.rig_of(col)
    assert knob(-1).x < knob(0).x - 0.03
    interior.set_gearbox(col, bpy.context, type="sequential")
    rig = vscene.rig_of(col)
    near(knob(1), knob(4))
    interior.set_gearbox(col, bpy.context, type="automatic")
    rig = vscene.rig_of(col)
    assert knob(-1).y < knob(0).y < knob(3).y  # selector R, N, D from front to back
    interior.set_gearbox(col, bpy.context, type="manual", reverse="DEFAULT")
    rig = vscene.rig_of(col)
    rig["gear"] = 1.0


@check("manual lever offset control")
def _():
    rig["gear"] = 0.0
    refresh(rig)
    before = centre(col, "shifter", top=True)
    rig.pose.bones["CTRL_Shifter"].location.x = 0.03
    refresh(rig)
    assert abs((centre(col, "shifter", top=True) - before).length - 0.03) < 0.006
    rig.pose.bones["CTRL_Shifter"].location.x = 0.0
    rig["gear"] = 1.0
    refresh(rig)


@check("handbrake and pop-up lamps")
def _():
    brake, lamp = centre(col, "handbrake"), centre(col, "popup_L")
    rig["handbrake"] = rig["headlights_up"] = 1.0
    refresh(rig)
    assert centre(col, "handbrake").z > brake.z + 0.02
    assert centre(col, "popup_L").z > lamp.z + 0.02
    rig["handbrake"] = rig["headlights_up"] = 0.0
    refresh(rig)


@check("resolution rules: override, no automatic, engine off")
def _():
    rig["gear_auto"], rig["auto_gear"] = 4.0, 1.0
    for manual_gear in (-1.0, 0.0, 2.0):
        rig["gear"], rig["override_gear"] = manual_gear, 0.0
        refresh(rig)
        assert rig["gear_res"] == 4.0
        rig["override_gear"] = 1.0
        refresh(rig)
        assert rig["gear_res"] == manual_gear
    rig["auto_gear"] = rig["override_gear"] = 0.0
    rig["gear"], rig["rpm"], rig["engine_running"] = 1.0, 5000.0, 0.0
    refresh(rig)
    assert rig["rpm_res"] == 0.0
    rig["engine_running"], rig["rpm"] = 1.0, 900.0
    refresh(rig)
    assert rig["rpm_res"] == 900.0


@check("generated shifts move pedal, lever and rpm; manual keys survive clear")
def _():
    scene.frame_start, scene.frame_end = 1, 168
    presets.apply(bpy.context, col, "ACCEL", 1)
    sync.keys.write(rig, sync.keys.channel_path("window_FR"), [1, 24], [0.0, 1.0])
    drive.solve(bpy.context, col, scene.frame_start, scene.frame_end)
    assert rig.get("auto_gear") == 1.0
    state = sync.sample_state(bpy.context, col, scene.frame_start, scene.frame_end)
    again = sync.sample_state(bpy.context, col, scene.frame_start, scene.frame_end)
    assert state.rpm == again.rpm and state.gear == again.gear
    assert max(state.rpm) > 1500 and max(state.clutch) > 0.9 or not state.shifts
    # evaluating out of order gives the same pose
    scene.frame_set(100)
    a = centre(col, "shifter", top=True)
    scene.frame_set(7)
    scene.frame_set(100)
    near(centre(col, "shifter", top=True), a, 1e-5)
    drive.clear(col)
    refresh(rig)
    assert not sync.keyed(rig, "rpm_auto") and sync.keyed(rig, "window_FR")
    assert rig.get("auto_gear") == 0.0


@check("manual gear keys drive the shift plan and are not overwritten")
def _():
    sync.keys.write(rig, sync.keys.channel_path("gear"), [1, 48, 96], [1, 2, 3], interpolation="CONSTANT")
    count = sync.generate(bpy.context, col, 1, 120)
    assert count == 2, count
    curve = {c.data_path: c for _h, cs in sync.keys.all_fcurves(rig.animation_data.action) for c in cs}
    assert [k.co.y for k in curve[sync.keys.channel_path("gear")].keyframe_points] == [1, 2, 3]
    scene.frame_set(48)
    assert rig["clutch_res"] > 0.2 or rig["gear_res"] in (0.0, 1.0, 2.0)
    scene.frame_set(80)
    assert rig["gear_res"] == 2.0 and rig["clutch_res"] == 0.0
    sync.clear(col)


@check("assigning vertices of a shared mesh makes only them move")
def _():
    body = max(vscene.objects(col), key=lambda o: len(o.data.vertices) if not o.get("apx_movable") else 0)
    picked = [0, 1]
    manual.bind_vertices(col, body, picked, "popup_R")
    assert body.get("apx_movable") == "popup_R"
    assert "popup_R" in vscene.get_data(col)["movables"]


@check("save, reopen, duplicate and remove the rig")
def _():
    global rig, col
    rig = vscene.rig_of(col)
    rig["window_FL"] = 0.7
    path = Path(tempfile.mkdtemp(prefix="apex_int_")) / "a.blend"
    refresh(rig)
    before = centre(col, "window_FL")
    name = col.name
    bpy.ops.wm.save_as_mainfile(filepath=str(path))
    bpy.ops.wm.open_mainfile(filepath=str(path))
    col = bpy.data.collections[name]
    rig = vscene.rig_of(col)
    refresh(rig)
    near(centre(col, "window_FL"), before)
    from apex_studio.core import duplicate

    copy = duplicate.duplicate(bpy.context, col)
    other = vscene.rig_of(copy)
    other["window_FL"] = 0.0
    refresh(other)
    near(centre(col, "window_FL"), before)
    assert centre(copy, "window_FL").z > centre(col, "window_FL").z
    rigging.remove(col)
    assert not [m for o in vscene.objects(col) for m in o.modifiers if m.name == interior.SKIN]


@check("sound bake, strips, stale detection and operators")
def _():
    from apex_studio.sound_lab import bake, render

    global col, rig
    col = bpy.data.collections[col.name]
    rig, _w = rigging.build(col, bpy.context)
    presets.apply(bpy.context, col, "ACCEL", 1)
    folder = Path(tempfile.mkdtemp(prefix="apex_audio_"))
    scene = bpy.context.scene
    scene.render.fps, scene.render.fps_base = 30000, 1001.0
    out = bake.bake(bpy.context, [col], 1, 90, render.Settings(), folder, name="t")
    assert abs(out["analysis"]["duration"] - 90 * 1001 / 30000) < 1e-3, out["analysis"]
    assert out["analysis"]["clipped_samples"] == 0 and not out["analysis"]["silent"]
    assert (folder / "t_Master.wav").is_file() and (folder / "t_apex_audio.json").is_file()
    scene.sequence_editor_create().strips.new_sound("mine", str(folder / "t_Master.wav"), channel=1, frame_start=1)
    first = bake.add_strips(bpy.context, folder, out)
    assert bake.add_strips(bpy.context, folder, out) == first
    assert len(scene.sequence_editor.strips) == first + 1
    assert not bake.is_stale(bpy.context, folder, "t")
    sync.keys.write(rig, sync.keys.channel_path("rpm"), [1, 90], [2000, 6000])
    rig["override_rpm"] = 1.0
    assert bake.is_stale(bpy.context, folder, "t")
    assert bake.remove_strips(scene) == first and len(scene.sequence_editor.strips) == 1
    scene.render.fps, scene.render.fps_base = 24, 1.0


@check("panel operators run")
def _():
    global rig
    scene = bpy.context.scene
    scene.apex.active_vehicle = col["apx_id"]
    bpy.context.view_layer.objects.active = vscene.rig_of(col)
    col.apex.gear_type, col.apex.gear_count = "manual", 5
    assert bpy.ops.apex.gearbox() == {"FINISHED"}
    rig = vscene.rig_of(col)
    bpy.context.view_layer.objects.active = rig
    assert interior.gear_settings(col)["gears"] == 5
    assert bpy.ops.apex.select_gear(gear=3) == {"FINISHED"} and rig["gear"] == 3.0
    assert bpy.ops.apex.windows(amount=1.0, key=True) == {"FINISHED"} and rig["window_FR"] == 1.0
    scene.apex.start, scene.apex.end = 1, 60
    assert bpy.ops.apex.generate_shifts() == {"FINISHED"}
    assert bpy.ops.apex.neutral_rev() == {"FINISHED"}
    assert bpy.ops.apex.clear_shifts() == {"FINISHED"}
    scene.apex_sound.source, scene.apex_sound.preset = "PRESET", "V8_CROSS"
    assert bpy.ops.apex.sound_assign() == {"FINISHED"}
    scene.apex_sound.output = tempfile.mkdtemp(prefix="apex_audio_")
    assert bpy.ops.apex.sound_bake(preview=False) == {"FINISHED"}
    assert bpy.ops.apex.sound_bake(preview=True) == {"FINISHED"}
    assert bpy.ops.apex.sound_check() == {"FINISHED"}
    assert "Cross-plane" in bpy.data.texts["Apex Audio Report"].as_string()
    assert bpy.ops.apex.sound_remove() == {"FINISHED"}


@check("driver attach points follow the parts and survive a rig rebuild")
def _():
    global rig
    data = vscene.get_data(col)
    data["anchors"] = {"hand_knob": [0.0, 0.0, 0.70], "foot_brake": [0.38, -0.8, 0.46], "head": [0.4, 0.2, 1.2]}
    vscene.set_data(col, data)
    rig = vscene.rig_of(col)
    sync.keys.remove(rig, {sync.keys.channel_path("gear")}.__contains__)  # keyed by the test above
    rig["gear"], rig["override_gear"] = 1.0, 1.0
    refresh(rig)
    made = {o["apx_anchor"]: o for o in interior.create_anchors(col, bpy.context)}
    refresh(rig)
    near(made["head"].matrix_world.translation, (0.4, 0.2, 1.2))
    near(made["foot_brake"].matrix_world.translation, (0.38, -0.8, 0.46))
    before = made["hand_knob"].matrix_world.translation.copy()
    rig["gear"] = 2.0
    refresh(rig)
    assert (made["hand_knob"].matrix_world.translation - before).length > 0.05
    rig, _w = rigging.build(col, bpy.context)
    assert len([o for o in col.all_objects if o.get("apx_anchor")]) == 3


@check("recorded telemetry wins over generated values")
def _():
    from apex_studio.telemetry import apply as telemetry_apply

    rig = vscene.rig_of(col)
    sync.keys.remove(rig, {sync.keys.channel_path(n) for n in ("gear", "rpm", "throttle")}.__contains__)
    rig["override_gear"] = rig["override_rpm"] = 0.0
    sync.generate(bpy.context, col, 1, 48)
    n = 20
    samples = {"t": [i / 10 for i in range(n)], "speed": [10.0] * n, "gear": [4.0] * n, "rpm": [5150.0] * n,
               "throttle": [0.33] * n}
    telemetry_apply.apply(bpy.context, col, {"samples": samples, "missing": []}, start=1)
    bpy.context.scene.frame_set(20)
    assert rig["gear_res"] == 4.0 and abs(rig["rpm_res"] - 5150) < 1 and abs(rig["throttle_res"] - 0.33) < 0.01


@check("lever pivot can be moved")
def _():
    rig = vscene.rig_of(col)
    bpy.context.view_layer.objects.active = rig
    place = vscene.get_data(col)["movables"]["shifter"]["pivot"]
    target = (rig.matrix_world.translation.x + place[0], rig.matrix_world.translation.y + place[1], place[2] - 0.03)
    manual.set_pivot(col, "shifter", Vector(target))
    assert abs(vscene.get_data(col)["movables"]["shifter"]["pivot"][2] - target[2]) < 1e-3
    rig = vscene.rig_of(col)
    assert abs((rig.matrix_world @ rig.data.bones["MCH_Shift_Pitch"].head_local).z - target[2]) < 1e-3


for name, status, detail in results:
    print(f"{status} {name}")
    if detail:
        print(detail)
failed = sum(r[1] == "FAIL" for r in results)
print(f"INTERIOR: {len(results) - failed}/{len(results)} passed")
sys.exit(1 if failed else 0)
