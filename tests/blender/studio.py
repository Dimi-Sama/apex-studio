"""Run: blender -b --factory-startup --python-exit-code 1 --python tests/blender/studio.py
Driving Studio paths, preview and Bake Everything with original fixtures."""
import math
import sys
import tempfile
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import bpy  # noqa: E402

import apex_studio  # noqa: E402
from apex_studio.animation import drive, path_tools, pathplan  # noqa: E402
from apex_studio.core import scene as vscene  # noqa: E402
from apex_studio.driver_studio import binding  # noqa: E402
from apex_studio.importers import builder  # noqa: E402
from apex_studio.rigging import rig as rigging  # noqa: E402
from tests import driver_fixtures as fixtures  # noqa: E402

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


def fresh(fps=24, base=1.0):
    bpy.ops.wm.read_homefile(use_empty=True, use_factory_startup=True)
    scene = bpy.context.scene
    scene.render.fps, scene.render.fps_base = fps, base
    col = builder.build(fixtures.cabin_asset(False), bpy.context)
    rig, _ = rigging.build(col, bpy.context)
    curve = path_tools.new_curve(bpy.context, col, [(0, 0, 0), (0, -30, 0), (14, -60, 0), (14, -100, 0)])
    scene.apex.path = curve
    scene.apex.start = 1
    return scene, col, rig, curve


def position(scene, rig, frame):
    scene.frame_set(frame)
    ev = rig.evaluated_get(bpy.context.evaluated_depsgraph_get())
    return (ev.matrix_world @ ev.pose.bones["CTRL_Master"].matrix).translation.copy()


def add(kind, at, **values):
    assert bpy.ops.apex.path_event_add(kind=kind, at=at, **values) == {"FINISHED"}


apex_studio.register()


@check("path events: add, edit, delete, markers, reverse")
def _():
    scene, col, rig, curve = fresh()
    add("SPEED", 20, speed=80)
    add("DRIFT", 40, end=60, angle=25)
    add("BRAKE", 65, end=80, speed=20)
    add("STOP", 90, hold=1.0)
    events = path_tools.events_of(curve)
    assert [e["type"] for e in events] == ["SPEED", "DRIFT", "BRAKE", "STOP"]
    markers = bpy.data.collections[path_tools.MARKERS].objects
    assert len(markers) == 11 and all(o.hide_render for o in markers), len(markers)
    first = curve.data.splines[0].bezier_points[0].co.copy()
    length = path_tools.length_of(curve)
    assert bpy.ops.apex.path_reverse() == {"FINISHED"}
    assert (curve.data.splines[0].bezier_points[-1].co - first).length < 1e-5
    assert abs(path_tools.length_of(curve) - length) < 0.01
    drift = next(e for e in path_tools.events_of(curve) if e["type"] == "DRIFT")
    assert abs(drift["at"] - 0.4) < 1e-6 and drift["angle"] == -25
    assert bpy.ops.apex.path_event_delete(ident=drift["id"]) == {"FINISHED"}
    assert len(path_tools.events_of(curve)) == 3
    assert len(bpy.data.collections[path_tools.MARKERS].objects) == 9


@check("drive: arrives, stops and holds, drifts, keeps a backup of user keys")
def _():
    scene, col, rig, curve = fresh()
    rig.pose.bones["CTRL_Master"].location = (0, 0, 0)
    rig.pose.bones["CTRL_Master"].keyframe_insert("location", frame=1)
    add("STOP", 50, hold=2.0)
    add("DRIFT", 65, end=90, angle=30)
    report = path_tools.drive_path(bpy.context, col, curve, 1, pathplan.Settings(cruise=60))
    end = report["end"]
    a, b = position(scene, rig, 1), position(scene, rig, end)
    assert (b - a).length > 80, (a, b)
    points = [position(scene, rig, f) for f in range(1, end + 1)]
    still = sum((q - p).length < 1e-3 for p, q in zip(points, points[1:]))
    assert 45 <= still <= 52, still
    drift = []
    for f in range(1, end + 1, 3):
        scene.frame_set(f)
        drift.append(rig["drift_angle"])
    assert max(drift) > math.radians(25), max(drift)
    assert rig["apx_backup"] in bpy.data.actions
    again = path_tools.drive_path(bpy.context, col, curve, 1, pathplan.Settings(cruise=60))
    assert again["end"] == end
    assert (position(scene, rig, end) - b).length < 1e-4, "not repeatable"
    assert len([a for a in bpy.data.actions if a.name.endswith("_BeforePath")]) == 1


@check("duration is the same at 24, 30, 60 and 23.976 fps")
def _():
    seconds = {}
    for fps, base in ((24, 1.0), (30, 1.0), (60, 1.0), (24, 1.001)):
        scene, col, rig, curve = fresh(fps, base)
        report = path_tools.drive_path(bpy.context, col, curve, 1, pathplan.Settings(cruise=54))
        seconds[(fps, base)] = (report["end"] - 1) / (fps / base)
    assert max(seconds.values()) - min(seconds.values()) < 0.1, seconds


def inventory(scene):
    sounds = len(scene.sequence_editor.strips_all) if scene.sequence_editor else 0
    return (len(bpy.data.objects), sum(len(o.constraints) for o in scene.objects),
            len([a for a in bpy.data.actions if "Apex" in a.name]), sounds)


@check("preview and Bake Everything with a driver, effects and audio, twice")
def _():
    scene, col, rig, curve = fresh()
    scene.apex_path.cruise = 40
    add("BRAKE", 60, end=75, speed=12)
    add("DRIFT", 25, end=50, angle=22)
    arm = fixtures.humanoid()
    root = binding.assign(bpy.context, col, arm)
    assert bpy.ops.apex.preview_drive() == {"FINISHED"}
    assert not root.get("apx_baked")
    assert scene.apex.end > 100
    with tempfile.TemporaryDirectory() as tmp:
        bpy.ops.wm.save_as_mainfile(filepath=str(Path(tmp) / "scene.blend"))
        scene = bpy.context.scene
        scene.apex_path.do_audio = True
        assert bpy.ops.apex.bake_everything() == {"FINISHED"}, scene.apex_path.report
        root = binding.bindings(scene)[0]
        assert root.get("apx_baked") and "FAILED" not in scene.apex_path.report, scene.apex_path.report
        first = inventory(scene)
        assert first[3] >= 1, "no audio strip"
        assert bpy.ops.apex.bake_everything() == {"FINISHED"}
        assert inventory(scene) == first, (first, inventory(scene))


@check("a failing stage is named and the others are not claimed")
def _():
    scene, col, rig, curve = fresh()
    curve.data.splines.clear()
    try:
        bpy.ops.apex.bake_everything()
    except RuntimeError:
        pass
    assert "Vehicle motion FAILED" in scene.apex_path.report, scene.apex_path.report
    assert "Done: nothing" in scene.apex_path.report


@check("panels draw and detaching restores")
def _():
    from apex_studio.ui import ops_path

    class Layout:
        def __getattr__(self, _name):
            return lambda *a, **k: Layout()

    scene, col, rig, curve = fresh()
    add("SPEED", 50)
    for cls in (ops_path.APEX_PT_path, ops_path.APEX_PT_path_options):
        cls.draw(type("Holder", (), {"layout": Layout()})(), bpy.context)
    assert bpy.ops.apex.preview_drive() == {"FINISHED"}
    drive.detach_path(col)
    assert drive.PATH_CONSTRAINT not in rig.pose.bones["CTRL_Master"].constraints
    assert vscene.rig_of(col) is rig


for name, state_, detail in results:
    print(f"{state_}  {name}")
    if detail:
        print(detail)
failed = sum(s != "PASS" for _, s, _ in results)
print(f"DRIVING STUDIO: {len(results) - failed}/{len(results)} passed")
sys.exit(1 if failed else 0)
