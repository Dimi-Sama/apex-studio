# SPDX-License-Identifier: GPL-3.0-or-later
"""Scrub-safe particle effects (smoke, dust, sparks, debris, spray).

Emission is baked into a point mesh: one vertex per particle with its birth
frame, start position (world space) and velocity. A Geometry Nodes tree places
each particle analytically from the current frame, so any frame can be rendered
directly, nothing is simulated at playback and it all saves in the .blend.
"""
import random

import bpy
import numpy as np

KINDS = {
    # rate: particles per frame at full strength; rise: m/s^2 (negative = gravity)
    "SMOKE": dict(rate=11.0, life=2.0, size0=0.22, size1=1.15, rise=0.32, drag=2.0, speed=1.2, spread=1.1,
                  turbulence=0.35, color=(0.80, 0.80, 0.82), opacity=0.24, shape="PUFF"),
    "DUST": dict(rate=5.0, life=1.6, size0=0.12, size1=0.7, rise=0.12, drag=2.0, speed=1.6, spread=1.2,
                 turbulence=0.18, color=(0.42, 0.30, 0.18), opacity=0.30, shape="PUFF"),
    "SPRAY": dict(rate=14.0, life=0.7, size0=0.03, size1=0.16, rise=-5.0, drag=1.0, speed=3.5, spread=1.3,
                  turbulence=0.04, color=(0.8, 0.86, 0.92), opacity=0.45, shape="PUFF"),
    "DEBRIS": dict(rate=3.0, life=0.9, size0=0.028, size1=0.028, rise=-9.81, drag=0.3, speed=3.2, spread=1.6,
                   turbulence=0.0, color=(0.09, 0.07, 0.05), opacity=1.0, shape="CHIP"),
    "SPARKS": dict(rate=5.0, life=0.45, size0=0.012, size1=0.006, rise=-9.81, drag=0.6, speed=5.0, spread=1.4,
                   turbulence=0.0, color=(1.0, 0.55, 0.12), opacity=1.0, shape="SPARK"),
}
MAX_PARTICLES = 20000


def spawn(samples, fps, params, seed, floors=None):
    """`samples`: list of (frame, position, car_velocity, strength 0..1).
    Returns arrays (birth, origin, velocity, random). Deterministic for a seed.
    With `floors` (a list to fill) the road height under each particle is kept."""
    rng = random.Random(seed)
    birth, origin, velocity, rand = [], [], [], []
    carry = 0.0
    for i, (frame, position, car_velocity, strength) in enumerate(samples):
        if strength <= 0.02:
            carry = 0.0
            continue
        carry += params["rate"] * strength * 24.0 / fps
        count = int(carry)
        carry -= count
        previous = samples[i - 1][1] if i else position
        for n in range(count):
            t = (n + rng.random()) / max(1, count)
            p = [previous[a] + (position[a] - previous[a]) * t for a in range(3)]
            if floors is not None:
                floors.append(p[2])
            p = [p[0] + rng.uniform(-0.09, 0.09), p[1] + rng.uniform(-0.09, 0.09), p[2] + rng.uniform(0.0, 0.07)]
            spread, speed = params["spread"], params["speed"]
            v = [rng.uniform(-spread, spread) * 0.7 + car_velocity[0] * 0.12,
                 rng.uniform(-spread, spread) * 0.7 + car_velocity[1] * 0.12,
                 rng.uniform(0.15, 1.0) * speed]
            birth.append(frame - 1 + t)
            origin.append(p)
            velocity.append(v)
            rand.append(rng.random())
            if len(birth) >= MAX_PARTICLES:
                return birth, origin, velocity, rand
    return birth, origin, velocity, rand


def _points(name, data, floors=None):
    birth, origin, velocity, rand = data
    mesh = bpy.data.meshes.new(name)
    n = len(birth)
    mesh.vertices.add(n)
    if n:
        mesh.vertices.foreach_set("co", np.asarray(origin, np.float32).ravel())
    for attr, kind, values in (("apx_birth", "FLOAT", birth), ("apx_vel", "FLOAT_VECTOR", velocity),
                               ("apx_rand", "FLOAT", rand)):
        layer = mesh.attributes.new(attr, kind, "POINT")
        if n:
            key = "vector" if kind == "FLOAT_VECTOR" else "value"
            layer.data.foreach_set(key, np.asarray(values, np.float32).ravel())
    layer = mesh.attributes.new("apx_floor", "FLOAT", "POINT")
    if n:
        layer.data.foreach_set("value", np.asarray(floors if floors is not None else [0.0] * n, np.float32))
    mesh.update()
    return mesh


class Nodes:
    """Tiny builder for geometry and shader node trees."""

    def __init__(self, tree):
        self.tree = tree

    def add(self, kind, **props):
        node = self.tree.nodes.new(kind)
        for k, v in props.items():
            setattr(node, k, v)
        node.location = (len(self.tree.nodes) * 70, -(len(self.tree.nodes) % 5) * 130)
        return node

    def put(self, socket, value):
        if value is None:
            return
        if isinstance(value, (bpy.types.NodeSocket,)):
            self.tree.links.new(value, socket)
        else:
            socket.default_value = value

    def math(self, op, a, b=None, c=None, kind="ShaderNodeMath"):
        node = self.add(kind, operation=op)
        for i, v in enumerate((a, b, c)):
            self.put(node.inputs[i], v)
        return node.outputs[0]

    def vmath(self, op, a, b=None, c=None, scale=None):
        node = self.add("ShaderNodeVectorMath", operation=op)
        for i, v in enumerate((a, b, c)):
            self.put(node.inputs[i], v)
        if scale is not None:
            self.put(node.inputs["Scale"], scale)
        return node.outputs["Value"] if op in ("LENGTH", "DOT_PRODUCT") else node.outputs[0]


def node_tree(name, params, material, subdivisions=2, wind=(0.0, 0.0, 0.0), ground=0.0):
    old = bpy.data.node_groups.get(name)
    if old is not None:
        bpy.data.node_groups.remove(old)
    tree = bpy.data.node_groups.new(name, "GeometryNodeTree")
    tree.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    tree.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    g = Nodes(tree)
    source = g.add("NodeGroupInput").outputs[0]

    def attr(label, data_type="FLOAT"):
        node = g.add("GeometryNodeInputNamedAttribute", data_type=data_type)
        node.inputs["Name"].default_value = label
        return node.outputs["Attribute"]

    time = g.add("GeometryNodeInputSceneTime")
    fps_value = g.add("ShaderNodeValue")
    fps_value.name = "APX_FPS"
    fps_value.outputs[0].default_value = bpy.context.scene.render.fps / bpy.context.scene.render.fps_base
    age = g.math("DIVIDE", g.math("SUBTRACT", time.outputs["Frame"], attr("apx_birth")), fps_value.outputs[0])
    rand = attr("apx_rand")
    life = g.math("MULTIPLY", params["life"], g.math("MULTIPLY_ADD", rand, 0.6, 0.7))
    t = g.math("DIVIDE", age, life)

    # keep only live particles
    dead = g.math("MAXIMUM", g.math("LESS_THAN", age, 0.0), g.math("GREATER_THAN", t, 1.0))
    delete = g.add("GeometryNodeDeleteGeometry")
    g.put(delete.inputs["Geometry"], source)
    flag = g.add("FunctionNodeCompare", data_type="FLOAT", operation="GREATER_THAN")
    g.put(flag.inputs[0], dead)
    flag.inputs[1].default_value = 0.5
    g.put(delete.inputs["Selection"], flag.outputs[0])

    # position: velocity damped by drag, plus wind, buoyancy/gravity and curl-ish noise
    drag = params["drag"]
    travelled = g.math("DIVIDE", g.math("SUBTRACT", 1.0, g.math("EXPONENT", g.math("MULTIPLY", age, -drag))), drag)
    move = g.vmath("SCALE", attr("apx_vel", "FLOAT_VECTOR"), scale=travelled)
    move = g.vmath("ADD", move, g.vmath("SCALE", tuple(wind), scale=age))
    lift = g.math("MULTIPLY", g.math("MULTIPLY", age, age), params["rise"] * 0.5)
    comb = g.add("ShaderNodeCombineXYZ")
    g.put(comb.inputs["Z"], lift)
    move = g.vmath("ADD", move, comb.outputs[0])
    if params["turbulence"] > 0:
        position = g.add("GeometryNodeInputPosition").outputs[0]
        noise = g.add("ShaderNodeTexNoise", noise_dimensions="4D")
        g.put(noise.inputs["Vector"], position)
        g.put(noise.inputs["W"], g.math("MULTIPLY", age, 0.8))
        noise.inputs["Scale"].default_value = 1.3
        swirl = g.vmath("SUBTRACT", noise.outputs["Color"], (0.5, 0.5, 0.5))
        move = g.vmath("ADD", move, g.vmath("SCALE", swirl, scale=g.math("MULTIPLY", age, params["turbulence"] * 3.0)))
    place = g.add("GeometryNodeSetPosition")
    g.put(place.inputs["Geometry"], delete.outputs[0])
    g.put(place.inputs["Offset"], move)

    # never sink through the road the particle left (or below the ground setting)
    pos = g.add("GeometryNodeInputPosition").outputs[0]
    sep = g.add("ShaderNodeSeparateXYZ")
    g.put(sep.inputs[0], pos)
    clamped = g.add("ShaderNodeCombineXYZ")
    g.put(clamped.inputs[0], sep.outputs[0])
    g.put(clamped.inputs[1], sep.outputs[1])
    floor_height = g.math("ADD", attr("apx_floor"), 0.01)
    if ground:
        floor_height = g.math("MAXIMUM", floor_height, ground + 0.01)
    g.put(clamped.inputs[2], g.math("MAXIMUM", sep.outputs[2], floor_height))
    floor = g.add("GeometryNodeSetPosition")
    g.put(floor.inputs["Geometry"], place.outputs[0])
    g.put(floor.inputs["Position"], clamped.outputs[0])

    # shape
    ico = g.add("GeometryNodeMeshIcoSphere")
    ico.inputs["Radius"].default_value = 0.5
    ico.inputs["Subdivisions"].default_value = 1 if params["shape"] != "PUFF" else subdivisions
    instance = g.add("GeometryNodeInstanceOnPoints")
    g.put(instance.inputs["Points"], floor.outputs[0])
    shape = ico.outputs["Mesh"]
    if params["shape"] == "SPARK":
        stretch = g.add("GeometryNodeTransform")
        g.put(stretch.inputs["Geometry"], shape)
        stretch.inputs["Scale"].default_value = (1.0, 1.0, 7.0)
        shape = stretch.outputs[0]
        align = g.add("FunctionNodeAlignRotationToVector", axis="Z")
        gravity = g.add("ShaderNodeCombineXYZ")
        g.put(gravity.inputs["Z"], g.math("MULTIPLY", age, params["rise"]))
        g.put(align.inputs["Vector"], g.vmath("ADD", attr("apx_vel", "FLOAT_VECTOR"), gravity.outputs[0]))
        g.put(instance.inputs["Rotation"], align.outputs[0])
    g.put(instance.inputs["Instance"], shape)
    grow = g.math("POWER", g.math("MINIMUM", g.math("MAXIMUM", t, 0.0), 1.0), 0.6)
    size = g.math("ADD", params["size0"], g.math("MULTIPLY", grow, params["size1"] - params["size0"]))
    size = g.math("MULTIPLY", size, g.math("MULTIPLY_ADD", rand, 0.7, 0.65))
    scale = g.add("ShaderNodeCombineXYZ")
    for i in range(3):
        g.put(scale.inputs[i], size)
    g.put(instance.inputs["Scale"], scale.outputs[0])

    def store(geometry, label, value):
        node = g.add("GeometryNodeStoreNamedAttribute", data_type="FLOAT", domain="INSTANCE")
        g.put(node.inputs["Geometry"], geometry)
        node.inputs["Name"].default_value = label
        g.put(node.inputs["Value"], value)
        return node.outputs[0]

    out = store(instance.outputs[0], "apx_t", t)
    out = store(out, "apx_seed", rand)
    realize = g.add("GeometryNodeRealizeInstances")
    g.put(realize.inputs[0], out)
    puffs = realize.outputs[0]
    if params["shape"] == "PUFF":  # billowy silhouette instead of round balls
        position = g.add("GeometryNodeInputPosition").outputs[0]
        lumps = g.add("ShaderNodeTexNoise")
        g.put(lumps.inputs["Vector"], position)
        lumps.inputs["Scale"].default_value = 3.4
        lumps.inputs["Detail"].default_value = 1.0
        normal = g.add("GeometryNodeInputNormal").outputs[0]
        push = g.math("MULTIPLY", g.math("SUBTRACT", lumps.outputs[0], 0.5), size_of(g, params))
        bulge = g.add("GeometryNodeSetPosition")
        g.put(bulge.inputs["Geometry"], puffs)
        g.put(bulge.inputs["Offset"], g.vmath("SCALE", normal, scale=push))
        puffs = bulge.outputs[0]
    smooth = g.add("GeometryNodeSetShadeSmooth")
    g.put(smooth.inputs[0], puffs)
    paint = g.add("GeometryNodeSetMaterial")
    g.put(paint.inputs[0], smooth.outputs[0])
    paint.inputs["Material"].default_value = material
    sink = g.add("NodeGroupOutput")
    g.put(sink.inputs[0], paint.outputs[0])
    return tree


def size_of(g, params):
    """Typical displacement amplitude, from the particle's stored age."""
    node = g.add("GeometryNodeInputNamedAttribute", data_type="FLOAT")
    node.inputs["Name"].default_value = "apx_t"
    return g.math("MULTIPLY_ADD", node.outputs["Attribute"], params["size1"] * 0.7, params["size0"] * 0.7)


def _attribute(g, name):
    node = g.add("ShaderNodeAttribute")
    node.attribute_name = name
    return node.outputs["Fac"]


def material(name, params, style, volumetric=False):
    """style: "REALISTIC" or "TOON"."""
    mat = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    mat.use_nodes = True
    tree = mat.node_tree
    tree.nodes.clear()
    g = Nodes(tree)
    out = g.add("ShaderNodeOutputMaterial")
    t = _attribute(g, "apx_t")
    seed = _attribute(g, "apx_seed")
    fade_in = g.math("MINIMUM", g.math("MULTIPLY", t, 8.0), 1.0)
    fade = g.math("MULTIPLY", fade_in, g.math("POWER", g.math("SUBTRACT", 1.0, t), 1.4))
    color = (*params["color"], 1.0)
    shape = params["shape"]
    geo = g.add("ShaderNodeNewGeometry")

    def noise(scale, detail=3.0):
        node = g.add("ShaderNodeTexNoise", noise_dimensions="4D")
        g.put(node.inputs["Vector"], geo.outputs["Position"])
        g.put(node.inputs["W"], g.math("MULTIPLY", seed, 13.0))
        node.inputs["Scale"].default_value = scale
        node.inputs["Detail"].default_value = detail
        return node.outputs[0]

    if shape != "PUFF":
        glow = g.add("ShaderNodeEmission")
        glow.inputs["Color"].default_value = color
        glow.inputs["Strength"].default_value = 9.0 if shape == "SPARK" else 0.35
        g.put(out.inputs["Surface"], glow.outputs[0])
        mat.diffuse_color = color
        return mat

    if volumetric and style == "REALISTIC":
        volume = g.add("ShaderNodeVolumePrincipled")
        volume.inputs["Color"].default_value = color
        lumpy = g.math("MAXIMUM", g.math("SUBTRACT", noise(4.0, 4.0), 0.38), 0.0)
        g.put(volume.inputs["Density"], g.math("MULTIPLY", g.math("MULTIPLY", lumpy, fade), params["opacity"] * 40.0))
        g.put(out.inputs["Volume"], volume.outputs[0])
        return mat

    facing = g.add("ShaderNodeLayerWeight")
    facing.inputs["Blend"].default_value = 0.5
    core = g.math("SUBTRACT", 1.0, facing.outputs["Facing"])
    emission = g.add("ShaderNodeEmission")
    if style == "TOON":
        # graphic cloud: two flat tones, hard edge, breaks apart as it ages
        light = g.add("ShaderNodeCombineXYZ")
        for i, v in enumerate((0.35, -0.35, 0.87)):
            light.inputs[i].default_value = v
        ndl = g.vmath("DOT_PRODUCT", geo.outputs["Normal"], light.outputs[0])
        wobble = g.math("MULTIPLY", g.math("SUBTRACT", noise(5.0), 0.5), 0.8)
        lit = g.math("GREATER_THAN", g.math("ADD", ndl, wobble), 0.1)
        mix = g.add("ShaderNodeMix", data_type="RGBA")
        g.put(mix.inputs[0], lit)
        mix.inputs[6].default_value = (color[0] * 0.55, color[1] * 0.53, color[2] * 0.68, 1.0)
        mix.inputs[7].default_value = (min(1, color[0] * 1.2), min(1, color[1] * 1.2), min(1, color[2] * 1.2), 1.0)
        g.put(emission.inputs["Color"], mix.outputs[2])
        edge = g.math("GREATER_THAN", core, 0.18)
        holes = g.math("GREATER_THAN", noise(3.2, 2.0), g.math("MULTIPLY", g.math("POWER", t, 1.6), 0.72))
        alpha = g.math("MULTIPLY", edge, holes)
    else:
        mix = g.add("ShaderNodeMix", data_type="RGBA")
        g.put(mix.inputs[0], noise(2.2))
        mix.inputs[6].default_value = (color[0] * 0.55, color[1] * 0.55, color[2] * 0.58, 1.0)
        mix.inputs[7].default_value = color
        g.put(emission.inputs["Color"], mix.outputs[2])
        soft = g.math("POWER", core, 1.8)
        grain = g.math("MULTIPLY_ADD", g.math("SUBTRACT", noise(5.0, 5.0), 0.5), 4.5, 1.0)
        alpha = g.math("MULTIPLY", g.math("MULTIPLY", soft, g.math("MAXIMUM", grain, 0.0)),
                       g.math("MULTIPLY", fade, params["opacity"]))
    transparent = g.add("ShaderNodeBsdfTransparent")
    blend = g.add("ShaderNodeMixShader")
    g.put(blend.inputs[0], alpha)
    g.put(blend.inputs[1], transparent.outputs[0])
    g.put(blend.inputs[2], emission.outputs[0])
    g.put(out.inputs["Surface"], blend.outputs[0])
    if hasattr(mat, "surface_render_method"):
        mat.surface_render_method = "DITHERED" if style == "TOON" else "BLENDED"
    mat.use_backface_culling = True
    mat.diffuse_color = (*params["color"], 0.4)
    return mat


def build_object(name, data, params, style, collection, wind, ground, volumetric, quality, floors=None):
    mesh = _points(name, data, floors)
    obj = bpy.data.objects.new(name, mesh)
    collection.objects.link(obj)
    mat = material(f"{name}.mat", params, style, volumetric)
    tree = node_tree(f"{name}.gn", params, mat, 4 if quality == "RENDER" else 3, wind, ground)
    modifier = obj.modifiers.new("APX_Particles", "NODES")
    modifier.node_group = tree
    obj.visible_shadow = False
    return obj
