# SPDX-License-Identifier: GPL-3.0-or-later
"""Vehicle effects: triggers sampled from the rig, tyre particles, skid marks,
exhaust flames and brake heat. All results are ordinary Blender data."""
import json
import math
import random

import bpy
from mathutils import Matrix, Vector

from ..animation import keys
from ..core import scene as vscene
from ..core.vehicle import WHEEL_KEYS
from ..rigging import channels
from . import particles

DEFAULTS = {
    "kind": "SMOKE", "style": "REALISTIC", "quality": "PREVIEW", "volumetric": False,
    "intensity": 1.0, "size": 1.0, "lifetime": 1.0, "expansion": 1.0, "turbulence": 1.0,
    "color": None, "wind": [0.4, 0.3, 0.0], "ground": 0.0, "seed": 7,
    "auto_burnout": True, "auto_drift": True, "auto_brake": True, "auto_driving": False,
    "skid_marks": True, "wheels": ["FL", "FR", "RL", "RR"],
}


def settings(col):
    out = dict(DEFAULTS)
    try:
        out.update(json.loads(col.get("apx_vfx_settings", "{}")))
    except ValueError:
        pass
    return out


def _collection(col, name="VFX"):
    return vscene.child_collection(col, name, col["apx_id"])


def remove(col, kind):
    """Delete one effect type ("smoke", "skid", "flame", ...) of a vehicle."""
    prefix = f"APX_{kind}."
    count = 0
    for obj in list(col.all_objects):
        if obj.get("apx_vfx") == kind or obj.name.startswith(prefix):
            data_materials = [s.material for s in obj.material_slots if s.material]
            groups = [m.node_group for m in obj.modifiers if m.type == "NODES" and m.node_group]
            vscene.remove_object(obj)
            for tree in groups:
                for node in tree.nodes:
                    if node.bl_idname == "GeometryNodeSetMaterial":
                        data_materials.append(node.inputs["Material"].default_value)
                if tree.users == 0:
                    bpy.data.node_groups.remove(tree)
            for material in set(filter(None, data_materials)):
                if material.users == 0 and material.get("apx_vfx"):
                    bpy.data.materials.remove(material)
            count += 1
    return count


def clear_all(col):
    total = sum(remove(col, kind) for kind in ("particles", "skid", "flame", "speedlines", "headlight"))
    rig = vscene.rig_of(col)
    if rig is not None:
        keys.remove(rig, lambda p: p in ('["exhaust_flame_auto"]', '["brake_heat_auto"]'))
        for name in ("exhaust_flame_auto", "brake_heat_auto"):
            if name in rig:
                rig[name] = 0.0
        rig.update_tag()
    return total


# ---- sampling ----------------------------------------------------------------

def sample(context, col, start, end):
    """Per frame: wheel contact points and channel values, evaluated from the rig."""
    scene = context.scene
    rig = vscene.rig_of(col)
    if rig is None:
        raise ValueError("Create the rig first.")
    current = scene.frame_current
    radius = {k: rig[f"radius_{k}"] for k in WHEEL_KEYS}
    rest = {k: rig.data.bones[f"MCH_Spin_{k}"].head_local.copy() for k in WHEEL_KEYS}
    rows = []
    names = ("smoke", "wheel_spin", "wheel_spin_front", "drift_angle", "handbrake", "brake", "brake_auto",
             "throttle", "rpm", "rpm_auto", "gear", "gear_auto", "speed", "exhaust_flame")
    for frame in range(start, end + 1):
        scene.frame_set(frame)
        row = {n: float(rig.get(n, 0.0)) for n in names}
        row["frame"] = frame
        row["contact"] = {}
        for k in WHEEL_KEYS:
            bone = rig.pose.bones[f"MCH_Steer_{k}"]
            centre = rig.matrix_world @ bone.matrix @ rig.data.bones[bone.name].matrix_local.inverted() @ rest[k]
            row["contact"][k] = Vector((centre.x, centre.y, centre.z - radius[k]))
        rows.append(row)
    scene.frame_set(current)
    return rows


def wheel_strength(rows, i, wheel, fps, cfg):
    """0..1 emission strength of one wheel at row i."""
    row, prev = rows[i], rows[max(0, i - 1)]
    rear = wheel.startswith("R")
    here, before = row["contact"][wheel], prev["contact"][wheel]
    speed = (here - before).length * fps
    strength = row["smoke"] if rear else 0.0
    if cfg["auto_burnout"]:
        key = "wheel_spin" if rear else "wheel_spin_front"
        spin = abs(row[key] - prev[key]) * fps
        strength = max(strength, min(1.0, (spin - 1.0) / 10.0))
    if cfg["auto_drift"] and speed > 2.0:
        slide = (abs(row["drift_angle"]) - 0.12) / 0.3
        strength = max(strength, min(1.0, slide) * (1.0 if rear else 0.35))
    if cfg["auto_brake"] and speed > 3.0:
        if rear and row["handbrake"] > 0.5:
            strength = max(strength, 0.8)
        brake = max(row["brake"], row["brake_auto"])
        if brake > 0.9:
            strength = max(strength, 0.45)
    if cfg["auto_driving"] and speed > 3.0:  # dust, spray, gravel while rolling
        strength = max(strength, min(1.0, speed / 25.0))
    return max(0.0, min(1.0, strength))


def build_particles(context, col, start, end, rows=None, **overrides):
    """(Re)create the tyre effect of the chosen kind. Returns particle count."""
    cfg = {**settings(col), **overrides}
    col["apx_vfx_settings"] = json.dumps(cfg)
    kind = cfg["kind"]
    params = dict(particles.KINDS[kind])
    params["life"] *= cfg["lifetime"]
    params["size0"] *= cfg["size"]
    params["size1"] *= cfg["size"] * cfg["expansion"]
    params["turbulence"] *= cfg["turbulence"]
    params["rate"] *= cfg["intensity"] * (1.7 if cfg["quality"] == "RENDER" else 1.0)
    if cfg["color"]:
        params["color"] = tuple(cfg["color"])
    fps = context.scene.render.fps / context.scene.render.fps_base
    rows = rows or sample(context, col, start, end)
    vid = col["apx_id"]
    remove(col, "particles")
    remove(col, "skid")
    total, strengths = 0, {}
    for index, wheel in enumerate(cfg["wheels"]):
        strengths[wheel] = [wheel_strength(rows, i, wheel, fps, cfg) for i in range(len(rows))]
        samples = []
        for i, row in enumerate(rows):
            here = row["contact"][wheel]
            velocity = (here - rows[max(0, i - 1)]["contact"][wheel]) * fps
            samples.append((row["frame"], tuple(here), tuple(velocity), strengths[wheel][i]))
        data = particles.spawn(samples, fps, params, cfg["seed"] * 31 + index)
        if not data[0]:
            continue
        obj = particles.build_object(f"APX_particles.{wheel}.{vid}", data, params,
                                     "TOON" if cfg["style"] == "TOON" else "REALISTIC",
                                     _collection(col), cfg["wind"], cfg["ground"], cfg["volumetric"], cfg["quality"])
        obj["apx_vfx"] = "particles"
        obj["apx_wheel_source"] = wheel
        for node in obj.modifiers[0].node_group.nodes:
            if node.bl_idname == "GeometryNodeSetMaterial":
                node.inputs["Material"].default_value["apx_vfx"] = True
        total += len(data[0])
    if cfg["skid_marks"] and kind == "SMOKE":
        for wheel, values in strengths.items():
            _skid(col, wheel, rows, values, cfg["ground"])
    return total


def _skid(col, wheel, rows, strengths, ground):
    """A strip on the ground that appears as the tyre passes."""
    data = vscene.get_data(col)
    width = data["wheels"][wheel]["width"] * 0.82
    verts, faces, births = [], [], []
    previous = None
    for i, row in enumerate(rows):
        point = row["contact"][wheel]
        if strengths[i] <= 0.15:
            previous = None
            continue
        if previous is None:
            previous = (point, None)
            continue
        direction = point - previous[0]
        direction.z = 0
        if direction.length < 0.04:
            continue
        side = Vector((-direction.y, direction.x, 0)).normalized() * (width / 2)
        z = ground + 0.004
        if previous[1] is None:
            start = previous[0]
            verts += [(start.x + side.x, start.y + side.y, z), (start.x - side.x, start.y - side.y, z)]
            last = len(verts) - 2
        else:
            last = previous[1]
        verts += [(point.x + side.x, point.y + side.y, z), (point.x - side.x, point.y - side.y, z)]
        faces.append((last, last + 1, len(verts) - 1, len(verts) - 2))
        births.append(float(row["frame"]))
        previous = (point.copy(), len(verts) - 2)
    if not faces:
        return
    vid = col["apx_id"]
    mesh = bpy.data.meshes.new(f"APX_skid.{wheel}.{vid}")
    mesh.from_pydata(verts, [], faces)
    layer = mesh.attributes.new("apx_birth", "FLOAT", "FACE")
    layer.data.foreach_set("value", births)
    material = bpy.data.materials.get(f"APX_Rubber.{vid}")
    if material is None:
        material = bpy.data.materials.new(f"APX_Rubber.{vid}")
        material.use_nodes = True
        bsdf = material.node_tree.nodes["Principled BSDF"]
        bsdf.inputs["Base Color"].default_value = (0.006, 0.006, 0.006, 1)
        bsdf.inputs["Roughness"].default_value = 0.75
        bsdf.inputs["Alpha"].default_value = 0.82
        material["apx_vfx"] = True
        material.diffuse_color = (0.01, 0.01, 0.01, 0.8)
    mesh.materials.append(material)
    obj = bpy.data.objects.new(mesh.name, mesh)
    obj["apx_vfx"] = "skid"
    _collection(col).objects.link(obj)

    tree = bpy.data.node_groups.new(f"APX_skid.{wheel}.{vid}.gn", "GeometryNodeTree")
    tree.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    tree.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    g = particles.Nodes(tree)
    source = g.add("NodeGroupInput").outputs[0]
    birth = g.add("GeometryNodeInputNamedAttribute", data_type="FLOAT")
    birth.inputs["Name"].default_value = "apx_birth"
    time = g.add("GeometryNodeInputSceneTime")
    later = g.add("FunctionNodeCompare", data_type="FLOAT", operation="GREATER_THAN")
    g.put(later.inputs[0], birth.outputs["Attribute"])
    g.put(later.inputs[1], time.outputs["Frame"])
    delete = g.add("GeometryNodeDeleteGeometry", domain="FACE")
    g.put(delete.inputs["Geometry"], source)
    g.put(delete.inputs["Selection"], later.outputs[0])
    sink = g.add("NodeGroupOutput")
    g.put(sink.inputs[0], delete.outputs[0])
    obj.modifiers.new("APX_Skid", "NODES").node_group = tree


# ---- exhaust flames ----------------------------------------------------------

def _flame_mesh(name, radius, length, segments=14, rings=10):
    """A teardrop along +Y; UV.y runs 0 (pipe) to 1 (tip)."""
    verts, faces, uvs = [], [], []
    for r in range(rings + 1):
        v = r / rings
        width = radius * (0.55 + 1.5 * v) * max(0.02, (1 - v)) ** 0.7
        for s in range(segments):
            a = 2 * math.pi * s / segments
            verts.append((width * math.cos(a), v * length, width * math.sin(a)))
    for r in range(rings):
        for s in range(segments):
            a, b = r * segments + s, r * segments + (s + 1) % segments
            faces.append((a, b, b + segments, a + segments))
            uvs.append((r / rings, r / rings, (r + 1) / rings, (r + 1) / rings))
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    layer = mesh.uv_layers.new(name="UVMap")
    loop = 0
    for corner in uvs:
        for value in corner:
            layer.uv[loop].vector = (0.5, value)
            loop += 1
    for polygon in mesh.polygons:
        polygon.use_smooth = True
    return mesh


def _flame_material(name, base, tip, strength, style):
    material = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    material.use_nodes = True
    tree = material.node_tree
    tree.nodes.clear()
    g = particles.Nodes(tree)
    out = g.add("ShaderNodeOutputMaterial")
    uv = g.add("ShaderNodeUVMap")
    sep = g.add("ShaderNodeSeparateXYZ")
    g.put(sep.inputs[0], uv.outputs[0])
    v = sep.outputs[1]
    ramp = g.add("ShaderNodeValToRGB")
    stops = ramp.color_ramp.elements
    stops[0].position, stops[0].color = 0.0, (*base, 1)
    stops[1].position, stops[1].color = 0.6, (*tip, 1)
    ramp.color_ramp.elements.new(0.2).color = (1.0, 0.6, 0.16, 1)
    if style == "TOON":
        ramp.color_ramp.interpolation = "CONSTANT"
    g.put(ramp.inputs[0], v)
    emission = g.add("ShaderNodeEmission")
    g.put(emission.inputs["Color"], ramp.outputs[0])
    emission.inputs["Strength"].default_value = strength if style != "TOON" else 1.6
    geo = g.add("ShaderNodeNewGeometry")
    noise = g.add("ShaderNodeTexNoise", noise_dimensions="4D")
    g.put(noise.inputs["Vector"], geo.outputs["Position"])
    noise.inputs["Scale"].default_value = 24.0
    fcurve = noise.inputs["W"].driver_add("default_value")
    fcurve.driver.expression = "frame*1.7"
    facing = g.add("ShaderNodeLayerWeight")
    facing.inputs["Blend"].default_value = 0.5
    core = g.math("SUBTRACT", 1.0, facing.outputs["Facing"])
    ragged = g.math("MULTIPLY", g.math("SUBTRACT", noise.outputs[0], 0.5), 4.5)
    body = g.math("SUBTRACT", g.math("ADD", ragged, 0.95), g.math("MULTIPLY", v, 1.2))
    if style == "TOON":
        alpha = g.math("MULTIPLY", g.math("GREATER_THAN", body, 0.45), g.math("GREATER_THAN", core, 0.12))
    else:
        alpha = g.math("MULTIPLY", g.math("MAXIMUM", g.math("MINIMUM", body, 1.0), 0.0), g.math("POWER", core, 1.3))
    transparent = g.add("ShaderNodeBsdfTransparent")
    mix = g.add("ShaderNodeMixShader")
    g.put(mix.inputs[0], alpha)
    g.put(mix.inputs[1], transparent.outputs[0])
    g.put(mix.inputs[2], emission.outputs[0])
    g.put(out.inputs[0], mix.outputs[0])
    if hasattr(material, "surface_render_method"):
        material.surface_render_method = "BLENDED"
    material["apx_vfx"] = True
    return material


def exhaust_points(col):
    """User-placed exhaust empties, else the detected positions, else a default pair."""
    empties = [o for o in col.all_objects if o.get("apx_exhaust")]
    if empties:
        return empties
    data = vscene.get_data(col)
    points = data.get("exhausts") or []
    if not points:
        lo, hi = data["bounds"]
        points = [[(hi[0] - lo[0]) * 0.25, hi[1] - 0.05, 0.35]]
    out = []
    for i, p in enumerate(points):
        out.append(add_exhaust(col, p, f"APX_Exhaust{i}"))
    return out


def add_exhaust(col, position, name="APX_Exhaust"):
    """Place an exhaust marker (+Y of the empty is the flame direction)."""
    rig = vscene.rig_of(col)
    empty = bpy.data.objects.new(f"{name}.{col['apx_id']}", None)
    empty.empty_display_type = "SINGLE_ARROW"
    empty.empty_display_size = 0.25
    empty["apx_exhaust"] = True
    empty["apx_id"] = col["apx_id"]
    vscene.child_collection(col, "Helpers", col["apx_id"]).objects.link(empty)
    world = Matrix.Translation(Vector(position))
    if rig is None:
        empty.matrix_world = world
    else:
        bone = rig.data.bones["MCH_Body"]
        empty.parent, empty.parent_type, empty.parent_bone = rig, "BONE", bone.name
        rest = rig.matrix_world @ bone.matrix_local @ Matrix.Translation((0, bone.length, 0))
        empty.matrix_parent_inverse = rest.inverted()
        empty.matrix_basis = world
    return empty


def flame_keys(rows, seed, fps):
    """Deterministic backfires: throttle lift-off, upshifts and rev peaks."""
    rng = random.Random(seed)
    values = [0.0] * len(rows)

    def burst(i, power):
        length = max(2, int(fps * rng.uniform(0.08, 0.2)))
        for k in range(length):
            if i + k < len(values):
                flicker = rng.uniform(0.45, 1.0)
                values[i + k] = max(values[i + k], power * flicker * (1 - k / (length + 1)))

    for i in range(1, len(rows)):
        row, prev = rows[i], rows[i - 1]
        gear, was = max(row["gear"], row["gear_auto"]), max(prev["gear"], prev["gear_auto"])
        rpm = max(row["rpm"], row["rpm_auto"])
        if prev["throttle"] - row["throttle"] > 0.35 and rpm > 2500:
            burst(i, 1.0)
            if rng.random() < 0.7:
                burst(i + int(fps * rng.uniform(0.15, 0.35)), 0.7)
        elif gear > was >= 1 and abs(row["speed"]) > 5:
            burst(i, 0.75)
    return values


def build_flames(context, col, start=None, end=None, auto=True, length=0.55, radius=0.05, style="REALISTIC",
                 base=(0.12, 0.3, 1.0), tip=(1.0, 0.24, 0.02), light=True, seed=11, rows=None):
    rig = vscene.rig_of(col)
    if rig is None:
        raise ValueError("Create the rig first.")
    vid = col["apx_id"]
    remove(col, "flame")
    channels.ensure(rig, "exhaust_flame_auto")
    keys.remove(rig, lambda p: p == '["exhaust_flame_auto"]')
    rig["exhaust_flame_auto"] = 0.0
    if auto and start is not None:
        rows = rows or sample(context, col, start, end)
        fps = context.scene.render.fps / context.scene.render.fps_base
        values = flame_keys(rows, seed, fps)
        if any(values):
            keys.write(rig, keys.channel_path("exhaust_flame_auto"), [r["frame"] for r in rows], values,
                       interpolation="CONSTANT")
    outer = _flame_material(f"APX_FlameOuter.{vid}", (1.0, 0.42, 0.05), tip, 2.6, style)
    inner = _flame_material(f"APX_FlameCore.{vid}", base, (0.35, 0.5, 1.0), 4.5, style)
    created = 0
    for index, anchor in enumerate(exhaust_points(col)):
        for part, mat, size, reach in (("outer", outer, 1.0, 1.0), ("core", inner, 0.55, 0.5)):
            obj = bpy.data.objects.new(f"APX_flame.{part}{index}.{vid}",
                                       _flame_mesh(f"APX_flame.{part}{index}.{vid}", radius * size, length * reach))
            obj.data.materials.append(mat)
            obj["apx_vfx"] = "flame"
            obj.visible_shadow = False
            _collection(col).objects.link(obj)
            obj.parent = anchor
            for axis in range(3):
                fcurve = obj.driver_add("scale", axis)
                driver = fcurve.driver
                for var_name, prop in (("m", "exhaust_flame"), ("a", "exhaust_flame_auto")):
                    var = driver.variables.new()
                    var.name, var.type = var_name, "SINGLE_PROP"
                    var.targets[0].id = rig
                    var.targets[0].data_path = f'["{prop}"]'
                # y (length) flickers more than width
                amp = 0.45 if axis == 1 else 0.2
                driver.expression = (f"max(m,a)*(1.0-{amp}+{amp}*fabs(sin(frame*{2.3 + index * 0.7 + axis:.2f}"
                                     f"+{index * 3 + axis})))")
        if light:
            lamp = bpy.data.lights.new(f"APX_flame.light{index}.{vid}", "POINT")
            lamp.color = (1.0, 0.45, 0.12)
            lamp.shadow_soft_size = 0.15
            glow = bpy.data.objects.new(lamp.name, lamp)
            glow["apx_vfx"] = "flame"
            _collection(col).objects.link(glow)
            glow.parent = anchor
            glow.location = (0, length * 0.4, 0)
            fcurve = lamp.driver_add("energy")
            for var_name, prop in (("m", "exhaust_flame"), ("a", "exhaust_flame_auto")):
                var = fcurve.driver.variables.new()
                var.name, var.type = var_name, "SINGLE_PROP"
                var.targets[0].id = rig
                var.targets[0].data_path = f'["{prop}"]'
            fcurve.driver.expression = "max(m,a)*18.0"
        created += 1
    rig.update_tag()
    return created


# ---- headlight beams ---------------------------------------------------------

def build_headlights(context, col, power=120.0):
    """Spot lights in front of the headlamps, driven by the light channels."""
    rig = vscene.rig_of(col)
    if rig is None:
        raise ValueError("Create the rig first.")
    remove(col, "headlight")
    lamps = [o for o in vscene.objects(col) if o.get("apx_light") in ("head", "high")]
    context.view_layer.update()
    points = [vscene.world_points(o) for o in lamps]
    rest = rig.matrix_world @ rig.pose.bones["MCH_Body"].matrix @ rig.data.bones["MCH_Body"].matrix_local.inverted()
    data = vscene.get_data(col)
    lo, hi = data["bounds"]
    positions = []
    for side in (1, -1):
        half = [rest.inverted() @ Vector(v) for cloud in points for v in cloud]
        half = [v for v in half if v.x * side > 0.2]
        if half:
            centre = sum(half, Vector()) / len(half)
            front = min(v.y for v in half)
            positions.append(Vector((centre.x, front - 0.03, centre.z)))
        else:  # no lamp meshes known: estimate from the body size
            positions.append(Vector((side * hi[0] * 0.65, lo[1] + 0.1, hi[2] * 0.5)))
    bone = rig.data.bones["MCH_Body"]
    parent_inverse = (rig.matrix_world @ bone.matrix_local @ Matrix.Translation((0, bone.length, 0))).inverted()
    for index, position in enumerate(positions):
        light = bpy.data.lights.new(f"APX_headlight{index}.{col['apx_id']}", "SPOT")
        light.color = (1.0, 0.94, 0.82)
        light.spot_size, light.spot_blend, light.shadow_soft_size = 1.0, 0.6, 0.06
        obj = bpy.data.objects.new(light.name, light)
        obj["apx_vfx"] = "headlight"
        _collection(col).objects.link(obj)
        obj.parent, obj.parent_type, obj.parent_bone = rig, "BONE", bone.name
        obj.matrix_parent_inverse = parent_inverse
        obj.location = position
        obj.rotation_euler = (math.radians(-86), 0.0, 0.0)  # -Z of the lamp points forward, slightly down
        fcurve = light.driver_add("energy")
        for var_name, prop in (("a", "lights_head"), ("h", "lights_high")):
            var = fcurve.driver.variables.new()
            var.name, var.type = var_name, "SINGLE_PROP"
            var.targets[0].id = rig
            var.targets[0].data_path = f'["{prop}"]'
        fcurve.driver.expression = f"{power:.1f}*max(a,h*2.5)"
    return len(positions)


# ---- brake heat ----------------------------------------------------------------

def heat_curve(rows, fps, gain=1.0):
    """Discs heat with braking energy and cool exponentially."""
    heat, out = 0.0, []
    for row in rows:
        brake = max(row["brake"], row["brake_auto"])
        heat += brake * min(abs(row["speed"]), 60.0) * 0.045 * gain / fps
        heat *= math.exp(-0.28 / fps)
        out.append(min(1.0, heat))
        heat = min(heat, 1.0)
    return out


def build_brake_heat(context, col, start, end, gain=1.0, rows=None):
    rig = vscene.rig_of(col)
    if rig is None:
        raise ValueError("Create the rig first.")
    channels.ensure(rig, "brake_heat_auto")
    rows = rows or sample(context, col, start, end)
    values = heat_curve(rows, context.scene.render.fps / context.scene.render.fps_base, gain)
    keys.write(rig, keys.channel_path("brake_heat_auto"), [r["frame"] for r in rows], values)
    for obj in vscene.objects(col, role="disc"):
        obj.driver_remove('["apx_heat"]')
        fcurve = obj.driver_add('["apx_heat"]')
        for var_name, prop in (("h", "brake_heat"), ("a", "brake_heat_auto")):
            var = fcurve.driver.variables.new()
            var.name, var.type = var_name, "SINGLE_PROP"
            var.targets[0].id = rig
            var.targets[0].data_path = f'["{prop}"]'
        fcurve.driver.expression = "max(h,a)"
    rig.update_tag()
    return max(values) if values else 0.0


# ---- stylized speed lines ----------------------------------------------------

def build_speed_lines(context, col, count=70, seed=3, min_speed=8.0):
    """Streaks flowing past the car, visible only above `min_speed`."""
    rig = vscene.rig_of(col)
    if rig is None:
        raise ValueError("Create the rig first.")
    vid = col["apx_id"]
    remove(col, "speedlines")
    data = vscene.get_data(col)
    lo, hi = data["bounds"]
    rng = random.Random(seed)
    span = 14.0
    verts, faces, base = [], [], []
    for _ in range(count):
        side = rng.choice((-1, 1))
        x = side * rng.uniform(hi[0] + 0.25, hi[0] + 2.2)
        z = rng.uniform(0.1, hi[2] + 0.5)
        if rng.random() < 0.3:
            x, z = rng.uniform(lo[0], hi[0]), rng.uniform(hi[2] + 0.2, hi[2] + 1.0)
        y, length, w = rng.uniform(0, span), rng.uniform(0.6, 2.4), rng.uniform(0.004, 0.012)
        n = len(verts)
        verts += [(x, 0, z - w), (x, length, z), (x, 0, z + w)]
        faces.append((n, n + 1, n + 2))
        base.append(y)
    mesh = bpy.data.meshes.new(f"APX_speedlines.{vid}")
    mesh.from_pydata(verts, [], faces)
    layer = mesh.attributes.new("apx_phase", "FLOAT", "POINT")
    layer.data.foreach_set("value", [v for v in base for _ in range(3)])
    material = bpy.data.materials.new(mesh.name)
    material.use_nodes = True
    tree = material.node_tree
    tree.nodes.clear()
    out = tree.nodes.new("ShaderNodeOutputMaterial")
    emission = tree.nodes.new("ShaderNodeEmission")
    emission.inputs["Color"].default_value = (1, 1, 1, 1)
    emission.inputs["Strength"].default_value = 1.2
    tree.links.new(emission.outputs[0], out.inputs[0])
    material["apx_vfx"] = True
    mesh.materials.append(material)
    obj = bpy.data.objects.new(mesh.name, mesh)
    obj["apx_vfx"] = "speedlines"
    obj.visible_shadow = False
    _collection(col).objects.link(obj)
    bone = rig.data.bones["MCH_Drift"]
    obj.parent, obj.parent_type, obj.parent_bone = rig, "BONE", bone.name
    obj.matrix_parent_inverse = (rig.matrix_world @ bone.matrix_local
                                 @ Matrix.Translation((0, bone.length, 0))).inverted()

    group = bpy.data.node_groups.new(f"{mesh.name}.gn", "GeometryNodeTree")
    group.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    group.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    g = particles.Nodes(group)
    source = g.add("NodeGroupInput").outputs[0]
    phase = g.add("GeometryNodeInputNamedAttribute", data_type="FLOAT")
    phase.inputs["Name"].default_value = "apx_phase"
    time = g.add("GeometryNodeInputSceneTime")
    flow = g.math("ADD", phase.outputs["Attribute"], g.math("MULTIPLY", time.outputs["Seconds"], 22.0))
    offset = g.math("SUBTRACT", g.math("MODULO", flow, span), span * 0.45)
    comb = g.add("ShaderNodeCombineXYZ")
    g.put(comb.inputs[1], offset)
    move = g.add("GeometryNodeSetPosition")
    g.put(move.inputs["Geometry"], source)
    g.put(move.inputs["Offset"], comb.outputs[0])
    sink = g.add("NodeGroupOutput")
    g.put(sink.inputs[0], move.outputs[0])
    obj.modifiers.new("APX_SpeedLines", "NODES").node_group = group

    for path in ("hide_render", "hide_viewport"):
        fcurve = obj.driver_add(path)
        var = fcurve.driver.variables.new()
        var.name, var.type = "v", "SINGLE_PROP"
        var.targets[0].id = rig
        var.targets[0].data_path = '["speed"]'
        fcurve.driver.expression = f"fabs(v)<{min_speed:.2f}"
    return count
