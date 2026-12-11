# SPDX-License-Identifier: GPL-3.0-or-later
"""Interior parts of the rig: gear lever, pedals, handbrake, windows, pop-ups,
and the drivers that resolve manual against generated channels."""
import math

import bpy

from ..animation import gearbox
from ..animation.state import RESOLVED
from ..core import scene as vscene

HINGES = {  # movable key: driver expression and variables
    "pedal_throttle": ("v", [("v", "throttle_res")]),
    "pedal_brake": ("v", [("v", "brake_res")]),
    "pedal_clutch": ("v", [("v", "clutch_res")]),
    "popup_L": ("max(v,a*h)", [("v", "headlights_up"), ("a", "headlights_auto"), ("h", "lights_head")]),
    "popup_R": ("max(v,a*h)", [("v", "headlights_up"), ("a", "headlights_auto"), ("h", "lights_head")]),
}
SKIN = "APX_Skin"
LEVER_LIMIT = 0.12


def bone_name(key):
    return "_".join(p if p.isupper() else p.capitalize() for p in key.split("_"))


def handles(key, part):
    return key in HINGES or key == "handbrake" or part.get("kind") in ("slide", "lever")


def parts_of(builder):
    movables = builder.data.get("movables", {})
    return {k: p for k, p in movables.items() if handles(k, p) and vscene.objects(builder.col, movable=k)}


def layout(builder):
    for key, part in sorted(parts_of(builder).items()):
        name = bone_name(key)
        pivot = part["pivot"]
        if part.get("kind") == "lever":
            builder.bone("MCH_Shift_Roll", pivot, "MCH_Body", axis=(0, 1, 0), length=0.08)
            builder.bone("MCH_Shift_Pitch", pivot, "MCH_Shift_Roll", axis=(1, 0, 0), length=0.08)
            knob = (pivot[0], pivot[1], pivot[2] + part["travel"] + 0.04)
            builder.bone("CTRL_Shifter", knob, "MCH_Body", "box", (0.025, 0.025), "THEME07", length=0.05)
            builder.interior[key] = "MCH_Shift_Pitch"
        elif part.get("kind") == "slide":
            door = part.get("parent", "")
            parent = f"MCH_{bone_name(door)}" if any(m[0] == door for m in builder.movables) else "MCH_Body"
            builder.bone(f"MCH_{name}", pivot, parent, axis=part["direction"], length=0.1)
            builder.interior[key] = f"MCH_{name}"
        else:
            builder.bone(f"MCH_{name}", pivot, "MCH_Body", axis=part["axis"], length=0.06)
            builder.interior[key] = f"MCH_{name}"


def constrain(builder, rig, lock, limit):
    if "CTRL_Shifter" not in rig.pose.bones:
        return
    lock("CTRL_Shifter", loc=(False, False, True))
    con = rig.pose.bones["CTRL_Shifter"].constraints.new("LIMIT_LOCATION")
    con.name, con.owner_space, con.use_transform_limit = "APX_Limit", "LOCAL", True
    for axis in "xy":
        setattr(con, f"use_min_{axis}", True)
        setattr(con, f"use_max_{axis}", True)
        setattr(con, f"min_{axis}", -LEVER_LIMIT)
        setattr(con, f"max_{axis}", LEVER_LIMIT)


def gear_settings(col):
    data = vscene.get_data(col)
    box = data.get("transmission", {})
    custom = data.get("gearbox", {})
    return {
        "type": custom.get("type") or box.get("type") or "unknown",
        "gears": int(custom.get("gears") or box.get("gears") or 6),
        "reverse": custom.get("reverse", "DEFAULT"),
        "push_down": bool(custom.get("push_down", False)),
        "positions": custom.get("positions", {}),
    }


def lever_positions(settings):
    if settings["type"] == "automatic":
        return {-1: gearbox.SELECTOR["R"], 0: gearbox.SELECTOR["N"],
                **{g: gearbox.SELECTOR["D"] for g in range(1, 11)}}
    if settings["type"] == "sequential":
        return {g: (0.0, 0.0) for g in range(-1, 11)}
    return gearbox.layout(settings["gears"], settings["reverse"], settings["positions"])


def _terms(positions, axis):
    """Simple-expression lookup of a lever coordinate from the gear `g`."""
    values = {}
    for gear, place in positions.items():
        if abs(place[axis]) > 1e-6:
            values.setdefault(round(place[axis], 3), []).append(gear)
    out = []
    for value, gears in sorted(values.items()):
        if len(gears) > 2 and gears == list(range(min(gears), max(gears) + 1)):
            out.append(f"{value:g}*(g>{min(gears) - 0.5:g} and g<{max(gears) + 0.5:g})")
        else:
            out += [f"{value:g}*(abs(g-{g})<.5)" for g in gears]
    return "+".join(out) or "0"


def drive(builder, rig, driver):
    resolve = "m if o or not h else a"
    for name in RESOLVED:
        expression = f"({resolve})*e" if name == "rpm" else resolve
        props = [("m", name), ("a", f"{name}_auto"), ("o", f"override_{name}"), ("h", f"auto_{name}")]
        if name == "rpm":
            props.append(("e", "engine_running"))
        rig.driver_remove(f'["{name}_res"]')
        driver(rig, f'["{name}_res"]', expression, rig, props=props)

    bones = rig.pose.bones
    for key, part in parts_of(builder).items():
        kind, name = part.get("kind"), bone_name(key)
        if kind == "lever":
            _drive_lever(builder, rig, driver, part)
        elif kind == "slide":
            door = part.get("parent", "")
            expression = f"max(w,min(d*8,1)*f)*{part['travel']:.4f}"
            props = [("w", key), ("f", "frameless_drop"),
                     ("d", f"open_{door}" if any(m[0] == door for m in builder.movables) else "frameless_drop")]
            if not any(m[0] == door for m in builder.movables):
                expression, props = f"w*{part['travel']:.4f}", [("w", key)]
            driver(bones[f"MCH_{name}"], "location", expression, rig, props=props, index=1)
        elif key == "handbrake":
            driver(bones[f"MCH_{name}"], "rotation_euler", f"max(h,s/0.3)*{part['open_angle']:.4f}", rig,
                   props=[("h", "handbrake")], bones=[("s", "CTRL_Handbrake", "LOC_Z")], index=1)
        else:
            expression, props = HINGES[key]
            driver(bones[f"MCH_{name}"], "rotation_euler", f"{expression}*{part['open_angle']:.4f}", rig,
                   props=props, index=1)


def _drive_lever(builder, rig, driver, part):
    settings = gear_settings(builder.col)
    positions = lever_positions(settings)
    length = max(0.05, part["travel"])
    bones = rig.pose.bones
    props = [("g", "gear_res"), ("h", "auto_lever"), ("o", "override_gear")]
    col = f"(a if h and not o else {_terms(positions, 0)})"
    row = f"(a if h and not o else {_terms(positions, 1)})"
    driver(bones["MCH_Shift_Roll"], "rotation_euler",
           f"atan((c-{col}*{gearbox.SPACING_X})/{length:.4f})", rig,
           props=[*props, ("a", "lever_x_auto")], bones=[("c", "CTRL_Shifter", "LOC_X")], index=1)
    driver(bones["MCH_Shift_Pitch"], "rotation_euler",
           f"atan(({row}*{gearbox.SPACING_Y}-c)/{length:.4f})", rig,
           props=[*props, ("a", "lever_y_auto")], bones=[("c", "CTRL_Shifter", "LOC_Y")], index=1)
    if settings["push_down"]:
        driver(bones["MCH_Shift_Roll"], "location", "-0.02*(g<-.5)", rig, props=[("g", "gear_res")], index=2)


def skin(rig, obj, bone, world):
    """Deform part of a mesh with `bone` and the rest with the body."""
    obj.parent = rig
    obj.parent_type = "OBJECT"
    obj.matrix_parent_inverse = rig.matrix_world.inverted()
    obj.matrix_basis = world
    part = obj.vertex_groups["apx_part"].index
    share = {}
    for vertex in obj.data.vertices:
        w = next((g.weight for g in vertex.groups if g.group == part), 0.0)
        share.setdefault(round(w, 2), []).append(vertex.index)
    for name in (bone, "MCH_Body"):
        group = obj.vertex_groups.get(name) or obj.vertex_groups.new(name=name)
        for weight, indices in share.items():
            group.add(indices, weight if name == bone else 1.0 - weight, "REPLACE")
    modifier = obj.modifiers.new(SKIN, "ARMATURE")
    modifier.object = rig
    # deform before outlines so they follow the moving part
    if len(obj.modifiers) > 1:
        obj.modifiers.move(len(obj.modifiers) - 1, 0)


def unskin(obj):
    modifier = obj.modifiers.get(SKIN)
    if modifier is not None:
        obj.modifiers.remove(modifier)
    for group in [g for g in obj.vertex_groups if g.name.startswith("MCH_")]:
        obj.vertex_groups.remove(group)


def capabilities(col):
    """{movable key: part dict} for parts that actually have geometry."""
    movables = vscene.get_data(col).get("movables", {})
    return {k: p for k, p in movables.items() if vscene.objects(col, movable=k)}


def set_gearbox(col, context, **values):
    """Change transmission type, gear count, reverse position or layout."""
    from . import rig as rigging

    data = vscene.get_data(col)
    data.setdefault("gearbox", {}).update(values)
    vscene.set_data(col, data)
    if vscene.rig_of(col) is not None:
        saved = rigging.remove(col)
        bpy.context.view_layer.update()
        rigging.build(col, context, previous=saved)


def set_travel(col, context, key, travel=None, direction=None):
    """Adjust a window's travel or axis, or a hinge's angle."""
    from . import rig as rigging

    data = vscene.get_data(col)
    part = data["movables"][key]
    if travel is not None:
        part["travel" if part.get("kind") == "slide" else "open_angle"] = float(travel)
    if direction is not None:
        length = math.sqrt(sum(v * v for v in direction)) or 1.0
        part["direction"] = [v / length for v in direction]
    vscene.set_data(col, data)
    saved = rigging.remove(col)
    context.view_layer.update()
    rigging.build(col, context, previous=saved)



ANCHOR_BONES = {  # driver contact point: bones it follows, first that exists
    "hand_wheel_L": ("MCH_SteeringWheel",), "hand_wheel_R": ("MCH_SteeringWheel",),
    "hand_knob": ("MCH_Shift_Pitch",), "hand_brake": ("MCH_Handbrake",),
    "foot_throttle": ("MCH_Pedal_Throttle",), "foot_brake": ("MCH_Pedal_Brake",),
    "foot_clutch": ("MCH_Pedal_Clutch",), "seat": (), "head": (),
}


def create_anchors(col, context):
    """Empties a character can be constrained to; they follow the moving parts."""
    rig = vscene.rig_of(col)
    anchors = vscene.get_data(col).get("anchors", {})
    if rig is None or not anchors:
        raise ValueError("This car needs a rig and detected driver positions.")
    remove_anchors(col)
    made = []
    context.view_layer.update()
    for key, place in sorted(anchors.items()):
        if key not in ANCHOR_BONES:
            continue
        empty = bpy.data.objects.new(f"APX_Anchor_{key}.{col['apx_id']}", None)
        empty.empty_display_type, empty.empty_display_size = "SPHERE", 0.03
        empty["apx_anchor"], empty["apx_id"] = key, col["apx_id"]
        col.objects.link(empty)
        bone = next((b for b in ANCHOR_BONES[key] if b in rig.data.bones), "MCH_Body")
        rest = rig.data.bones[bone]
        empty.parent, empty.parent_type, empty.parent_bone = rig, "BONE", bone
        tail = rest.matrix_local.translation + rest.vector
        frame = rest.matrix_local.copy()
        frame.translation = tail
        empty.matrix_parent_inverse = frame.inverted()
        empty.location = place
        made.append(empty)
    return made


def remove_anchors(col):
    for obj in [o for o in col.all_objects if o.get("apx_anchor")]:
        bpy.data.objects.remove(obj)
