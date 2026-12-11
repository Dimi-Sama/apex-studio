# SPDX-License-Identifier: GPL-3.0-or-later
"""Seat a character in a car with removable constraints on helper objects.

Helpers are empties parented to the car's bones, so they follow the car, its
steering wheel, lever and pedals without any script. The character keeps its
data, weights, materials and actions; releasing removes what was added.
"""
import json
import math
import re

import bpy
import numpy as np
from mathutils import Euler, Matrix, Quaternion, Vector

from ..core import scene as vscene
from ..rigging import rig as rigging
from . import cabin, character, solver
from . import mapping as maps

PREFIX = "APX_DRV"
WEIGHTS = ("w_knob", "w_handbrake", "w_brake", "w_clutch", "w_reach")
STEER = ("turn_L", "turn_R", "lift_L", "lift_R", "keyed_wheel")
MOTION = ("lean_roll", "lean_pitch", "look_yaw", "look_pitch")
INFLUENCES = ("inf_hand_L", "inf_hand_R", "inf_foot_L", "inf_foot_R", "inf_torso", "inf_head")
FINGERS = ("f_index", "f_middle", "f_ring", "f_pinky")
DEFAULTS = {"recline": 20.0, "grip_angle": 82.0, "steer_limit": 58.0, "seat_forward": 0.0, "seat_height": 0.0,
            "seat_side": 0.0, "adjust_seat": True, "hands": "WHEEL", "gaze": 0.0, "gaze_out": 0.0, "gaze_in": 0.0,
            "head_tilt": 0.0,
            "steering_style": "REGRIP", "grip_offset_L": 0.0, "grip_offset_R": 0.0, "wrist_roll": 0.0,
            "shift_reach": 0.3, "shift_hold": 0.12, "shift_return": 0.35, "arc_height": 0.05,
            "toes_up": 32.0, "grip_fingers": True, "curl": 1.0, "shift_hand": "AUTO", "lean_gain": 1.0}


def bindings(scene):
    return [o for o in scene.objects if o.get("apx_binding")]


def binding_of(arm, scene):
    return next((o for o in bindings(scene) if o.get("apx_char") == arm), None)


def info(root):
    return json.loads(root["apx_binding"])


def _collection(context, bid):
    parent = bpy.data.collections.get("APX_Drivers")
    if parent is None:
        parent = bpy.data.collections.new("APX_Drivers")
    if parent.name not in context.scene.collection.children:
        context.scene.collection.children.link(parent)
    col = bpy.data.collections.new(f"APX_Driver.{bid}")
    parent.children.link(col)
    return col


class _Helpers:
    def __init__(self, col, rig, bid):
        self.col, self.rig, self.bid, self.made = col, rig, bid, {}

    def empty(self, name, location=(0, 0, 0), rotation=None, bone="MCH_Body", parent=None, size=0.03,
              shape="PLAIN_AXES"):
        obj = bpy.data.objects.new(f"{PREFIX}_{name}.{self.bid}", None)
        obj.empty_display_size, obj.empty_display_type = size, shape
        obj["apx_helper"] = name
        self.col.objects.link(obj)
        matrix = Matrix.LocRotScale(Vector(location), None if rotation is None else rotation.to_quaternion(), None)
        if parent is not None:
            obj.parent = parent
        else:
            bone = bone if bone in self.rig.data.bones else "MCH_Body"
            attach(obj, self.rig, bone)
        obj.location, obj.rotation_euler = matrix.to_translation(), matrix.to_euler()
        self.made[name] = obj
        return obj


ADJUSTABLE = ("grip_", "elbow_", "knee_", "rest_foot_", "press_foot_", "knob_", "handbrake_", "lap_", "sill_",
              "reach_")


def car_key(col):
    """Name of the car model, the same for every import of it."""
    return re.sub(r"\.\d+$", "", col.name)


def _local(values):
    return Matrix.LocRotScale(Vector(values[:3]), Euler(values[3:]), None)


def save_corrections(context, root):
    """Remember how the artist moved the anchors, for this character in this car."""
    arm, data = root["apx_char"], info(root)
    col = vscene.collection_of(data["vehicle"], context.scene)
    moved = {}
    for name, obj in helpers_of(root).items():
        if "apx_base" not in obj:
            continue
        delta = _local(list(obj["apx_base"])).inverted() @ _local([*obj.location, *obj.rotation_euler])
        if delta.translation.length > 1e-4 or delta.to_quaternion().angle > 1e-3:
            moved[name] = [*delta.translation, *delta.to_euler()]
    store = json.loads(arm.data.get("apx_corrections", "{}"))
    key = f"{car_key(col)}:{data['seat']}"
    if moved:
        store[key] = moved
    else:
        store.pop(key, None)
    arm.data["apx_corrections"] = json.dumps(store)
    return len(moved)


def apply_corrections(arm, col, helpers, seat=None):
    root = helpers.get("root")
    seat = seat or (info(root)["seat"] if root else "DRIVER")
    saved = json.loads(arm.data.get("apx_corrections", "{}")).get(f"{car_key(col)}:{seat}", {})
    for name, values in saved.items():
        obj = helpers.get(name)
        if obj is None or "apx_base" not in obj:
            continue
        matrix = _local(list(obj["apx_base"])) @ _local(values)
        obj.location, obj.rotation_euler = matrix.to_translation(), matrix.to_euler()
    return len(saved)


def forget_corrections(context, root):
    """Put every anchor back where the automatic seating put it."""
    for obj in helpers_of(root).values():
        if "apx_base" in obj:
            values = list(obj["apx_base"])
            obj.location, obj.rotation_euler = values[:3], values[3:]
    return save_corrections(context, root)


def add_reach(context, root, side="R"):
    """Give one hand an extra target (a switch, the start button): an empty the
    artist places, reached by keying `w_reach`."""
    helpers = helpers_of(root)
    if f"reach_{side}" in helpers:
        return helpers[f"reach_{side}"]
    end = helpers.get(f"hand_{side}")
    if end is None:
        raise ValueError("This character has no hand targets.")
    col = vscene.collection_of(info(root)["vehicle"], context.scene)
    rig = vscene.rig_of(col)
    context.view_layer.update()
    maker = _Helpers(root.users_collection[0], rig, info(root)["id"])
    world = end.matrix_world.copy()
    car = rig.matrix_world @ rig.pose.bones["MCH_Body"].matrix @ rig.data.bones["MCH_Body"].matrix_local.inverted()
    local = car.inverted() @ world
    point = local.translation + Vector((-0.2 if side == "L" else 0.2, -0.12, -0.05))
    target = maker.empty(f"reach_{side}", point, local.to_3x3().normalized(), size=0.05, shape="SPHERE")
    con = end.constraints.new("COPY_TRANSFORMS")
    con.name, con.target = f"{PREFIX}_reach", target
    drive(con, "influence", "w", root, [("w", "w_reach")])
    return target


def attach(obj, rig, bone):
    """Parent to a car bone so that local coordinates are car space at rest."""
    rest = rig.data.bones[bone]
    obj.parent, obj.parent_type, obj.parent_bone = rig, "BONE", bone
    frame = rest.matrix_local.copy()
    frame.translation = rest.matrix_local.translation + rest.vector
    obj.matrix_parent_inverse = frame.inverted()
    obj["apx_bone"] = bone


def _variables(driver, root, names):
    for variable, prop in names:
        item = driver.variables.new()
        item.name, item.type = variable, "SINGLE_PROP"
        target = item.targets[0]
        target.id, target.data_path = root, f'["{prop}"]'


def drive(owner, path, expression, root, names, index=-1):
    curve = owner.driver_add(path) if index < 0 else owner.driver_add(path, index)
    curve.driver.type = "SCRIPTED"
    curve.driver.expression = expression
    _variables(curve.driver, root, names)
    return curve


def _constraint(owner, kind, target, root, expression, names, name):
    con = owner.constraints.new(kind)
    con.name, con.target = f"{PREFIX}_{name}", target
    drive(con, "influence", expression, root, names)
    return con


def _blend(helpers, root, name, layers):
    """An empty that is at the first layer, then moves to the others by weight."""
    end = helpers.empty(name, size=0.05, shape="CUBE")
    end.parent = None
    end.location = end.rotation_euler = (0, 0, 0)
    for i, (target, weight) in enumerate(layers):
        con = end.constraints.new("COPY_TRANSFORMS")
        con.name, con.target = f"{PREFIX}_{i}", target
        if weight:
            drive(con, "influence", "w", root, [("w", weight)])
    return end


def _custom(root, name, value, low, high, text):
    root[name] = float(value)
    root.id_properties_ui(name).update(min=low, max=high, description=text)


def _check(context, col, arm, seat, allow_shared):
    rig = vscene.rig_of(col)
    if rig is None:
        raise ValueError("Create the car's rig first.")
    if arm is None or arm.type != "ARMATURE" or arm.get("apx_rig"):
        raise ValueError("Pick a character armature.")
    if binding_of(arm, context.scene) is not None:
        raise ValueError(f"{arm.name} already sits in a car: release it first.")
    for other in bindings(context.scene):
        data = info(other)
        if data["vehicle"] == col["apx_id"] and data["seat"] == seat and not allow_shared:
            raise ValueError("That seat is taken.")
    if arm.parent is not None or arm.constraints:
        raise ValueError("The character object already has a parent or constraints; clear them first.")
    return rig


def _limb_chain(arm, mapping, end):
    side = end[-1]
    names = ("upper_arm", "forearm") if end.startswith("hand") else ("thigh", "shin")
    return [mapping.roles[f"{n}_{side}"] for n in names]


def assign(context, col, arm, seat="DRIVER", options=None, allow_shared=False, use_corrections=True):
    """Seat `arm`. Returns the binding object; raises ValueError with the reason."""
    _check(context, col, arm, seat, allow_shared)
    rigging.settle(context, col)  # the car may have been moved since it was rigged
    rig = vscene.rig_of(col)
    opts = {**DEFAULTS, **(options or {})}
    mapping = character.mapping_of(arm)
    body = character.measure(arm, mapping)
    context.view_layer.update()
    for end in ("hand_L", "hand_R", "foot_L", "foot_R"):
        if mapping.family != "RIGIFY":
            for bone in _limb_chain(arm, mapping, end):
                if any(c.type == "IK" and not c.mute for c in arm.pose.bones[bone].constraints):
                    raise ValueError(f"{bone} already has IK. Disable the character's own IK or use its controls.")
    bvh = cabin.tree(col)
    steering = cabin.wheel(col)
    place = cabin.seat(col, seat, bvh, steering)
    driver = seat == "DRIVER"
    controls = cabin.controls(col) if driver else {}
    pedals = cabin.pedals(col, place["floor"], steering) if driver else {}

    bid = vscene.new_id()
    helpers = _Helpers(_collection(context, bid), rig, bid)
    root = helpers.empty("root", size=0.2, shape="ARROWS")
    pelvis = place["point"] + np.array((opts["seat_side"], opts["seat_forward"], opts["seat_height"]))
    recline = math.radians(opts["recline"])
    facing = body["facing"]
    # a wheel out of reach is first held lower on the rim, where it is nearer
    best = None
    for extra in (0.0, 18.0, 34.0):
        tried = {**opts, "grip_angle": min(125.0, opts["grip_angle"] + extra)}
        grips, feet = _targets(tried, body, place, pelvis, steering, pedals, controls)
        wrists = {s: [g["wrist"], *_extremes(tried, g, steering)] for s, g in grips.items()}
        ankles = {s: f["ankle"] for s, f in feet.items()}
        solved = solver.solve(body, wrists, ankles, pelvis, recline,
                              adjust_seat=opts["adjust_seat"], roof=place["roof"])
        missed = any(name.startswith("hand") for name in solved["report"]["unreachable"])
        score = (missed, max(solved["report"]["arm_reach"].values(), default=0.0) if missed else 0.0)
        if best is None or score < best[0]:
            best = (score, tried, grips, feet, solved)
        if not missed or not any(g["kind"] == "wheel" for g in grips.values()):
            break
    _score, used, grips, feet, solved = best
    if used["grip_angle"] != opts["grip_angle"]:
        solved["report"]["grip_angle_used"] = used["grip_angle"]
    opts = used
    pelvis, recline, lean = solved["pelvis"], solved["recline"], solved["lean"]
    if not driver or opts["hands"] != "WHEEL":  # lap targets move with the seat
        grips, feet = _targets(opts, body, place, pelvis, steering, pedals, controls)

    # the armature object follows the root; its own scale is kept
    root.location = Vector(pelvis) - Vector(body["pelvis_mid_local"])
    root.rotation_euler = facing.to_euler()
    originals = {"location": list(arm.location), "bones": {}, "props": {}, "rotations": {}}
    for name in STEER:
        _custom(root, name, 0.0, -3.2, 3.2, "Generated steering hand motion")
    con = arm.constraints.new("CHILD_OF")
    con.name, con.target = f"{PREFIX}_seat", root
    con.inverse_matrix = Matrix.Translation(-arm.location)

    for name in WEIGHTS:
        _custom(root, name, 0.0, 0.0, 1.0, "Generated: how far this limb has moved to its control")
    for name in MOTION:
        _custom(root, name, 0.0, -1.0, 1.0, "Generated body motion (radians)")
    gaze_deg = opts["gaze"] + (opts["gaze_out"] - opts["gaze_in"]) * place["outer"]
    _custom(root, "gaze", math.radians(gaze_deg), -1.6, 1.6, "Look left (+) or right (radians)")
    _custom(root, "head_tilt", math.radians(opts["head_tilt"]), -1.0, 1.0, "Head down (+) or up (radians)")
    for name in INFLUENCES:
        _custom(root, name, 1.0, 0.0, 1.0, "1 = Apex poses this part, 0 = your own animation")

    # upper body
    lean_empty = helpers.empty("lean", pelvis)
    drive(lean_empty, "rotation_euler", "p", root, [("p", "lean_pitch")], 0)
    drive(lean_empty, "rotation_euler", "r", root, [("r", "lean_roll")], 1)
    controls_of = maps.RIGIFY_CONTROLS if mapping.family == "RIGIFY" else mapping.roles

    def torso_target(name, bone, offset, angle):
        rotation = Matrix(solver.recline_matrix(angle).tolist()) @ character.rest_rotation(arm, bone, facing)
        return helpers.empty(name, offset, rotation, parent=lean_empty)

    # the torso leans as one piece about the hips, so the shoulders land where the solver put them
    pelvis_bone = controls_of["pelvis"]
    upright = solver.recline_matrix(recline - lean)
    rotation = Matrix(upright.tolist()) @ character.rest_rotation(arm, pelvis_bone, facing)
    target = helpers.empty("torso", upright @ body["torso"], rotation, parent=lean_empty)
    for kind in ("COPY_LOCATION", "COPY_ROTATION"):
        _constraint(arm.pose.bones[pelvis_bone], kind, target, root, "i", [("i", "inf_torso")], "torso")
    head_bone = controls_of["head"]
    gaze = helpers.empty("gaze", upright @ body["head"], parent=lean_empty, shape="SINGLE_ARROW")
    drive(gaze, "rotation_euler", "g+y", root, [("g", "gaze"), ("y", "look_yaw")], 2)
    drive(gaze, "rotation_euler", "t+p-q*0.6", root, [("t", "head_tilt"), ("p", "look_pitch"),
                                                      ("q", "lean_pitch")], 0)
    head_target = helpers.empty("head", (0, 0, 0), character.rest_rotation(arm, head_bone, facing), parent=gaze)
    _constraint(arm.pose.bones[head_bone], "COPY_ROTATION", head_target, root, "i", [("i", "inf_head")], "head")

    shift = opts["shift_hand"]
    if shift == "AUTO":
        knob = controls.get("knob")
        shift = "R" if (knob[0] if knob is not None else 0.0) < pelvis[0] else "L"
    # how far the torso follows the shifting hand to the knob and handbrake
    shift_lean = {}
    for key in ("knob", "handbrake"):
        if key in controls:
            rest = {k: body[f"{k}_{shift}"] for k in ("wrist", "knuckle", "thumb")}
            wrist = solver.wrist_for(controls[key], rest, (0.0, -1.0, -0.45), (0.0, 0.0, -1.0), depth=0.04,
                                     along=0.65)
            roll, pitch, ratio = solver.lean_to_reach(body, shift, pelvis, recline, lean, wrist, comfort=0.87)
            shift_lean[key] = [round(roll, 3), round(pitch, 3)]
            if ratio > 1.0:
                solved["report"]["unreachable"].append("gear lever" if key == "knob" else "handbrake")
    ends = {}
    for side in "LR":
        ends[f"hand_{side}"] = _hand(helpers, root, arm, body, facing, mapping, side, grips[side], steering,
                                     controls, shift, opts)
        ends[f"foot_{side}"] = _foot(helpers, root, arm, body, facing, mapping, side, feet[side])
    for side in "LR":
        for kind, limb, bone_role in (("elbow", f"hand_{side}", "forearm"), ("knee", f"foot_{side}", "shin")):
            pole = helpers.empty(f"{kind}_{side}", solved["poles"][f"{kind}_{side}"], size=0.04, shape="SPHERE")
            if mapping.family == "RIGIFY":
                control = arm.pose.bones[maps.RIGIFY_CONTROLS[f"{kind}_pole_{side}"]]
                _constraint(control, "COPY_LOCATION", pole, root, "i", [("i", f"inf_{limb}")], kind)
            else:
                _ik(arm, mapping, side, bone_role, ends[limb], pole, root, limb)

    if mapping.family == "RIGIFY":
        _rigify_settings(arm, originals)
    if opts["grip_fingers"]:
        _curl(arm, mapping, body, originals, {s: grips[s]["kind"] for s in "LR"}, opts["curl"])

    virtual = sorted(k for k, p in pedals.items() if p["virtual"])
    data = {"id": bid, "vehicle": col["apx_id"], "seat": seat, "family": mapping.family, "options": opts,
            "shift_hand": shift, "shift_lean": shift_lean, "virtual_pedals": virtual, "controls": sorted(controls),
            "originals": originals,
            "report": {**solved["report"], "recline_deg": round(math.degrees(recline), 1),
                       "lean_deg": round(math.degrees(lean), 1), "seat_confidence": place["confidence"],
                       "seat_note": place["note"], "height_m": round(body["height"], 2)}}
    root["apx_binding"] = json.dumps(data)
    root["apx_char"] = arm
    for name, obj in helpers.made.items():
        if name.startswith(ADJUSTABLE):
            obj["apx_base"] = [*obj.location, *obj.rotation_euler]
    if use_corrections:
        apply_corrections(arm, col, helpers.made)
    arm.update_tag()
    context.view_layer.update()
    return root


def _targets(opts, body, place, pelvis, steering, pedals, controls):
    """Where each hand and foot goes, before the seat is adjusted."""
    driver = place["name"] == "DRIVER"
    outer = "L" if place["outer"] > 0 else "R"
    grips, feet = {}, {}
    mode = opts["hands"] if driver else opts["hands"].replace("WHEEL", "LAP")
    for side in "LR":
        sign = 1 if side == "L" else -1
        rest = {k: body[f"{k}_{side}"] for k in ("wrist", "knuckle", "thumb")}
        on_wheel = driver and (mode == "WHEEL" or (mode == "ONE" and side == outer)
                               or (mode == "SILL" and side != outer))
        on_sill = mode in ("SILL", "SILL_BOTH") and side == outer
        if on_wheel:
            axis = steering["axis"]
            right = solver.unit(np.array((1.0, 0, 0)) - axis * axis[0])
            up = solver.unit(np.cross(axis, right))
            if up[2] < 0:
                up = -up
            angle = math.radians(opts["grip_angle"] + opts[f"grip_offset_{side}"] * sign)
            radial = right * math.sin(angle) * sign + up * math.cos(angle)
            point = steering["centre"] + radial * steering["radius"]
            direction, palm, kind = -axis + up * 0.25, -radial, "wheel"
            roll = math.radians(opts["wrist_roll"]) * sign
            if roll:
                twist = Matrix.Rotation(roll, 3, Vector(solver.unit(direction)))
                palm = np.array(twist @ Vector(palm))
        elif on_sill:
            point = np.array((place["wall"] - place["outer"] * 0.04, pelvis[1] - 0.2, place["cushion"] + 0.36))
            direction, palm, kind = np.array((0, -1.0, -0.1)), np.array((0, 0, -1.0)), "sill"
        else:  # resting on the thigh
            point = pelvis + np.array((0.09 * sign, -0.24, 0.1))
            direction, palm, kind = np.array((-0.15 * sign, -1.0, -0.25)), np.array((0, 0.2, -1.0)), "lap"
        grips[side] = {"point": point, "direction": direction, "palm": palm, "kind": kind,
                       "wrist": solver.wrist_for(point, rest, direction, palm, depth=0.029, along=0.97)
                       if kind == "wheel" else solver.wrist_for(point, rest, direction, palm)}
    for side in "LR":
        sign = 1 if side == "L" else -1
        ankle, ball = body[f"ankle_{side}"], body[f"ball_{side}"]
        spec = {"press": None, "toes": math.radians(opts["toes_up"])}
        if driver and side == "R":
            spec["rest"] = pedals["throttle"]["point"]
            spec["press"] = pedals["brake"]["point"]
            spec["bones"] = ("MCH_Pedal_Throttle", "MCH_Pedal_Brake")
        elif driver:
            clutch = pedals["clutch"]["point"]
            spec["rest"] = clutch + np.array((0.12, 0.02, -0.03))
            spec["press"] = clutch if "clutch" in pedals else None
            spec["bones"] = ("MCH_Body", "MCH_Pedal_Clutch")
        else:
            spec["rest"] = np.array((pelvis[0] + 0.1 * sign, pelvis[1] - 0.52, place["floor"] + 0.04))
            spec["bones"] = ("MCH_Body", "MCH_Body")
            spec["toes"] = math.radians(18.0)
        spec["ankle"] = solver.ankle_for(spec["rest"], ankle, ball, spec["toes"])
        feet[side] = spec
    return grips, feet


def _extremes(opts, grip, steering):
    """Other places this wrist will have to go: the wheel turned both ways."""
    out = []
    if grip["kind"] == "wheel":
        axis, pivot = Vector(steering["axis"]), Vector(steering["pivot"])
        for sign in (-1, 1):
            turn = Matrix.Rotation(math.radians(opts["steer_limit"]) * sign, 3, axis)
            out.append(np.array(pivot + turn @ (Vector(grip["wrist"]) - pivot)))
    return out


def _hand_matrix(arm, bone, body, facing, side, direction, palm):
    rest = {k: body[f"{k}_{side}"] for k in ("wrist", "knuckle", "thumb")}
    delta = Matrix(solver.hand_rotation(rest, side, direction, palm).tolist())
    return delta @ character.rest_rotation(arm, bone, facing)


def _hand(helpers, root, arm, body, facing, mapping, side, grip, steering, controls, shift, opts):
    bone = maps.RIGIFY_CONTROLS[f"hand_{side}"] if mapping.family == "RIGIFY" else mapping.roles[f"hand_{side}"]
    rotation = _hand_matrix(arm, bone, body, facing, side, grip["direction"], grip["palm"])
    layers = []
    if grip["kind"] == "wheel":
        axis = Vector(steering["axis"])
        base = axis.to_track_quat("Y", "Z").to_matrix()
        pivot = helpers.empty(f"wheel_{side}", steering["pivot"], base, size=steering["radius"], shape="CIRCLE")
        spin = _spin(helpers, root, pivot, side, math.radians(opts["steer_limit"]))
        inverse = base.inverted()
        local = inverse @ (Vector(grip["wrist"]) - Vector(steering["pivot"]))
        layers.append((helpers.empty(f"grip_{side}", local, inverse @ rotation, parent=spin), ""))
    else:
        layers.append((helpers.empty(f"{grip['kind']}_{side}", grip["wrist"], rotation), ""))
    rest = {k: body[f"{k}_{side}"] for k in ("wrist", "knuckle", "thumb")}
    if side == shift:
        for key, weight, bone_name in (("knob", "w_knob", "MCH_Shift_Pitch"),
                                       ("handbrake", "w_handbrake", "MCH_Handbrake")):
            if key not in controls:
                continue
            direction, palm = np.array((0.0, -1.0, -0.45)), np.array((0.0, 0.0, -1.0))
            wrist = solver.wrist_for(controls[key], rest, direction, palm, depth=0.04, along=0.65)
            turn = _hand_matrix(arm, bone, body, facing, side, direction, palm)
            layers.append((helpers.empty(f"{key}_{side}", wrist, turn, bone=bone_name), weight))
    end = _blend(helpers, root, f"hand_{side}", layers)
    if side == shift and controls:
        arc = helpers.empty(f"arc_{side}", size=0.01)
        arc.parent = None
        arc.location = arc.rotation_euler = (0, 0, 0)
        lift = arc.driver_add("location", 2)
        lift.driver.type = "SCRIPTED"
        lift.driver.expression = f"{opts['arc_height'] * 4:.4f}*(a*(1-a)+b*(1-b))"
        _variables(lift.driver, root, [("a", "w_knob"), ("b", "w_handbrake")])
        con = end.constraints.new("COPY_LOCATION")
        con.name, con.target, con.use_offset = f"{PREFIX}_arc", arc, True
        con.target_space, con.owner_space = "LOCAL", "WORLD"
    if mapping.family == "RIGIFY":
        for kind in ("COPY_LOCATION", "COPY_ROTATION"):
            _constraint(arm.pose.bones[bone], kind, end, root, "i", [("i", f"inf_hand_{side}")], "hand")
    return end


def _spin(helpers, root, pivot, side, limit):
    """A child of the wheel pivot that turns with the wheel, up to a comfortable
    angle, or follows the keyed hand motion once the driver has been animated."""
    spin = helpers.empty(f"spin_{side}", parent=pivot, size=0.02)
    if "MCH_SteeringWheel" not in helpers.rig.data.bones:
        return spin
    curve = spin.driver_add("rotation_euler", 1)
    curve.driver.type = "SCRIPTED"
    curve.driver.expression = f"max({-limit:.4f},min({limit:.4f},w))*(1-k)+t*k"
    _variables(curve.driver, root, [("t", f"turn_{side}"), ("k", "keyed_wheel")])
    lift = spin.driver_add("location", 1)  # along the wheel axis, toward the driver
    lift.driver.type = "SCRIPTED"
    lift.driver.expression = "h*0.055"
    _variables(lift.driver, root, [("h", f"lift_{side}")])
    item = curve.driver.variables.new()
    item.name, item.type = "w", "SINGLE_PROP"
    item.targets[0].id = helpers.rig
    item.targets[0].data_path = 'pose.bones["MCH_SteeringWheel"].rotation_euler[1]'
    return spin


def _foot(helpers, root, arm, body, facing, mapping, side, spec):
    bone = maps.RIGIFY_CONTROLS[f"foot_{side}"] if mapping.family == "RIGIFY" else mapping.roles[f"foot_{side}"]
    rotation = Matrix(solver.foot_rotation(spec["toes"]).tolist()) @ character.rest_rotation(arm, bone, facing)
    bones = spec.get("bones", ("MCH_Body", "MCH_Body"))
    layers = [(helpers.empty(f"rest_foot_{side}", spec["ankle"], rotation, bone=bones[0]), "")]
    if spec["press"] is not None:
        ankle = solver.ankle_for(spec["press"], body[f"ankle_{side}"], body[f"ball_{side}"], spec["toes"])
        weight = "w_brake" if side == "R" else "w_clutch"
        layers.append((helpers.empty(f"press_foot_{side}", ankle, rotation, bone=bones[1]), weight))
    end = _blend(helpers, root, f"foot_{side}", layers)
    if mapping.family == "RIGIFY":
        for kind in ("COPY_LOCATION", "COPY_ROTATION"):
            _constraint(arm.pose.bones[bone], kind, end, root, "i", [("i", f"inf_foot_{side}")], "foot")
    return end


def _pole_angle(base, tip, pole):
    """Blender's IK pole angle that keeps the rest bend plane."""
    normal = (tip.tail_local - base.head_local).cross(pole - base.head_local)
    axis = normal.cross(base.tail_local - base.head_local)
    angle = base.x_axis.angle(axis, 0.0)
    if base.x_axis.cross(axis).angle(base.tail_local - base.head_local, 0.0) < 1.0:
        angle = -angle
    return angle


def _ik(arm, mapping, side, role, target, pole, root, limb):
    """IK and end rotation for a rig without controls of its own."""
    lower = arm.pose.bones[mapping.roles[f"{role}_{side}"]]
    upper = lower.parent
    con = lower.constraints.new("IK")
    con.name, con.target, con.pole_target = f"{PREFIX}_ik", target, pole
    con.chain_count, con.use_stretch = 2, False
    bend = Vector((0, -1, 0)) if role == "shin" else Vector((0, 1, 0))
    rest_pole = upper.bone.head_local.lerp(lower.bone.tail_local, 0.5) + \
        arm.matrix_world.to_3x3().inverted().normalized() @ bend
    con.pole_angle = _pole_angle(upper.bone, lower.bone, rest_pole)
    drive(con, "influence", "i", root, [("i", f"inf_{limb}")])
    end = arm.pose.bones[mapping.roles[limb]]
    _constraint(end, "COPY_ROTATION", target, root, "i", [("i", f"inf_{limb}")], "end")


def _rigify_settings(arm, originals):
    for side in "LR":
        for key in (f"arm_settings_{side}", f"leg_settings_{side}"):
            bone = arm.pose.bones[maps.RIGIFY_CONTROLS[key]]
            # poles parented to nothing: their place comes from the car, and baking stays exact
            for prop, value in (("IK_FK", 0.0), ("IK_Stretch", 0.0), ("pole_vector", True), ("pole_parent", 0)):
                if prop in bone:
                    originals["props"].setdefault(bone.name, {})[prop] = bone[prop]
                    bone[prop] = type(bone[prop])(value)


# bend of the three joints of a finger (degrees) for each kind of hold
CURLS = {"wheel": (58.0, 72.0, 55.0), "knob": (40.0, 55.0, 40.0), "sill": (12.0, 18.0, 12.0),
         "lap": (14.0, 20.0, 14.0)}


def finger_chains(arm, mapping, side):
    """The pose bones of each finger, knuckle first (thumb excluded)."""
    if mapping.family == "RIGIFY":
        chains = [[arm.pose.bones.get(f"{finger}.0{i}.{side}") for i in (1, 2, 3)] for finger in FINGERS]
        return [c for c in chains if all(c)]
    hand = arm.pose.bones[mapping.roles[f"hand_{side}"]]
    out = []
    for child in hand.children:
        if "thumb" in child.name.lower():
            continue
        chain = [child]
        while len(chain) < 3 and chain[-1].children:
            chain.append(chain[-1].children[0])
        if len(chain) == 3:
            out.append(chain)
    return out


def _curl(arm, mapping, body, originals, kinds, strength=1.0):
    """Bend the fingers toward the palm, whatever the bones' roll is."""
    for side, kind in kinds.items():
        wrist, knuckle, thumb = (np.asarray(body[f"{k}_{side}"], float) for k in ("wrist", "knuckle", "thumb"))
        f, t = knuckle - wrist, thumb - wrist
        palm = Vector(solver.unit(np.cross(f, t) if side == "L" else np.cross(t, f)))
        facing = body["facing"].to_3x3()  # armature space to the space the body was measured in
        bends = [(chain, CURLS[kind]) for chain in finger_chains(arm, mapping, side)]
        if mapping.family == "RIGIFY":
            thumb_chain = [arm.pose.bones.get(f"thumb.0{i}.{side}") for i in (1, 2, 3)]
            if all(thumb_chain):
                bends.append((thumb_chain, tuple(a * 0.45 for a in CURLS[kind])))
        for chain, angles in bends:
            for bone, angle in zip(chain, angles):
                rest = bone.bone.matrix_local.to_3x3()
                direction = rest.col[1].normalized()
                axis = direction.cross((facing.inverted() @ palm).normalized())
                if axis.length < 1e-4:
                    continue
                local = rest.inverted() @ axis.normalized()
                turn = Quaternion(local.normalized(), math.radians(angle * strength))
                mode = bone.rotation_mode
                if mode == "QUATERNION":
                    originals["rotations"][bone.name] = ["rotation_quaternion", list(bone.rotation_quaternion)]
                    bone.rotation_quaternion = turn
                elif mode == "AXIS_ANGLE":
                    continue
                else:
                    originals["rotations"][bone.name] = ["rotation_euler", list(bone.rotation_euler)]
                    bone.rotation_euler = turn.to_euler(mode)


def release(context, root):
    """Remove everything that was added; the character returns to its own state."""
    data = info(root)
    arm = root.get("apx_char")
    if root.get("apx_baked"):
        from . import animate

        animate.unbake(context, root)
    if arm is not None:
        owners = [arm, *arm.pose.bones]
        for owner in owners:
            for con in [c for c in owner.constraints if c.name.startswith(PREFIX)]:
                con.driver_remove("influence")
                owner.constraints.remove(con)
        originals = data["originals"]
        for bone, props in originals["props"].items():
            for prop, value in props.items():
                arm.pose.bones[bone][prop] = value
        for bone, (path, value) in originals.get("rotations", {}).items():
            setattr(arm.pose.bones[bone], path, value)
        for bone, scale in originals["bones"].items():
            arm.pose.bones[bone].scale = scale
        arm.update_tag()
    col = root.users_collection[0]
    for obj in list(col.objects):
        bpy.data.objects.remove(obj)
    bpy.data.collections.remove(col)
    context.view_layer.update()


def helpers_of(root):
    return {o["apx_helper"]: o for o in root.users_collection[0].objects if o.get("apx_helper")}


def reattach(context, col):
    """After a car rig was rebuilt, hang the helpers on the new bones."""
    rig = vscene.rig_of(col)
    count = 0
    for root in bindings(context.scene):
        if info(root)["vehicle"] != col.get("apx_id"):
            continue
        for obj in helpers_of(root).values():
            bone = obj.get("apx_bone")
            if bone and obj.parent is None:
                attach(obj, rig, bone if bone in rig.data.bones else "MCH_Body")
            curves = obj.animation_data.drivers if obj.animation_data else []
            for curve in curves:
                for variable in curve.driver.variables:
                    if variable.targets[0].data_path.startswith("pose.bones") and variable.targets[0].id is None:
                        variable.targets[0].id = rig
        count += 1
    return count
