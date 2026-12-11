# SPDX-License-Identifier: GPL-3.0-or-later
"""Driving Studio: draw a path, place events, preview and bake everything."""
import bpy
from bpy.props import BoolProperty, EnumProperty, FloatProperty, IntProperty
from bpy_extras import view3d_utils
from mathutils import Vector
from mathutils.geometry import intersect_line_plane

from ..animation import drive, path_extend, path_tools, pathplan, sync
from ..core import scene as vscene
from ..driver_studio import animate, binding
from ..world_studio import build as world_build
from ..world_studio import roadline, roads
from .ops_garage import ApexOperator
from .ops_sound import output_folder, rigged_vehicles
from .ops_vehicle import vehicle
from .panels import Panel


class ApexPath(bpy.types.PropertyGroup):
    cruise: FloatProperty(name="Start Speed km/h", default=50.0, min=1.0, max=400.0)
    acceleration: FloatProperty(name="Acceleration", default=3.5, min=0.5, max=60.0, subtype="NONE",
                                description="Metres per second squared")
    deceleration: FloatProperty(name="Braking", default=6.0, min=0.5, max=20.0,
                                description="Metres per second squared")
    standing_start: BoolProperty(name="Standing Start")
    closed: BoolProperty(name="Closed Loop", description="Join the last drawn point to the first")
    snap_drawn: BoolProperty(name="Snap to Road", default=True,
                             description="After drawing, lay the path on the imported track's road")
    do_motion: BoolProperty(name="Vehicle Motion", default=True)
    do_interior: BoolProperty(name="Interior (gears, pedals)", default=True)
    do_driver: BoolProperty(name="Driver and Passengers", default=True)
    do_vfx: BoolProperty(name="Effects", default=True)
    vfx_smoke: BoolProperty(name="Tyre Smoke", default=True)
    vfx_flames: BoolProperty(name="Exhaust Flames", default=True)
    do_audio: BoolProperty(name="Sound Lab", default=False)
    all_vehicles: BoolProperty(name="All Rigged Cars", description="Otherwise only the active car")
    report: bpy.props.StringProperty(options={"SKIP_SAVE"})


def settings(scene):
    p = scene.apex_path
    return pathplan.Settings(cruise=p.cruise, acceleration=p.acceleration, deceleration=p.deceleration,
                             standing_start=p.standing_start)


def _curve(context):
    curve = context.scene.apex.path
    path_tools.check(curve)
    return curve


def _view(context, event):
    """(3D view region, view) under the mouse, or None over a panel or header.
    A button in the sidebar leaves context.region on the sidebar itself."""
    def holds(region):
        return 0 <= event.mouse_x - region.x < region.width and 0 <= event.mouse_y - region.y < region.height

    window = next((r for r in context.area.regions if r.type == "WINDOW"), None)
    if window is None or not holds(window) or any(r.type != "WINDOW" and r.width > 1 and holds(r)
                                                   for r in context.area.regions):
        return None
    return window, context.space_data.region_3d


def _ground_point(context, event, height, region, view, road=None):
    """Where the mouse points: on the imported road, else on the chosen ground,
    else on a flat plane."""
    mouse = (event.mouse_x - region.x, event.mouse_y - region.y)
    origin = view3d_utils.region_2d_to_origin_3d(region, view, mouse)
    direction = view3d_utils.region_2d_to_vector_3d(region, view, mouse)
    if road is not None:
        location = road.ray_cast(origin, direction)[0]
        if location is not None:
            return location
    ground = context.scene.apex.ground
    if ground is not None:
        inverse = ground.evaluated_get(context.evaluated_depsgraph_get()).matrix_world.inverted()
        local = inverse @ origin
        way = (inverse.to_3x3() @ direction).normalized()
        hit, location, _normal, _index = ground.ray_cast(local, way)
        if hit:
            return ground.matrix_world @ location
    return intersect_line_plane(origin, origin + direction * 10000, Vector((0, 0, height)), Vector((0, 0, 1)))


class APEX_OT_path_draw(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.path_draw"
    bl_label = "Draw Driving Path"
    bl_description = ("Click points in the 3D view. Enter or right click finishes, Backspace removes the last "
                      "point, Esc cancels. The path starts at the car")
    needs = "RIG"

    extend: BoolProperty(name="Continue", default=False, options={"SKIP_SAVE"},
                         description="Add points after the end of the current path")

    @classmethod
    def description(cls, context, properties):
        if properties.extend:
            return ("Add more driving after the end of the current path: click new points, Enter to finish. "
                    "Speed, drift and stop events stay where they are")
        return cls.bl_description

    def invoke(self, context, event):
        if context.area is None or context.area.type != "VIEW_3D":
            self.report({"WARNING"}, "Run this from a 3D viewport")
            return {"CANCELLED"}
        col = vehicle(context)
        rig = vscene.rig_of(col)
        self.previous = context.scene.apex.path
        objects = world_build.road_objects(context.scene)
        self.road = world_build.road_tree(objects) if objects else None
        if self.extend:
            curve = context.scene.apex.path
            try:
                self.old = path_extend.begin(curve)
            except ValueError as exc:
                self.report({"ERROR"}, str(exc))
                return {"CANCELLED"}
            self.curve = curve
            self.points = list(self.old["points"])
            self.height = self.points[-1].z
        else:
            master = rig.matrix_world @ rig.pose.bones["CTRL_Master"].matrix
            self.height = master.translation.z
            ahead = master.to_3x3() @ Vector((0, -1, 0))
            ahead.z = 0.0
            self.points = [master.translation.copy()]
            self.points.append(master.translation + ahead.normalized() * 4.0)  # leave the car the way it points
            self.curve = path_tools.new_curve(context, col, self.points)
        self.fixed = len(self.points)
        context.window_manager.modal_handler_add(self)
        text = "Click: add point   Backspace: remove last   Enter or right click: finish   Esc: cancel"
        context.workspace.status_text_set(("CONTINUE PATH   " if self.extend else "DRAW PATH   ") + text)
        return {"RUNNING_MODAL"}

    def _show(self, closed):
        if self.extend:
            path_extend.show(self.curve, self.old, self.points[self.fixed:])
        else:
            path_tools.set_points(self.curve, self.points, closed)

    def modal(self, context, event):
        if event.type in {"MIDDLEMOUSE", "WHEELUPMOUSE", "WHEELDOWNMOUSE"} or event.type.startswith("NUMPAD"):
            return {"PASS_THROUGH"}
        closed = context.scene.apex_path.closed
        if event.type == "LEFTMOUSE" and event.value == "PRESS":
            view = _view(context, event)
            if view is None:
                return {"PASS_THROUGH"}
            point = _ground_point(context, event, self.height, *view, self.road)
            if point is None:
                self.report({"WARNING"}, "Look down at the ground to place points")
            else:
                self.points.append(point)
                self._show(closed)
        elif event.type == "BACK_SPACE" and event.value == "PRESS":
            if len(self.points) > (self.fixed if self.extend else 2):
                self.points.pop()
                self._show(closed)
        elif event.type in {"RET", "NUMPAD_ENTER", "RIGHTMOUSE"} and event.value == "PRESS":
            context.workspace.status_text_set(None)
            self._show(closed)
            context.scene.apex.path = self.curve
            path_tools.refresh_markers(context, self.curve)
            note = ""
            if self.road is not None and context.scene.apex_path.snap_drawn:
                try:
                    self.curve.pop("apx_unsnapped", None)
                    start_z = self.old["points"][0].z if self.extend else self.height
                    roads.snap(context, self.curve, world_build.hits_function(self.road), roadline.Settings(),
                               start_z=start_z)
                    note = ", laid on the road"
                except ValueError as exc:
                    note = f" (not snapped: {exc})"
            if self.extend:
                path_extend.keep_events(context, self.curve, self.old)
            self.report({"INFO"}, f"Path of {path_tools.length_of(self.curve):.0f} m{note}")
            return {"FINISHED"}
        elif event.type == "ESC":
            context.workspace.status_text_set(None)
            if self.extend:
                path_extend.restore(context, self.curve, self.old)
                return {"CANCELLED"}
            data = self.curve.data
            bpy.data.objects.remove(self.curve)
            bpy.data.curves.remove(data)
            context.scene.apex.path = self.previous
            return {"CANCELLED"}
        return {"RUNNING_MODAL"}


class APEX_OT_path_edit(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.path_edit"
    bl_label = "Edit Path"
    bl_description = "Select the path and edit its points; press again to finish and refresh the markers"

    def run(self, context):
        curve = _curve(context)
        if context.object == curve and curve.mode == "EDIT":
            bpy.ops.object.mode_set(mode="OBJECT")
            path_tools.refresh_markers(context, curve)
            return
        if context.object and context.object.mode != "OBJECT":
            bpy.ops.object.mode_set(mode="OBJECT")
        for other in context.selected_objects:
            other.select_set(False)
        curve.hide_set(False)
        curve.select_set(True)
        context.view_layer.objects.active = curve
        bpy.ops.object.mode_set(mode="EDIT")


class APEX_OT_path_reverse(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.path_reverse"
    bl_label = "Reverse Direction"
    bl_description = "Travel the path the other way (events stay on the same places). This is not reverse gear"

    def run(self, context):
        path_tools.reverse_path(context, _curve(context))


SPEEDS = {"ACCEL": 150.0, "BRAKE": 40.0, "SPEED": 60.0}  # what a new event asks for
NAMES = {"ACCEL": ("Accelerate", "TRIA_UP"), "BRAKE": ("Brake", "TRIA_DOWN"), "DRIFT": ("Drift", "FORCE_VORTEX"),
         "STOP": ("Stop", "SNAP_FACE"), "SPEED": ("Set Speed", "SORTTIME")}


class _EventFields:
    at: FloatProperty(name="At %", default=50.0, min=0.0, max=100.0, subtype="PERCENTAGE")
    end: FloatProperty(name="Until %", default=70.0, min=0.0, max=100.0, subtype="PERCENTAGE")
    speed: FloatProperty(name="Speed km/h", default=60.0, min=0.0, max=400.0)
    seconds: FloatProperty(name="Reach It In s", default=0.0, min=0.0, max=60.0,
                           description="0 = the speed is reached at the end of the section. 2.5 = hard launch")
    angle: FloatProperty(name="Angle (+ left)", default=28.0, min=-60.0, max=60.0)
    strength: FloatProperty(name="Strength", default=1.0, min=0.0, max=1.0)
    blend: FloatProperty(name="Entry/Exit m", default=6.0, min=0.5, max=60.0)
    smoke: BoolProperty(name="Tyre Smoke", default=True)
    handbrake: BoolProperty(name="Handbrake Entry")
    hold: FloatProperty(name="Hold s", default=2.0, min=0.0, max=600.0)
    resume: BoolProperty(name="Drive On", default=True)
    priority: IntProperty(name="Priority", default=0, description="Higher wins where drift zones overlap")

    FIELDS = {"ACCEL": ("at", "end", "speed", "seconds"), "SPEED": ("at", "speed"), "BRAKE": ("at", "end", "speed"),
              "DRIFT": ("at", "end", "angle", "strength", "blend", "smoke", "handbrake", "priority"),
              "STOP": ("at", "hold", "resume")}

    def build(self, kind, ident):
        names = [n for n in self.FIELDS[kind] if n not in ("at", "end")]
        return pathplan.event(kind, self.at / 100, self.end / 100, ident=ident,
                              **{n: getattr(self, n) for n in names})

    def draw_fields(self, kind):
        for name in self.FIELDS[kind]:
            self.layout.prop(self, name)


def _car_position(context, curve):
    """The car's place along the path (percent), to drop events where it is."""
    col = vscene.active_vehicle(context)
    rig = vscene.rig_of(col) if col else None
    if rig is None:
        return 50.0
    con = rig.pose.bones["CTRL_Master"].constraints.get(drive.PATH_CONSTRAINT)
    return 100.0 * con.offset_factor if con and con.target == curve else 50.0


class APEX_OT_path_event_add(_EventFields, ApexOperator, bpy.types.Operator):
    bl_idname = "apex.path_event_add"
    bl_label = "Add Path Event"
    bl_description = "Place a speed point, drift zone, braking zone or stop along the path"

    kind: EnumProperty(items=[(k, k.title(), "") for k in pathplan.KINDS])

    def invoke(self, context, event):
        curve = context.scene.apex.path
        if curve is not None:
            self.at = _car_position(context, curve)
            self.end = min(100.0, self.at + 20.0)
        self.speed = SPEEDS.get(self.kind, self.speed)
        return context.window_manager.invoke_props_dialog(self)

    def draw(self, context):
        self.draw_fields(self.kind)

    def run(self, context):
        curve = _curve(context)
        events = path_tools.events_of(curve)
        events.append(self.build(self.kind, pathplan.next_id(events)))
        path_tools.store_events(curve, events)
        path_tools.refresh_markers(context, curve)


def _on_path(line, region, view, mouse, reach=60.0):
    """(fraction of the length, point) of the path under the mouse, or None."""
    sizes = [(b - a).length for a, b in zip(line, line[1:])]
    best, done = None, 0.0
    for (a, b), size in zip(zip(line, line[1:]), sizes):
        p, q = (view3d_utils.location_3d_to_region_2d(region, view, v) for v in (a, b))
        if p is not None and q is not None:
            along = q - p
            t = max(0.0, min(1.0, (mouse - p).dot(along) / along.length_squared)) if along.length_squared else 0.0
            gap = (mouse - p - along * t).length
            if gap <= reach and (best is None or gap < best[0]):
                best = gap, (done + size * t) / sum(sizes), a.lerp(b, t)
        done += size
    return best[1:] if best else None


class APEX_OT_path_mark(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.path_mark"
    bl_label = "Mark on Path"
    bl_description = "Click on the path in the 3D view where this part of the drive happens"
    needs = "RIG"

    kind: EnumProperty(items=[(k, NAMES[k][0], "") for k in pathplan.KINDS])

    @classmethod
    def description(cls, context, properties):
        where = "its start then its end" if properties.kind in pathplan.ZONES else "where it happens"
        return f"{NAMES[properties.kind][0]}: click on the path {where}"

    def invoke(self, context, event):
        if context.area is None or context.area.type != "VIEW_3D":
            self.report({"WARNING"}, "Run this from a 3D viewport")
            return {"CANCELLED"}
        try:
            self.curve = _curve(context)
        except ValueError as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        self.line = path_tools.polyline(self.curve)
        self.picked, self.flag = [], None
        context.window_manager.modal_handler_add(self)
        self._hint(context)
        return {"RUNNING_MODAL"}

    def _hint(self, context):
        name = NAMES[self.kind][0].upper()
        what = "click where it happens"
        if self.kind in pathplan.ZONES:
            what = "click where it ENDS" if self.picked else "click where it STARTS"
        context.workspace.status_text_set(f"{name}: {what} on the path   Esc or right click: cancel")

    def _end(self, context):
        context.workspace.status_text_set(None)
        if self.flag is not None:
            bpy.data.objects.remove(self.flag)
            self.flag = None

    def modal(self, context, event):
        if event.type in {"ESC", "RIGHTMOUSE"} and event.value == "PRESS":
            self._end(context)
            return {"CANCELLED"}
        if event.type != "LEFTMOUSE" or event.value != "PRESS":
            return {"PASS_THROUGH"}
        view = _view(context, event)
        if view is None:
            return {"PASS_THROUGH"}
        mouse = Vector((event.mouse_x - view[0].x, event.mouse_y - view[0].y))
        found = _on_path(self.line, *view, mouse)
        if found is None:
            self.report({"WARNING"}, "Click on the path")
            return {"RUNNING_MODAL"}
        self.picked.append(found[0])
        if self.kind in pathplan.ZONES and len(self.picked) == 1:
            self.flag = bpy.data.objects.new("APX section start", None)
            self.flag.location, self.flag.empty_display_type, self.flag.show_in_front = found[1], "SPHERE", True
            context.scene.collection.objects.link(self.flag)
            self._hint(context)
            return {"RUNNING_MODAL"}
        self._end(context)
        start, end = min(self.picked), max(self.picked)
        if self.kind in pathplan.ZONES and end - start < 1e-4:
            self.report({"WARNING"}, "The section has no length")
            return {"CANCELLED"}
        events = path_tools.events_of(self.curve)
        ident = pathplan.next_id(events)
        values = {"speed": SPEEDS[self.kind]} if self.kind in SPEEDS else {}
        events.append(pathplan.event(self.kind, start, end if self.kind in pathplan.ZONES else None, ident=ident,
                                     **values))
        path_tools.store_events(self.curve, events)
        path_tools.refresh_markers(context, self.curve)
        if not bpy.app.background:  # its speed or angle, straight away
            bpy.ops.apex.path_event_edit("INVOKE_DEFAULT", ident=ident)
        return {"FINISHED"}


class APEX_OT_path_event_edit(_EventFields, ApexOperator, bpy.types.Operator):
    bl_idname = "apex.path_event_edit"
    bl_label = "Edit Path Event"
    bl_description = "Change or move this event"

    ident: IntProperty()

    def _find(self, context):
        curve = _curve(context)
        events = path_tools.events_of(curve)
        found = next((e for e in events if e["id"] == self.ident), None)
        if found is None:
            raise ValueError("That event is gone.")
        return curve, events, found

    def invoke(self, context, event):
        try:
            _curve_, _events, found = self._find(context)
        except ValueError as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        for name in self.FIELDS[found["type"]]:
            value = found[name]
            setattr(self, name, value * 100 if name in ("at", "end") else value)
        return context.window_manager.invoke_props_dialog(self)

    def draw(self, context):
        _curve_, _events, found = self._find(context)
        self.draw_fields(found["type"])

    def run(self, context):
        curve, events, found = self._find(context)
        events[events.index(found)] = self.build(found["type"], self.ident)
        path_tools.store_events(curve, events)
        path_tools.refresh_markers(context, curve)


class APEX_OT_path_event_delete(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.path_event_delete"
    bl_label = "Delete Path Event"

    ident: IntProperty()

    def run(self, context):
        curve = _curve(context)
        path_tools.store_events(curve, [e for e in path_tools.events_of(curve) if e["id"] != self.ident])
        path_tools.refresh_markers(context, curve)


def _moved(col, curve):
    """The car follows a path but its rig object was moved or turned since."""
    rig = vscene.rig_of(col)
    if curve is None or rig.pose.bones["CTRL_Master"].constraints.get(drive.PATH_CONSTRAINT) is None:
        return False
    world = rig.matrix_world
    return world.translation.length > 1e-3 or abs(world.to_euler().z) > 1e-3


def _curve_for(context, col):
    rig = vscene.rig_of(col)
    if col == vscene.active_vehicle(context) and context.scene.apex.path is not None:
        return context.scene.apex.path
    return bpy.data.objects.get(rig.get("apx_path_name", ""))


def _seated(context, col):
    return [r for r in binding.bindings(context.scene) if binding.info(r)["vehicle"] == col["apx_id"]]


# ---- the stages of a bake, in dependency order ------------------------------

def _ground(context):
    """The chosen ground object, else the imported track's road surfaces."""
    ground = context.scene.apex.ground
    if ground is None and world_build.root_collection(context.scene) is not None:
        return roads.road_hits(context)
    return ground


def _stage_motion(context, cols, report):
    scene = context.scene
    s = scene.apex
    ground = _ground(context)
    last = s.start
    for col in cols:
        curve = _curve_for(context, col)
        if curve is not None:
            out = path_tools.drive_path(context, col, curve, s.start, settings(scene), ground=ground)
            report.extend(out["warnings"])
            report.append(f"{col.name}: {out['driven_m']} m in {out['seconds']} s, up to {out['top_kmh']} km/h")
            last = max(last, out["end"])
        else:
            drive.solve(context, col, s.start, s.end, ground=ground, auto_steer=s.auto_steer)
            last = max(last, s.end)
    s.end = last
    scene.frame_end = max(scene.frame_end, last)


def _stage_interior(context, cols, report):
    s = context.scene.apex
    for col in cols:
        if "gear_res" in vscene.rig_of(col):
            count = sync.generate(context, col, s.start, s.end, getattr(col.apex, "shift_style", "SPORT"))
            report.append(f"{col.name}: {count} gear changes")


def _animate(context, cols):
    """Key every occupant; each car's timeline is sampled once, not per person."""
    s = context.scene.apex
    for col in cols:
        roots = _seated(context, col)
        if roots:
            rows = sync.sample_rows(context, col, s.start, s.end)
            for root in roots:
                animate.generate(context, root, s.start, s.end, rows=rows)


def _stage_driver(context, cols, report):
    s = context.scene.apex
    roots = [r for col in cols for r in _seated(context, col)]
    if not roots:
        report.append("No character is seated.")
        return
    for root in roots:
        if root.get("apx_baked"):
            animate.unbake(context, root)
    _animate(context, cols)
    animate.bake_all(context, roots, s.start, s.end)
    report.append(f"{len(roots)} character(s) baked")


def _stage_vfx(context, cols, report):
    p = context.scene.apex_path
    kinds = (["PARTICLES"] if p.vfx_smoke else []) + (["FLAME"] if p.vfx_flames else [])
    for col in cols:
        with _active(context, col):
            for kind in kinds:
                bpy.ops.apex.vfx_build(effect=kind)


def _stage_audio(context, cols, report):
    for col in cols[:1]:
        with _active(context, col):
            sound = context.scene.apex_sound
            previous = sound.all_vehicles
            sound.all_vehicles = len(cols) > 1
            try:
                bpy.ops.apex.sound_bake()
            finally:
                sound.all_vehicles = previous


class _active:
    """Make `col` the active vehicle for operators, then put the choice back."""

    def __init__(self, context, col):
        self.context, self.col = context, col

    def __enter__(self):
        layer, apex = self.context.view_layer, self.context.scene.apex
        self.previous = layer.objects.active, apex.active_vehicle
        layer.objects.active, apex.active_vehicle = None, self.col["apx_id"]

    def __exit__(self, *_exc):
        self.context.view_layer.objects.active, self.context.scene.apex.active_vehicle = self.previous


STAGES = (("Vehicle motion", "do_motion", _stage_motion), ("Interior", "do_interior", _stage_interior),
          ("Driver and passengers", "do_driver", _stage_driver), ("Effects", "do_vfx", _stage_vfx),
          ("Audio", "do_audio", _stage_audio))


def plan_stages(p):
    """Motion already generates the gears, so the interior stage only runs without it."""
    return [(name, func) for name, flag, func in STAGES
            if getattr(p, flag) and not (flag == "do_interior" and p.do_motion)]


class APEX_OT_bake_everything(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.bake_everything"
    bl_label = "Bake Everything"
    bl_description = "Vehicle motion, interior, characters, effects and sound in order. Esc stops between stages"
    needs = "RIG"

    def _start(self, context):
        p = context.scene.apex_path
        s = context.scene.apex
        if s.end <= s.start:
            raise ValueError("End must be after Start.")
        self.cols = rigged_vehicles(context) if p.all_vehicles else [vehicle(context)]
        self.todo = plan_stages(p)
        self.done, self.notes = [], []
        if not self.todo:
            raise ValueError("Nothing is ticked.")
        if p.do_audio:
            output_folder(context.scene)  # fail now, not after minutes of baking

    def _step(self, context):
        """Run the next stage; False when a stage failed."""
        name, func = self.todo.pop(0)
        try:
            func(context, self.cols, self.notes)
        except Exception as exc:  # report which stage broke and keep what worked
            text = f"{name} FAILED: {exc}. Done: {', '.join(self.done) or 'nothing'}. Not run: " \
                   f"{', '.join(n for n, _ in self.todo) or 'nothing'}"
            context.scene.apex_path.report = "\n".join([*self.notes, text])
            self.report({"ERROR"}, text)
            return False
        self.done.append(name)
        return True

    def _finish(self, context, text):
        context.scene.apex_path.report = "\n".join([*self.notes, text])
        context.scene.frame_set(context.scene.apex.start)
        self.report({"INFO"}, text)

    def run(self, context):
        self._start(context)
        while self.todo:
            if not self._step(context):
                return
        self._finish(context, "Baked: " + ", ".join(self.done))

    def invoke(self, context, event):
        try:
            self._start(context)
        except ValueError as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        wm = context.window_manager
        wm.progress_begin(0, len(self.todo))
        self.timer = wm.event_timer_add(0.1, window=context.window)
        wm.modal_handler_add(self)
        context.workspace.status_text_set(f"Baking: {self.todo[0][0]} (Esc stops after the current stage)")
        return {"RUNNING_MODAL"}

    def _end_modal(self, context):
        context.window_manager.event_timer_remove(self.timer)
        context.window_manager.progress_end()
        context.workspace.status_text_set(None)

    def modal(self, context, event):
        if event.type == "ESC":
            self._end_modal(context)
            self._finish(context, f"Stopped. Done: {', '.join(self.done) or 'nothing'}")
            return {"CANCELLED"}
        if event.type != "TIMER":
            return {"PASS_THROUGH"}
        ok = self._step(context)
        context.window_manager.progress_update(len(self.done))
        if not ok or not self.todo:
            self._end_modal(context)
            if ok:
                self._finish(context, "Baked: " + ", ".join(self.done))
                return {"FINISHED"}
            return {"CANCELLED"}
        context.workspace.status_text_set(f"Baking: {self.todo[0][0]} (Esc stops after the current stage)")
        return {"RUNNING_MODAL"}


class APEX_OT_preview_drive(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.preview_drive"
    bl_label = "Preview Drive"
    bl_description = ("Key the car (and seated characters) along the path and play it. No effects or audio; "
                      "uses the same solver as Bake Everything")
    needs = "RIG"

    def run(self, context):
        scene = context.scene
        col = vehicle(context)
        notes = []
        for root in _seated(context, col):
            if root.get("apx_baked"):
                animate.unbake(context, root)
        _stage_motion(context, [col], notes)
        _animate(context, [col])
        scene.frame_start, scene.frame_end = scene.apex.start, scene.apex.end
        scene.frame_set(scene.apex.start)
        scene.apex_path.report = "\n".join(notes)
        if context.screen and not bpy.app.background and not context.screen.is_animation_playing:
            bpy.ops.screen.animation_play()
        self.report({"INFO"}, notes[-1] if notes else "Preview ready")


class APEX_OT_preview_stop(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.preview_stop"
    bl_label = "Stop"

    def run(self, context):
        if context.screen and context.screen.is_animation_playing:
            bpy.ops.screen.animation_cancel(restore_frame=False)
        context.scene.frame_set(context.scene.apex.start)


class APEX_PT_path(Panel, bpy.types.Panel):
    bl_idname = "APEX_PT_path"
    bl_label = "Driving Studio"
    bl_order = 3
    bl_options = set()

    def draw(self, context):
        layout = self.layout
        col = vscene.active_vehicle(context)
        if col is None or vscene.rig_of(col) is None:
            layout.label(text="Import and rig a car in the Garage first.", icon="INFO")
            return
        layout.label(text=vscene.get_data(col).get("display_name", col.name), icon="AUTO")
        s, p = context.scene.apex, context.scene.apex_path
        column = layout.column(align=True)
        column.scale_y = 1.3
        column.operator("apex.path_draw", icon="GREASEPENCIL").extend = False
        curve = s.path
        if curve is not None and curve.type == "CURVE":
            column.operator("apex.path_draw", text="Continue Path", icon="ADD").extend = True
        else:
            layout.label(text="1. Draw   2. Preview Drive   3. Bake", icon="INFO")
        if _moved(col, curve):
            box = layout.box()
            box.label(text="The car was moved off its path.", icon="ERROR")
            box.label(text="Draw to start from here, or Preview to put it back.")
        layout.prop(s, "path")
        curve = s.path
        row = layout.row(align=True)
        row.operator("apex.path_edit", icon="EDITMODE_HLT")
        row.operator("apex.path_reverse", icon="ARROW_LEFTRIGHT")
        if curve is not None and curve.type == "CURVE":
            box = layout.box()
            box.label(text="Click a button, then click on the path:")
            grid = box.grid_flow(columns=2, align=True)
            for kind, (name, icon) in NAMES.items():
                grid.operator("apex.path_mark", text=name, icon=icon).kind = kind
            for e in path_tools.events_of(curve):
                row = box.row(align=True)
                where = f"{e['at']:.0%}-{e['end']:.0%}" if e["type"] in pathplan.ZONES else f"{e['at']:.0%}"
                row.operator("apex.path_event_edit", text=f"{path_tools.label(e)}   {where}",
                             icon=NAMES[e["type"]][1]).ident = e["id"]
                row.operator("apex.path_event_delete", text="", icon="X").ident = e["id"]
        column = layout.column(align=True)
        column.prop(p, "cruise")
        row = column.row(align=True)
        row.prop(p, "standing_start")
        row.prop(p, "closed")
        if world_build.root_collection(context.scene) is not None:
            row = layout.row(align=True)
            row.prop(p, "snap_drawn")
            row.operator("apex.road_snap", text="Snap Now", icon="SNAP_ON")
        row = layout.row(align=True)
        row.operator("apex.preview_drive", icon="PLAY")
        row.operator("apex.preview_stop", text="", icon="PAUSE")
        column = layout.column()
        column.scale_y = 1.5
        column.operator("apex.bake_everything", icon="REC")
        if p.report:
            box = layout.box()
            for line in p.report.split("\n")[-8:]:
                box.label(text=line)


class APEX_PT_path_options(Panel, bpy.types.Panel):
    bl_idname = "APEX_PT_path_options"
    bl_label = "Bake Options"
    bl_parent_id = "APEX_PT_path"

    def draw(self, context):
        layout = self.layout
        s, p = context.scene.apex, context.scene.apex_path
        for name in ("do_motion", "do_interior", "do_driver", "do_vfx"):
            layout.prop(p, name)
        row = layout.row()
        row.enabled = p.do_vfx
        row.prop(p, "vfx_smoke")
        row.prop(p, "vfx_flames")
        layout.prop(p, "do_audio")
        layout.prop(p, "all_vehicles")
        column = layout.column(align=True)
        column.prop(s, "start")
        column.prop(s, "end", text="End (without path)")
        column.prop(p, "acceleration")
        column.prop(p, "deceleration")
        layout.prop(s, "ground")


CLASSES = (ApexPath, APEX_OT_path_draw, APEX_OT_path_edit, APEX_OT_path_reverse, APEX_OT_path_mark,
           APEX_OT_path_event_add,
           APEX_OT_path_event_edit, APEX_OT_path_event_delete, APEX_OT_bake_everything, APEX_OT_preview_drive,
           APEX_OT_preview_stop, APEX_PT_path, APEX_PT_path_options)
