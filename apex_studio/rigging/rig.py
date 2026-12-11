# SPDX-License-Identifier: GPL-3.0-or-later
"""Automatic vehicle rig.

Hierarchy (all mechanism bones have world-aligned axes unless noted)::

    CTRL_Master                      move/animate the whole car
      CTRL_Drift                     yaw against the direction of travel
        CTRL_Body > MCH_Body         sprung mass (ride height, pitch, roll)
          CTRL_<movable> > MCH_<movable>   bone Y = hinge axis
          CTRL_Steering, MCH_SteeringWheel
        CTRL_Suspension_<w>          wheel travel
          MCH_Steer_<w>              hub and caliper
            CTRL_Wheel_<w> > MCH_Spin_<w>  tyre, rim, disc

Rotation about +X rolls a wheel forward, rotation about +Z steers left.
Drivers only use Blender's "simple expressions", so no script auto-run is
needed and scrubbing to any frame is exact.
"""
import math

import bpy
from mathutils import Matrix, Vector

from ..core import scene as vscene
from ..core.vehicle import WHEEL_KEYS
from . import channels, interior, lights, widgets

SUSPENSION_TRAVEL = 0.12
SLIDER = 0.3


class RigError(Exception):
    pass


def check(col):
    """Return (errors, warnings) describing whether the vehicle can be rigged."""
    data = vscene.get_data(col)
    wheels = data.get("wheels", {})
    errors, warnings = [], []
    missing = [k for k in WHEEL_KEYS if k not in wheels]
    if missing:
        errors.append(f"No wheel position for {', '.join(missing)}. Select that wheel's meshes and use "
                      "Assign Wheel in the Rig panel.")
        return errors, warnings
    for key in WHEEL_KEYS:
        w = wheels[key]
        meshes = vscene.objects(col, wheel=key)
        if not any(o.get("apx_role") in ("tyre", "rim") for o in meshes):
            errors.append(f"Wheel {key} has no tyre or rim mesh assigned (use Assign Wheel).")
        if not 0.15 <= w["radius"] <= 0.8:
            warnings.append(f"Wheel {key} radius {w['radius']:.2f} m looks implausible.")
        if w.get("confidence", 1.0) < 0.7:
            warnings.append(f"Wheel {key} detection confidence is {w.get('confidence', 0):.0%}; please check it.")
    c = {k: Vector(wheels[k]["center"]) for k in WHEEL_KEYS}
    for left, right in (("FL", "FR"), ("RL", "RR")):
        if c[left].x <= c[right].x:
            errors.append(f"{left} must be on the car's left (+X) of {right}; wheel assignments look swapped.")
        if abs(c[left].y - c[right].y) > 0.1 or abs(c[left].z - c[right].z) > 0.1:
            warnings.append(f"{left}/{right} are not symmetric.")
    if (c["RL"].y + c["RR"].y) - (c["FL"].y + c["FR"].y) < 2.0:
        errors.append("Front wheels must be ahead (-Y) of the rear wheels; check wheel assignments or orientation.")
    return errors, warnings


def geometry(data):
    w = data["wheels"]
    front_y = (w["FL"]["center"][1] + w["FR"]["center"][1]) / 2
    rear_y = (w["RL"]["center"][1] + w["RR"]["center"][1]) / 2
    return {
        "wheelbase": rear_y - front_y,
        "front_y": front_y,
        "rear_y": rear_y,
        "track_front": w["FL"]["center"][0] - w["FR"]["center"][0],
        "track_rear": w["RL"]["center"][0] - w["RR"]["center"][0],
        "axle_height": sum(w[k]["center"][2] for k in WHEEL_KEYS) / 4,
    }


PATH_SETTINGS = ("name", "target", "use_curve_follow", "use_fixed_location", "use_curve_radius", "forward_axis",
                 "up_axis", "offset", "offset_factor", "influence")


def _unapply(context, col):
    """Apply Transforms on the rig moves its bones, while everything the add-on
    measured stays where it was. Put that transform back on the object; nothing
    moves on screen."""
    rig = vscene.rig_of(col)
    applied = rig.data.bones["CTRL_Master"].matrix_local.copy()  # identity at rest
    if all(abs(applied[i][j] - (i == j)) < 1e-4 for i in range(4) for j in range(4)):
        return False
    back = applied.inverted()
    followers = [o for o in col.all_objects if o.parent == rig and o.parent_type == "OBJECT"]
    context.view_layer.update()
    world = rig.matrix_world @ applied
    rig.data.transform(back)
    for obj in followers:
        obj.matrix_parent_inverse = back @ obj.matrix_parent_inverse
    rig.matrix_world = world
    rig.data.update_tag()
    context.view_layer.update()
    return True


def offset_of(context, col):
    """How far the car's meshes were moved or turned away from where they were
    imported (a matrix), or None. Read from the four wheels, so it also works
    after Apply Transforms."""
    from ..driver_studio import cabin

    wheels = vscene.get_data(col).get("wheels", {})
    if any(k not in wheels for k in WHEEL_KEYS):
        return None
    rig = vscene.rig_of(col)
    context.view_layer.update()
    now, then = {}, {}
    for key in WHEEL_KEYS:
        points = []
        for obj in vscene.objects(col, wheel=key):
            if obj.get("apx_role") not in ("tyre", "rim"):
                continue
            matrix = cabin._rest_matrix(rig, obj) if rig else obj.matrix_world
            points.extend(matrix @ Vector(corner) for corner in obj.bound_box)
        if not points:
            return None
        now[key] = Vector([(min(p[i] for p in points) + max(p[i] for p in points)) / 2 for i in range(3)])
        then[key] = Vector(wheels[key]["center"])

    def frame(c):
        forward = (c["FL"] + c["FR"] - c["RL"] - c["RR"]).normalized()
        left = c["FL"] + c["RL"] - c["FR"] - c["RR"]
        left = (left - forward * left.dot(forward)).normalized()
        return Matrix((left, forward, left.cross(forward))).transposed(), sum(c.values(), Vector()) / 4

    (turned, centre), (rest, home) = frame(now), frame(then)
    turn = turned @ rest.transposed()
    shift = centre - turn @ home
    if shift.length < 0.3 and turn.to_quaternion().angle < math.radians(4):
        return None  # as imported, within the accuracy of the wheel centres
    offset = Matrix.Translation(shift) @ turn.to_4x4()
    if any((offset @ then[k] - now[k]).length > 0.2 for k in WHEEL_KEYS):
        return None  # the wheels did not move as one car
    return offset


def settle(context, col):
    """Bring a car that was moved around back into agreement with its data,
    without moving anything on screen. Call before measuring it."""
    if vscene.rig_of(col) is None:
        return
    _unapply(context, col)
    if offset_of(context, col) is not None:
        build(col, context)  # the meshes were moved without the rig


def remove(col):
    """Delete the rig and its drivers, leaving meshes where they were at rest."""
    rig = vscene.rig_of(col)
    if rig is None:
        return None
    _unapply(bpy.context, col)
    place = rig.matrix_world.copy()
    action = rig.animation_data.action if rig.animation_data else None
    slot = rig.animation_data.action_slot if action else None
    saved = {k: rig[k] for k in channels.CHANNELS if k in rig}
    # the car's binding to its driving path lives on a bone that is about to go
    paths = [{name: getattr(con, name) for name in PATH_SETTINGS}
             for con in rig.pose.bones["CTRL_Master"].constraints if con.type == "FOLLOW_PATH"
             ] if "CTRL_Master" in rig.pose.bones else []
    if any(o.get("apx_anchor") for o in col.all_objects):
        col["apx_anchors"] = 1
        interior.remove_anchors(col)
    for obj in list(col.all_objects):
        if obj.parent == rig:
            obj.parent = None
            obj.parent_type = "OBJECT"
            obj.matrix_parent_inverse = Matrix()
        if obj.type == "MESH":
            interior.unskin(obj)
            for path in ('["apx_lit"]', '["apx_heat"]'):
                obj.driver_remove(path)
    if action:
        action.use_fake_user = True
    vscene.remove_object(rig)
    return action, slot, saved, paths, place


def _driver(owner, path, expression, rig, props=(), bones=(), index=-1):
    """Scripted driver. props: (var, rig property); bones: (var, bone, ROT_Y|LOC_Z...)."""
    fcurve = owner.driver_add(path, index) if index >= 0 else owner.driver_add(path)
    drv = fcurve.driver
    drv.type = "SCRIPTED"
    for var_name, prop in props:
        var = drv.variables.new()
        var.name, var.type = var_name, "SINGLE_PROP"
        target = var.targets[0]
        target.id_type = "OBJECT"
        target.id = rig
        target.data_path = f'["{prop}"]'
    for var_name, bone, channel in bones:
        var = drv.variables.new()
        var.name, var.type = var_name, "TRANSFORMS"
        target = var.targets[0]
        target.id = rig
        target.bone_target = bone
        target.transform_type = channel
        target.transform_space = "LOCAL_SPACE"
        target.rotation_mode = "AUTO"
    drv.expression = expression
    return fcurve


class _Builder:
    def __init__(self, col, context):
        self.col = col
        self.context = context
        self.data = vscene.get_data(col)
        self.vid = col["apx_id"]
        self.geo = geometry(self.data)
        self.specs = []  # (name, head, tail, parent, widget, size, color, hidden)
        self.movables = []
        self.interior = {}  # movable key -> bone its meshes follow

    def bone(self, name, head, parent="", widget="", size=1.0, color="DEFAULT", axis=None, length=0.15):
        head = Vector(head)
        direction = Vector(axis).normalized() if axis is not None else Vector((0, 1, 0))
        self.specs.append((name, head, head + direction * length, parent, widget, size, color,
                           name.startswith("MCH")))

    def layout(self):
        data, geo = self.data, self.geo
        wheels = data["wheels"]
        lo, hi = data["bounds"]
        length, width = hi[1] - lo[1], hi[0] - lo[0]
        mid_y = (geo["front_y"] + geo["rear_y"]) / 2
        axle = geo["axle_height"]

        self.bone("CTRL_Master", (0, 0, 0), "", "master", (width * 0.75, length * 0.62), "THEME09")
        self.bone("CTRL_Drift", (0, mid_y, 0.02), "CTRL_Master", "yaw", (width * 0.62, length * 0.55), "THEME03")
        self.bone("CTRL_Body", (0, mid_y, hi[2] + 0.15), "CTRL_Drift", "box", (width * 0.4, length * 0.25), "THEME04")
        self.bone("MCH_Body", (0, mid_y, axle), "CTRL_Body")
        for key in WHEEL_KEYS:
            w = wheels[key]
            c = Vector(w["center"])
            side = 1 if key[1] == "L" else -1
            color = "THEME01" if side > 0 else "THEME04"
            self.bone(f"CTRL_Suspension_{key}", c + Vector((side * (w["width"] / 2 + 0.18), 0, 0)),
                      "CTRL_Drift", "updown", (0.12, 0.12), color)
            self.bone(f"MCH_Steer_{key}", c, f"CTRL_Suspension_{key}")
            self.bone(f"CTRL_Wheel_{key}", c + Vector((side * (w["width"] / 2 + 0.03), 0, 0)),
                      f"MCH_Steer_{key}", "wheel", (w["radius"] * 1.08,) * 2, color)
            self.bone(f"MCH_Spin_{key}", c, f"CTRL_Wheel_{key}")
        front = Vector((0, geo["front_y"] - 0.9, axle))
        self.bone("CTRL_Steering", front, "CTRL_Drift", "steer", (0.28, 0.28), "THEME06")

        top = hi[2] + 0.45
        for i, (name, color) in enumerate((("CTRL_Speed", "THEME07"), ("CTRL_Throttle", "THEME03"),
                                           ("CTRL_Braking", "THEME01"), ("CTRL_Handbrake", "THEME09"))):
            self.bone(name, (width * 0.5 + 0.25, mid_y - 0.3 + i * 0.2, top - 0.4), "CTRL_Drift",
                      "slider", (0.07, 0.07), color)
        self.bone("CTRL_Lights", (0, geo["front_y"] - 0.7, hi[2]), "CTRL_Body", "lamp", (0.12, 0.12), "THEME09")

        for key, part in data.get("movables", {}).items():
            if not vscene.objects(self.col, movable=key) or interior.handles(key, part):
                continue
            if key == "steering_wheel":
                axis = Vector(part["axis"])
                if axis.y < 0:  # point towards the driver so + turns left
                    axis.negate()
                self.bone("MCH_SteeringWheel", part["pivot"], "MCH_Body", axis=axis)
                continue
            name = "_".join(p if p.isupper() else p.capitalize() for p in key.split("_"))
            self.bone(f"CTRL_{name}", part["pivot"], "MCH_Body", "hinge", (0.18, 0.18), "THEME06",
                      axis=part["axis"], length=0.25)
            self.bone(f"MCH_{name}", part["pivot"], f"CTRL_{name}", axis=part["axis"], length=0.2)
            self.movables.append((key, name, part))
        interior.layout(self)

    def armature(self):
        arm_data = bpy.data.armatures.new(f"APX_Rig.{self.vid}")
        rig = bpy.data.objects.new(f"APX_Rig.{self.vid}", arm_data)
        rig["apx_rig"] = self.vid
        rig["apx_id"] = self.vid
        vscene.child_collection(self.col, "Rig", self.vid).objects.link(rig)
        rig.show_in_front = True
        view = self.context.view_layer
        previous = view.objects.active
        if previous is not None and previous.mode != "OBJECT":
            bpy.ops.object.mode_set(mode="OBJECT")
        view.objects.active = rig
        bpy.ops.object.mode_set(mode="EDIT")
        for name, head, tail, parent, *_ in self.specs:
            eb = arm_data.edit_bones.new(name)
            eb.head, eb.tail = head, tail
            eb.roll = 0.0
            if parent:
                eb.parent = arm_data.edit_bones[parent]
        bpy.ops.object.mode_set(mode="OBJECT")
        view.objects.active = previous

        controls = arm_data.collections.new("Controls")
        mechanism = arm_data.collections.new("Mechanism")
        mechanism.is_visible = False
        shapes = widgets.Library(self.context.scene)
        for name, _head, _tail, _parent, widget, size, color, hidden in self.specs:
            bone = arm_data.bones[name]
            pb = rig.pose.bones[name]
            (mechanism if hidden else controls).assign(bone)
            pb.rotation_mode = "XYZ"
            if hidden:
                continue
            bone.color.palette = color
            pb.color.palette = color
            if widget:
                shapes.assign(pb, widget, size)
        for name in channels.CHANNELS:
            channels.ensure(rig, name)
        return rig

    def constrain(self, rig):
        def lock(name, loc=(True,) * 3, rot=(True,) * 3, scale=True):
            pb = rig.pose.bones[name]
            pb.lock_location = loc
            pb.lock_rotation = rot
            pb.lock_scale = (scale,) * 3

        def limit(name, axis, lo, hi):
            con = rig.pose.bones[name].constraints.new("LIMIT_LOCATION")
            con.name = "APX_Limit"
            con.owner_space = "LOCAL"
            con.use_transform_limit = True
            for a in "xyz":
                setattr(con, f"use_min_{a}", True)
                setattr(con, f"use_max_{a}", True)
            setattr(con, f"min_{axis}", lo)
            setattr(con, f"max_{axis}", hi)

        lock("CTRL_Master", loc=(False,) * 3, rot=(False,) * 3, scale=False)
        lock("CTRL_Drift", loc=(False, False, True), rot=(True, True, False))
        lock("CTRL_Body", loc=(False,) * 3, rot=(False,) * 3)
        for key in WHEEL_KEYS:
            lock(f"CTRL_Suspension_{key}", loc=(True, True, False))
            limit(f"CTRL_Suspension_{key}", "z", -SUSPENSION_TRAVEL, SUSPENSION_TRAVEL)
            lock(f"CTRL_Wheel_{key}", loc=(False,) * 3, rot=(False,) * 3)
        lock("CTRL_Steering", rot=(True, True, False))
        for name in ("CTRL_Speed", "CTRL_Throttle", "CTRL_Braking", "CTRL_Handbrake"):
            lock(name, loc=(True, True, False))
            limit(name, "z", 0.0, SLIDER)
        lock("CTRL_Lights")
        for _key, name, _part in self.movables:
            lock(f"CTRL_{name}", rot=(True, False, True))
        interior.constrain(self, rig, lock, limit)

    def drive(self, rig):
        data, geo = self.data, self.geo
        max_steer = data.get("max_steer") or 0.6
        wheelbase = geo["wheelbase"]
        bones = rig.pose.bones
        steer_vars = dict(props=[("s", "steering"), ("a", "steering_auto")],
                          bones=[("c", "CTRL_Steering", "ROT_Z")])
        steer = f"clamp((s+a)*{max_steer:.4f}+c,{-max_steer:.4f},{max_steer:.4f})"

        _driver(bones["MCH_Body"], "location", "h", rig, props=[("h", "ride_height")], index=2)
        _driver(bones["MCH_Body"], "rotation_euler", "-(p+a)", rig,
                props=[("p", "pitch"), ("a", "pitch_auto")], index=0)
        _driver(bones["MCH_Body"], "rotation_euler", "-(r+a)", rig, props=[("r", "roll"), ("a", "roll_auto")], index=1)

        for key in WHEEL_KEYS:
            spin = "wheel_spin" if key[0] == "R" else "wheel_spin_front"
            _driver(bones[f"MCH_Spin_{key}"], "rotation_euler", f"(d+s)/r{key}", rig,
                    props=[("d", f"dist_{key}"), ("s", spin), (f"r{key}", f"radius_{key}")], index=0)
            _driver(bones[f"MCH_Steer_{key}"], "location", "u", rig, props=[("u", f"susp_{key}")], index=2)
            if key[0] == "F":
                side = 1 if key[1] == "L" else -1
                half = side * geo["track_front"] / 2
                expr = f"atan({wheelbase:.4f}*tan({steer})/({wheelbase:.4f}-({half:.4f})*tan({steer})))"
                _driver(bones[f"MCH_Steer_{key}"], "rotation_euler", expr, rig, index=2, **steer_vars)
        if "MCH_SteeringWheel" in bones:
            ratio = data.get("steering_ratio") or 14.0
            _driver(bones["MCH_SteeringWheel"], "rotation_euler", f"{steer}*{ratio:.3f}", rig,
                    index=1, **steer_vars)
        for key, name, part in self.movables:
            channel = f"open_{key}"
            channels.ensure(rig, channel)
            rig.id_properties_ui(channel).update(min=0.0, max=1.0, soft_min=0.0, soft_max=1.0, subtype="FACTOR",
                                                 description=f"Open the {key.replace('_', ' ')}")
            _driver(bones[f"MCH_{name}"], "rotation_euler", f"o*{part['open_angle']:.4f}", rig,
                    props=[("o", channel)], index=1)
        interior.drive(self, rig, _driver)

    def drift_bone(self, rig):
        """The drift channel adds to whatever the artist does with CTRL_Drift."""
        # CTRL_Drift stays free for the animator; the channel drives a hidden child
        bones = rig.pose.bones
        _driver(bones["MCH_Drift"], "rotation_euler", "d", rig, props=[("d", "drift_angle")], index=2)

    def attach(self, rig):
        def target(obj):
            role, wheel, movable = obj.get("apx_role"), obj.get("apx_wheel"), obj.get("apx_movable")
            if wheel in WHEEL_KEYS:
                return f"MCH_Spin_{wheel}" if role in ("tyre", "rim", "disc") else f"MCH_Steer_{wheel}"
            if movable == "steering_wheel" and "MCH_SteeringWheel" in rig.data.bones:
                return "MCH_SteeringWheel"
            if movable in self.interior:
                return self.interior[movable]
            for key, name, _ in self.movables:
                if movable == key:
                    return f"MCH_{name}"
            return "MCH_Body"

        for obj in vscene.objects(self.col):
            bone = rig.data.bones[target(obj)]
            world = obj.matrix_basis.copy() if obj.parent is None else obj.matrix_world.copy()
            if "apx_part" in obj.vertex_groups and obj.get("apx_movable") in self.interior:
                interior.skin(rig, obj, bone.name, world)
                continue
            obj.parent = rig
            obj.parent_type = "BONE"
            obj.parent_bone = bone.name
            rest = rig.matrix_world @ bone.matrix_local @ Matrix.Translation((0, bone.length, 0))
            obj.matrix_parent_inverse = rest.inverted()
            obj.matrix_basis = world

    def lamps(self, rig):
        """Drive each lamp mesh's emission from the light channels."""
        fps = self.context.scene.render.fps / self.context.scene.render.fps_base
        lights.drive_lamps(self.col, rig, fps)


def build(col, context, previous=None):
    """Create (or recreate) the rig of a vehicle. Returns (rig, warnings).
    `previous` is the result of an earlier `remove` whose animation to restore."""
    errors, warnings = check(col)
    if errors:
        raise RigError("\n".join(errors))
    previous = remove(col) or previous
    place = previous[4] if previous else Matrix()
    moved = offset_of(context, col)
    if moved is not None:  # rig the meshes where the data expects them, then put the car back
        back = moved.inverted()
        for obj in vscene.objects(col):
            if obj.parent is None:
                obj.matrix_basis = back @ obj.matrix_basis
        context.view_layer.update()
        place = place @ moved
    builder = _Builder(col, context)
    builder.layout()
    # hidden bone carrying the drift channel, between CTRL_Drift and everything under it
    specs = []
    for spec in builder.specs:
        name, head, tail, parent, *rest = spec
        if parent == "CTRL_Drift":
            parent = "MCH_Drift"
        specs.append((name, head, tail, parent, *rest))
        if name == "CTRL_Drift":
            specs.append(("MCH_Drift", head.copy(), tail.copy(), "CTRL_Drift", "", 1.0, "DEFAULT", True))
    builder.specs = specs
    rig = builder.armature()
    for key in WHEEL_KEYS:
        radius = builder.data["wheels"][key]["radius"]
        channels.ensure(rig, f"radius_{key}", radius)
        rig[f"radius_{key}"] = float(radius)
        rig.id_properties_ui(f"radius_{key}").update(min=0.05, max=2.0, soft_min=0.15, soft_max=0.8,
                                                     subtype="DISTANCE", description=f"Rolling radius of {key}")
    if previous:
        action, slot, saved, paths, _place = previous
        for settings in paths:
            con = rig.pose.bones["CTRL_Master"].constraints.new("FOLLOW_PATH")
            for name, value in settings.items():
                setattr(con, name, value)
        for name, value in saved.items():
            rig[name] = value
        if action:
            rig.animation_data_create().action = action
            if slot is not None:
                rig.animation_data.action_slot = slot
            action.use_fake_user = False
    builder.constrain(rig)
    builder.drive(rig)
    builder.drift_bone(rig)
    context.view_layer.update()
    builder.attach(rig)
    builder.lamps(rig)
    rig.update_tag()
    data = vscene.get_data(col)
    data["rig"] = {**builder.geo, "warnings": warnings}
    vscene.set_data(col, data)
    if col.get("apx_anchors") and vscene.get_data(col).get("anchors"):
        interior.create_anchors(col, context)
    from ..driver_studio import binding

    binding.reattach(context, col)
    rig.matrix_world = place
    context.view_layer.update()
    return rig, warnings

def slider_value(rig, name):
    return rig.pose.bones[name].location.z / SLIDER if name in rig.pose.bones else 0.0


def steer_angle_for_curvature(curvature, wheelbase, max_steer):
    """Bicycle-model steering angle (rad) for a path curvature (1/m)."""
    return max(-max_steer, min(max_steer, math.atan(curvature * wheelbase)))
