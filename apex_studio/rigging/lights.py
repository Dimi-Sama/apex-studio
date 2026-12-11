# SPDX-License-Identifier: GPL-3.0-or-later
"""Vehicle lights: emissive lamp meshes and the real Blender lights beside them.

Both follow the same rules, so a lamp never glows without lighting the road.
Corrections to a light's position, aim or power are stored per car model.
"""
import json
import math
from pathlib import Path

import bpy
from mathutils import Matrix, Vector

from ..core import scene as vscene
from . import channels

SLIDER = 0.3
TAG = "headlight"  # apx_vfx value, shared with the older beams so "Clear Effects" removes them
CHANNELS = ("lights_head", "lights_high", "lights_parking", "lights_drl", "lights_brake", "lights_reverse",
            "lights_fog", "lights_indicator_l", "lights_indicator_r", "lights_hazard", "lights_interior",
            "lights_dash", "lights_auto_brake", "lights_auto_reverse", "headlights_auto", "blink_rate")


def rules(fps):
    """light group -> (expression, [(var, rig property)], [(var, bone, channel)])."""
    blink = f"(fmod(frame/{fps:.3f}*r,1.0)<0.5)"
    pedal = [("sl", "CTRL_Braking", "LOC_Z")]
    brake = "max(max(b*u,k),sl/{:.2f})".format(SLIDER)
    brake_props = [("b", "brake_res"), ("k", "lights_brake"), ("u", "lights_auto_brake")]
    return {
        "head": ("max(a,h)", [("a", "lights_head"), ("h", "lights_high")], []),
        "high": ("h", [("h", "lights_high")], []),
        "drl": ("max(max(a,h),p)", [("a", "lights_drl"), ("h", "lights_head"), ("p", "lights_parking")], []),
        "tail": (f"max(max(a,p)*0.25,{brake})", [("a", "lights_head"), ("p", "lights_parking"), *brake_props],
                 pedal),
        "brake": (brake, brake_props, pedal),
        "reverse": ("max(a,1.0 if g<-0.5 and u>0.5 else 0.0)",
                    [("a", "lights_reverse"), ("g", "gear_res"), ("u", "lights_auto_reverse")], []),
        "fog": ("a", [("a", "lights_fog")], []),
        "indicator_l": (f"max(a,z)*{blink}", [("a", "lights_indicator_l"), ("z", "lights_hazard"),
                                              ("r", "blink_rate")], []),
        "indicator_r": (f"max(a,z)*{blink}", [("a", "lights_indicator_r"), ("z", "lights_hazard"),
                                              ("r", "blink_rate")], []),
        "interior": ("a", [("a", "lights_interior")], []),
        "dash": ("max(a,h)", [("a", "lights_dash"), ("h", "lights_head")], []),
    }


def ensure_channels(rig):
    for name in CHANNELS:
        channels.ensure(rig, name)


def drive_lamps(col, rig, fps):
    """Drive each lamp mesh's emission (and brake disc heat) from the channels."""
    from .rig import _driver

    table = rules(fps)
    for obj in vscene.objects(col):
        material = obj.active_material
        if material is None:
            continue
        material = material.get("apx_original") or material
        if "apx_spec" not in material:
            continue
        group = json.loads(material["apx_spec"]).get("light_group", "")
        if group in table:
            expression, props, bones = table[group]
            obj["apx_light"] = group
            obj.driver_remove('["apx_lit"]')
            _driver(obj, '["apx_lit"]', expression, rig, props=props, bones=bones)
        elif obj.get("apx_role") == "disc":
            obj.driver_remove('["apx_heat"]')
            _driver(obj, '["apx_heat"]', "max(h,a)", rig, props=[("h", "brake_heat"), ("a", "brake_heat_auto")])


# ---- real lights -------------------------------------------------------------

# kind -> (light type, watts, colour, spot angle rad, pitch below level deg)
LIGHTS = {
    "head": ("SPOT", 3000.0, (1.0, 0.93, 0.80), 1.25, 3.0),
    "high": ("SPOT", 8000.0, (1.0, 0.95, 0.86), 0.65, 0.5),
    "fog": ("SPOT", 900.0, (1.0, 0.88, 0.62), 2.0, 6.0),
    "rear": ("AREA", 22.0, (1.0, 0.03, 0.01), 0.0, 0.0),
    "reverse": ("SPOT", 350.0, (1.0, 0.95, 0.9), 2.4, 18.0),
    "indicator_l": ("POINT", 25.0, (1.0, 0.45, 0.02), 0.0, 0.0),
    "indicator_r": ("POINT", 25.0, (1.0, 0.45, 0.02), 0.0, 0.0),
}


def _expression(kind, fps):
    table = rules(fps)
    if kind == "rear":  # tail and brake share one source per side
        expression, props, bones = table["tail"]
        return expression, props, bones
    return table[kind]


def lamp_groups(col, rig):
    """{(kind, side, "front"|"rear"): (vertices in rest body space, bone)} from the
    car's own lamp meshes."""
    body = rig.data.bones["MCH_Body"]
    rest = rig.matrix_world @ rig.pose.bones["MCH_Body"].matrix @ body.matrix_local.inverted()
    inverse = rest.inverted()
    found = {}
    for obj in vscene.objects(col):
        group = obj.get("apx_light", "")
        if group in ("tail", "brake"):
            group = "rear"
        if group not in LIGHTS or obj.type != "MESH":
            continue
        points = [inverse @ Vector(p) for p in vscene.world_points(obj)]
        if not points:
            continue
        movable = obj.get("apx_movable", "")
        bone = "MCH_" + movable.replace("popup_", "Popup_") if movable.startswith("popup_") else "MCH_Body"
        for side, label in ((1, "L"), (-1, "R")):
            half = [p for p in points if p.x * side > 0.12]
            if not half:
                continue
            end = "front" if sum(p.y for p in half) / len(half) < 0 else "rear"
            entry = found.setdefault((group, label, end), ([], bone if bone in rig.data.bones else "MCH_Body"))
            entry[0].extend(half)
    return found


def _placements(col, rig):
    """[(key, kind, position in rest space, forward sign, bone, estimated)]."""
    found = lamp_groups(col, rig)
    data = vscene.get_data(col)
    lo, hi = data["bounds"]
    out = []

    def add(kind, side, end, points, bone):
        direction = -1.0 if end == "front" else 1.0
        centre = sum(points, Vector()) / len(points)
        edge = min(p.y for p in points) if end == "front" else max(p.y for p in points)
        out.append((f"{kind}_{side}_{end}", kind, Vector((centre.x, edge + direction * 0.04, centre.z)),
                    direction, bone, False))

    for (group, side, end), (points, bone) in sorted(found.items()):
        if group == "head" and end == "front":
            add("head", side, end, points, bone)
            high = found.get(("high", side, end))
            add("high", side, end, *(high if high else (points, bone)))
        elif group == "rear" and end == "rear":
            add("rear", side, end, points, bone)
        elif group == "reverse" and end == "rear":
            add("reverse", side, end, points, bone)
        elif group == "fog" and end == "front":
            add("fog", side, end, points, bone)
        elif group.startswith("indicator") and group.endswith(side.lower()):
            add(group, side, end, points, bone)

    # headlights and tail lamps every car has: estimate them when no mesh says where
    keys = {k for k, *_ in out}
    for side, sign in (("L", 1), ("R", -1)):
        for kind, end, y, z, direction in (("head", "front", lo[1] - 0.02, hi[2] * 0.45, -1.0),
                                           ("high", "front", lo[1] - 0.02, hi[2] * 0.45, -1.0),
                                           ("rear", "rear", hi[1] + 0.02, hi[2] * 0.55, 1.0)):
            key = f"{kind}_{side}_{end}"
            if key not in keys:
                out.append((key, kind, Vector((sign * hi[0] * 0.65, y, z)), direction, "MCH_Body", True))
    return out


def _store():
    try:
        base = Path(bpy.utils.extension_path_user(__package__.rsplit(".", 1)[0], path="", create=True))
    except (ValueError, AttributeError, OSError):
        import tempfile

        base = Path(tempfile.gettempdir()) / "apex_studio"
        base.mkdir(parents=True, exist_ok=True)
    return base / "light_corrections.json"


def corrections(vehicle_id):
    try:
        return json.loads(_store().read_text("utf-8")).get(vehicle_id, {})
    except (OSError, ValueError):
        return {}


def _write_corrections(vehicle_id, value):
    path = _store()
    try:
        data = json.loads(path.read_text("utf-8"))
    except (OSError, ValueError):
        data = {}
    if value:
        data[vehicle_id] = value
    else:
        data.pop(vehicle_id, None)
    path.write_text(json.dumps(data, indent=1), "utf-8")


def objects(col):
    return [o for o in col.all_objects if o.get("apx_vfx") == TAG and o.type == "LIGHT"]


def remove(col):
    count = 0
    for obj in objects(col):
        data = obj.data
        bpy.data.objects.remove(obj)
        if data.users == 0:
            bpy.data.lights.remove(data)
        count += 1
    return count


def build(context, col):
    """(Re)create the car's real lights. Returns {"lights": n, "estimated": [...]}."""
    from .rig import _driver

    rig = vscene.rig_of(col)
    if rig is None:
        raise ValueError("Create the rig first.")
    ensure_channels(rig)
    fps = context.scene.render.fps / context.scene.render.fps_base
    drive_lamps(col, rig, fps)
    remove(col)
    context.view_layer.update()
    saved = corrections(vscene.get_data(col)["vehicle_id"])
    folder = vscene.child_collection(col, "Lights", col["apx_id"])
    estimated = []
    for key, kind, position, direction, bone_id, guess in _placements(col, rig):
        light_type, watts, colour, spot, pitch = LIGHTS[kind]
        light = bpy.data.lights.new(f"APX_{key}.{col['apx_id']}", light_type)
        light.color = colour
        light.shadow_soft_size = 0.05
        if light_type == "SPOT":
            light.spot_size, light.spot_blend = spot, 0.7 if kind == "head" else 0.4
        elif light_type == "AREA":
            light.size = 0.2
        obj = bpy.data.objects.new(light.name, light)
        folder.objects.link(obj)
        bone = rig.data.bones[bone_id]
        obj.parent, obj.parent_type, obj.parent_bone = rig, "BONE", bone_id
        obj.matrix_parent_inverse = (rig.matrix_world @ bone.matrix_local
                                     @ Matrix.Translation((0, bone.length, 0))).inverted()
        # -Z of a light is where it shines: forward is -Y, rearward +Y
        rotation = Vector((math.radians(-90 + pitch) if direction < 0 else math.radians(90 - pitch), 0.0, 0.0))
        fix = saved.get(key, {})
        obj["apx_vfx"] = TAG
        obj["apx_light_key"] = key
        obj["apx_base_location"] = list(position)
        obj["apx_base_rotation"] = list(rotation)
        obj["apx_power"] = float(fix.get("power", watts))
        obj.id_properties_ui("apx_power").update(min=0.0, soft_max=20000.0, description="Power in watts when lit")
        obj.location = position + Vector(fix.get("offset", (0, 0, 0)))
        obj.rotation_euler = rotation + Vector(fix.get("rotation", (0, 0, 0)))
        if fix.get("disabled"):
            obj.hide_viewport = obj.hide_render = True
        expression, props, bones = _expression(kind, fps)
        fcurve = _driver(light, "energy", f"w*({expression})", rig, props=props, bones=bones)
        var = fcurve.driver.variables.new()
        var.name, var.type = "w", "SINGLE_PROP"
        var.targets[0].id = obj
        var.targets[0].data_path = '["apx_power"]'
        if guess:
            estimated.append(key)
    rig.update_tag()
    return {"lights": len(objects(col)), "estimated": estimated}


def save_corrections(col):
    """Remember what the artist moved, turned, re-powered or hid, for this car model."""
    out = {}
    for obj in objects(col):
        if "apx_light_key" not in obj:
            continue
        key = obj["apx_light_key"]
        offset = Vector(obj.location) - Vector(obj["apx_base_location"])
        turn = Vector(obj.rotation_euler) - Vector(obj["apx_base_rotation"])
        entry = {}
        if offset.length > 1e-4:
            entry["offset"] = [round(v, 5) for v in offset]
        if turn.length > 1e-4:
            entry["rotation"] = [round(v, 5) for v in turn]
        watts = LIGHTS[key.rsplit("_", 2)[0]][1]
        if abs(obj["apx_power"] - watts) > 1e-3:
            entry["power"] = obj["apx_power"]
        if obj.hide_render:
            entry["disabled"] = True
        if entry:
            out[key] = entry
    _write_corrections(vscene.get_data(col)["vehicle_id"], out)
    return len(out)


def forget_corrections(col):
    _write_corrections(vscene.get_data(col)["vehicle_id"], {})
