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
from mathutils import Matrix, Vector  # noqa: E402

import apex_studio  # noqa: E402
from apex_studio.animation import drive, path_tools, pathplan, sync  # noqa: E402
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


def same(a, b):
    if isinstance(a, dict):
        assert a.keys() == b.keys()
        a, b = list(a.values()), [b[k] for k in a]
    if isinstance(a, (list, tuple)):
        assert len(a) == len(b)
        for x, y in zip(a, b):
            same(x, y)
    else:
        assert abs(a - b) < 1e-5, (a, b)


def add(kind, at, **values):
    assert bpy.ops.apex.path_event_add(kind=kind, at=at, **values) == {"FINISHED"}


def _holder(cls, layout):
    holder = type("Holder", (), {})()
    holder.layout = layout
    if hasattr(cls, "draw_vehicle"):
        holder.draw_vehicle = lambda *a: cls.draw_vehicle(holder, *a)
    return holder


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


def drive_to_end(scene, col, rig):
    """(start, end) of the master bone after a preview along the current path."""
    assert bpy.ops.apex.preview_drive() == {"FINISHED"}
    return position(scene, rig, scene.apex.start), position(scene, rig, scene.apex.end)


@check("a moved, turned or transform-applied car still follows its path")
def _():
    for case in ("moved", "applied"):
        scene, col, rig, curve = fresh()
        rig.location, rig.rotation_euler = (10, -20, 0), (0, 0, math.radians(90))
        bpy.context.view_layer.update()
        if case == "applied":
            for obj in bpy.context.selected_objects:
                obj.select_set(False)
            for obj in (rig, *vscene.objects(col)):
                obj.select_set(True)
            bpy.context.view_layer.objects.active = rig
            bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
        a, b = drive_to_end(scene, col, rig)
        assert a.length < 0.01, (case, a)
        assert (b - Vector((14, -100, 0))).length < 0.01, (case, b)
        body = [o for o in vscene.objects(col) if o.type == "MESH" and o.get("apx_wheel")]
        scene.frame_set(scene.apex.start)
        graph = bpy.context.evaluated_depsgraph_get()
        centre = sum((o.evaluated_get(graph).matrix_world @ Vector(c) for o in body for c in o.bound_box),
                     Vector()) / (8 * len(body))
        assert math.hypot(centre.x, centre.y) < 0.6, (case, centre)


class Drawing:
    """The Draw Path operator driven by hand: no window in background mode."""

    def __init__(self, extend):
        from apex_studio.ui import ops_path

        self.ops = ops_path
        self.op = type("Op", (), {n: v for n, v in vars(ops_path.APEX_OT_path_draw).items()
                                  if n in ("invoke", "modal", "_show")})()
        self.op.extend, self.op.report = extend, lambda *a: None
        region = type("Region", (), {"x": 0, "y": 0, "width": 100, "height": 100, "type": "WINDOW"})()
        nothing = lambda *a: None  # noqa: E731
        fake = {"area": type("Area", (), {"type": "VIEW_3D", "regions": [region]})(),
                "space_data": type("Space", (), {"region_3d": None})(),
                "window_manager": type("WM", (), {"modal_handler_add": nothing})(),
                "workspace": type("WS", (), {"status_text_set": nothing})()}

        class Context:
            def __getattr__(_self, name):
                return fake[name] if name in fake else getattr(bpy.context, name)

        self.context = Context()
        assert self.op.invoke(self.context, None) == {"RUNNING_MODAL"}

    def send(self, kind, point=None):
        event = type("Event", (), {"type": kind, "value": "PRESS", "mouse_x": 5, "mouse_y": 5})()
        real, self.ops._ground_point = self.ops._ground_point, lambda *a: Vector(point)
        try:
            return self.op.modal(self.context, event)
        finally:
            self.ops._ground_point = real


@check("continuing a path adds road after the end; events keep their distance")
def _():
    scene, col, rig, curve = fresh()
    add("SPEED", 50, speed=20)
    before = path_tools.length_of(curve)
    drawing = Drawing(extend=True)
    drawing.send("LEFTMOUSE", (40, -120, 0))
    drawing.send("LEFTMOUSE", (80, -120, 0))
    assert drawing.send("RET") == {"FINISHED"}
    assert scene.apex.path == curve and len(curve.data.splines[0].bezier_points) == 6
    after = path_tools.length_of(curve)
    assert after > before + 60, (before, after)
    at = path_tools.events_of(curve)[0]["at"]
    assert abs(at * after - 0.5 * before) < 0.1, (at * after, before / 2)
    _a, b = drive_to_end(scene, col, rig)
    assert (b - Vector((80, -120, 0))).length < 0.01, b


@check("Esc and Backspace never remove the path being continued")
def _():
    scene, col, rig, curve = fresh()
    add("STOP", 50)
    before, events = path_tools.length_of(curve), path_tools.events_of(curve)
    drawing = Drawing(extend=True)
    drawing.send("LEFTMOUSE", (40, -120, 0))
    drawing.send("BACK_SPACE")
    drawing.send("BACK_SPACE")
    assert len(curve.data.splines[0].bezier_points) == 4
    drawing.send("LEFTMOUSE", (40, -120, 0))
    assert drawing.send("ESC") == {"CANCELLED"}
    assert len(curve.data.splines[0].bezier_points) == 4
    assert abs(path_tools.length_of(curve) - before) < 0.01
    assert path_tools.events_of(curve) == events


@check("a new path drawn after moving the car starts where the car is")
def _():
    scene, col, rig, curve = fresh()
    rig.location, rig.rotation_euler = (10, -20, 0), (0, 0, math.radians(90))
    bpy.context.view_layer.update()
    drawing = Drawing(extend=False)
    drawing.send("LEFTMOUSE", (40, -20, 0))
    assert drawing.send("RET") == {"FINISHED"}
    a, b = drive_to_end(scene, col, rig)
    assert (a - Vector((10, -20, 0))).length < 0.01 and (b - Vector((40, -20, 0))).length < 0.01, (a, b)


@check("hiding the scene while sampling changes nothing and is undone")
def _():
    scene, col, rig, curve = fresh()
    mine = bpy.data.objects.new("hidden by the user", bpy.data.meshes.new("m"))
    scene.collection.objects.link(mine)
    mine.hide_viewport = True
    shown = {o.name for o in scene.objects if not o.hide_viewport}
    assert bpy.ops.apex.preview_drive() == {"FINISHED"}
    quiet = [sync.sample_rows(bpy.context, col, 1, 40)]
    assert mine.hide_viewport and {o.name for o in scene.objects if not o.hide_viewport} == shown
    quiet.append(sync._read_rows(bpy.context, col, 1, 40))
    same(*quiet)


@check("a character is seated in a moved, turned or applied car, rigged before or after")
def _():
    def select(objs):
        for obj in bpy.context.selected_objects:
            obj.select_set(False)
        for obj in objs:
            obj.select_set(True)
        bpy.context.view_layer.objects.active = objs[0]

    def seated(case):
        scene, col, rig, curve = fresh()
        turn = Matrix.Translation((10, -20, 0)) @ Matrix.Rotation(math.radians(90), 4, "Z")
        if case in ("rig", "applied", "applied all", "rebuilt"):
            rig.matrix_world = turn
        elif case in ("meshes", "before rig"):
            if case == "before rig":
                rigging.remove(col)
            for obj in vscene.objects(col):
                if obj.parent is None or obj.parent not in vscene.objects(col):
                    obj.matrix_world = turn @ obj.matrix_world
            bpy.context.view_layer.update()
            if case == "before rig":
                rigging.build(col, bpy.context)
        bpy.context.view_layer.update()
        if case.startswith("applied"):
            select([rig, *(vscene.objects(col) if case == "applied all" else [])])
            bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
        if case == "rebuilt":
            rigging.build(col, bpy.context)
        arm = fixtures.humanoid()
        binding.assign(bpy.context, col, arm)
        graph = bpy.context.evaluated_depsgraph_get()
        shell = max((o for o in vscene.objects(col) if o.type == "MESH"), key=lambda o: o.dimensions.length)
        centre = sum((shell.evaluated_get(graph).matrix_world @ Vector(c) for c in shell.bound_box), Vector()) / 8
        pose = arm.evaluated_get(graph)
        return [pose.matrix_world @ b.head - centre for b in pose.pose.bones], centre

    still, home = seated("untouched")
    turn = Matrix.Rotation(math.radians(90), 3, "Z")
    for case in ("rig", "applied", "applied all", "rebuilt", "meshes", "before rig"):
        got, centre = seated(case)
        assert (centre - home).length > 15, (case, "the car went back to the origin", centre)
        worst = max((turn @ a - b).length for a, b in zip(still, got))
        assert worst < 0.03, (case, round(worst, 3))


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


@check("paint presets stay on one car; preview render leaves the scene alone")
def _():
    from apex_studio.ui import ops_look

    scene, col, rig, curve = fresh()
    other = builder.build(fixtures.cabin_asset(False), bpy.context)
    paint = {}
    for key, one in (("a", col), ("b", other)):
        paint[key] = [m for m in bpy.data.materials if m.get("apx_id") == one["apx_id"]
                      and m.get("apx_category") == "paint"]
    scene.apex.active_vehicle = col["apx_id"]
    bpy.context.view_layer.objects.active = None

    def colour(materials):
        node = materials[0].node_tree.nodes.get("APX_Color") or materials[0].node_tree.nodes.get("APX_Recolor")
        value = node.outputs[0].default_value if node.type == "RGB" else node.inputs[7].default_value
        return [round(v, 3) for v in value][:3]

    if paint["a"]:
        before = colour(paint["b"])
        assert bpy.ops.apex.paint_preset(index=6) == {"FINISHED"}
        assert colour(paint["a"]) == [round(c, 3) for c in ops_look.PAINTS[6][1]], colour(paint["a"])
        assert colour(paint["b"]) == before
    inventory_ = (len(bpy.data.scenes), len(bpy.data.objects), len(bpy.data.lights), len(bpy.data.cameras),
                  scene.camera)
    assert bpy.ops.apex.vehicle_preview() == {"FINISHED"}
    assert Path(scene.apex_look.last_preview).stat().st_size > 1000
    after = (len(bpy.data.scenes), len(bpy.data.objects), len(bpy.data.lights), len(bpy.data.cameras), scene.camera)
    assert inventory_ == after, (inventory_, after)
    assert ops_look.swatch((0.5, 0.1, 0.1), "GLOSS") >= 0


@check("textured skins: tint keeps the texture, cover replaces it, restore undoes")
def _():
    import numpy as np

    from apex_studio.materials import pbr

    scene, col, rig, curve = fresh()
    paint = next(m for m in pbr.vehicle_materials(col["apx_id"]) if m.get("apx_category") == "paint")
    image = bpy.data.images.new("skin", 8, 8)
    image.pixels = np.tile((0.0, 0.0, 0.0, 1.0), 64).tolist()
    spec, images = pbr.spec_of(paint)
    spec.base_tex, spec.tint_base = "skin", False
    pbr.build(paint, spec, {**images, "base_tex": image})
    nodes = paint.node_tree.nodes
    col.apex.paint_color = (0.8, 0.1, 0.1)
    assert [round(v, 2) for v in nodes["APX_Recolor"].inputs[7].default_value][:3] == [0.8, 0.1, 0.1]
    assert nodes["APX_Cover"].inputs[0].default_value == 0.0
    col.apex.paint_cover = True
    assert nodes["APX_Cover"].inputs[0].default_value == 1.0
    assert [round(v, 2) for v in nodes["APX_CoverColor"].outputs[0].default_value][:3] == [0.8, 0.1, 0.1]
    assert [round(v, 2) for v in nodes["APX_Recolor"].inputs[7].default_value][:3] == [1, 1, 1]
    col.apex.paint_cover = False
    assert nodes["APX_Cover"].inputs[0].default_value == 0.0


@check("gallery lists cars, with and without a picture")
def _():
    from apex_studio.ui import ops_look

    scene, col, rig, curve = fresh()
    for i in range(30):
        item = scene.apex.cars.add()
        item.car_id = item.name = item.label = f"car_{i}"
    items = ops_look._grid_items(scene.apex_look, bpy.context)
    assert len(items) == ops_look.PAGE and "no picture" in items[0][1] and items[0][3] > 0, items[0]
    assert bpy.ops.apex.car_page(step=1) == {"FINISHED"}
    assert len(ops_look._grid_items(scene.apex_look, bpy.context)) == 6


@check("engine audition renders a short, quiet file without playing in background")
def _():
    import numpy as np


    scene, col, rig, curve = fresh()
    scene.apex_look.rpm = 4200
    assert bpy.ops.apex.engine_play() == {"FINISHED"}
    path = Path(bpy.app.tempdir) / "apex_audition.wav"
    import wave

    with wave.open(str(path)) as f:
        data = np.frombuffer(f.readframes(f.getnframes()), np.int16) / 32768
        seconds = f.getnframes() / f.getframerate()
    assert 2.9 < seconds < 3.2 and 0.02 < np.abs(data).max() <= 0.3, (seconds, np.abs(data).max())
    assert bpy.ops.apex.engine_stop() == {"FINISHED"}


@check("basic view hides technical panels, advanced shows them; all panels draw")
def _():
    from apex_studio.ui import ops_driver, ops_look, panels

    class Layout:
        def __getattr__(self, _name):
            return lambda *a, **k: Layout()

    scene, col, rig, curve = fresh()
    assert not panels.APEX_PT_diagnostics.poll(bpy.context)
    for advanced in (False, True):
        scene.apex_look.advanced = advanced
        for module in (panels, ops_look, ops_driver):
            for cls in module.CLASSES:
                if cls.__name__.startswith("APEX_PT"):
                    cls.draw(_holder(cls, Layout()), bpy.context)
    assert panels.APEX_PT_diagnostics.poll(bpy.context)


for name, state_, detail in results:
    print(f"{state_}  {name}")
    if detail:
        print(detail)
failed = sum(s != "PASS" for _, s, _ in results)
print(f"DRIVING STUDIO: {len(results) - failed}/{len(results)} passed")
sys.exit(1 if failed else 0)
