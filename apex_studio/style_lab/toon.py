# SPDX-License-Identifier: GPL-3.0-or-later
"""Cel-shaded material variants.

Originals are never edited: a variant is a copy of the realistic material
whose surface goes through the toon node group, so textures, UVs, liveries,
paint colour and lamp drivers carry over.

Two lighting modes:
  EEVEE      cel colours multiplied by the light the surface really gets
             (Shader to RGB): sky, sun, lamps, headlights, shadows and glints,
             so any weather works (Eevee only)
  UNIVERSAL  no scene lights: Eevee and Cycles; only the ambience of the
             chosen sky preset tints it

In both, the cel shading itself is analytic N.L from the APX_ToonLight empty.
"""
import json

import bpy

from ..materials.pbr import _Tree
from . import styles

VERSION = 3
AMBIENCE_GROUP = "APX_ToonAmbience"
# tint of the Universal mode under each sky preset
AMBIENCE = {"DAYLIGHT": (1.0, 1.0, 1.0), "SUNSET": (1.0, 0.72, 0.55), "OVERCAST": (0.78, 0.8, 0.86),
            "NIGHT": (0.2, 0.26, 0.45), "NIGHT_RAIN": (0.16, 0.21, 0.34)}
LIGHT_OBJECT = "APX_ToonLight"

COLOR_INPUTS = ("Shadow Tint", "Deep Tint", "Highlight Color", "Rim Color")


def toon_light(scene):
    """The empty whose +Z axis is the light direction in Universal mode."""
    obj = bpy.data.objects.get(LIGHT_OBJECT)
    if obj is None:
        obj = bpy.data.objects.new(LIGHT_OBJECT, None)
        obj.empty_display_type = "SINGLE_ARROW"
        obj.empty_display_size = 1.2
        obj.location = (3.0, -3.0, 3.0)
        obj.rotation_euler = (0.75, 0.0, 0.7)
    if obj.name not in scene.collection.all_objects:
        scene.collection.objects.link(obj)
    return obj


def _light_group(scene):
    name = "APX_ToonLightDir"
    group = bpy.data.node_groups.get(name)
    if group is not None:
        return group
    light = toon_light(scene)
    group = bpy.data.node_groups.new(name, "ShaderNodeTree")
    group.interface.new_socket("Direction", in_out="OUTPUT", socket_type="NodeSocketVector")
    out = group.nodes.new("NodeGroupOutput")
    comb = group.nodes.new("ShaderNodeCombineXYZ")
    group.links.new(comb.outputs[0], out.inputs[0])
    for axis in range(3):
        fcurve = comb.inputs[axis].driver_add("default_value")
        driver = fcurve.driver
        driver.type = "AVERAGE"
        var = driver.variables.new()
        var.type = "SINGLE_PROP"
        var.targets[0].id = light
        var.targets[0].data_path = f"matrix_world[{axis}][2]"
    return group


def resolve_mode(mode, scene):
    """"AUTO" follows the scene lights whenever the renderer can."""
    if mode != "AUTO":
        return mode
    return "EEVEE" if scene.render.engine.startswith("BLENDER_EEVEE") else "UNIVERSAL"


def set_ambience(preset=""):
    """Tint every Universal toon material for a sky preset; "" is neutral."""
    group = bpy.data.node_groups.get(AMBIENCE_GROUP)
    if group is not None:
        colour = AMBIENCE.get(preset, (1.0, 1.0, 1.0))
        group.nodes["APX_Tint"].outputs[0].default_value = (*colour, 1.0)


def _ambience_group(scene):
    group = bpy.data.node_groups.get(AMBIENCE_GROUP)
    if group is None:
        group = bpy.data.node_groups.new(AMBIENCE_GROUP, "ShaderNodeTree")
        group.interface.new_socket("Tint", in_out="OUTPUT", socket_type="NodeSocketColor")
        out = group.nodes.new("NodeGroupOutput")
        tint = group.nodes.new("ShaderNodeRGB")
        tint.name = "APX_Tint"
        group.links.new(tint.outputs[0], out.inputs[0])
        set_ambience(scene.get("apx_light_preset", ""))
    return group


class _Group(_Tree):
    def __init__(self, tree):
        self.tree = tree
        self.x = -2000

    def vec(self, op, a, b=None, scale=None):
        node = self.add("ShaderNodeVectorMath", operation=op)
        for i, v in enumerate((a, b)):
            if v is None:
                continue
            if isinstance(v, (tuple, list)):
                node.inputs[i].default_value = v
            else:
                self.link(v, node.inputs[i])
        if scale is not None:
            self.link(scale, node.inputs["Scale"])
        return node.outputs["Value"] if op in ("DOT_PRODUCT", "LENGTH") else node.outputs[0]

    def step(self, value, threshold, softness):
        """Smooth step of `value` across `threshold` with half-width `softness`."""
        node = self.add("ShaderNodeMapRange", interpolation_type="SMOOTHSTEP")
        self.link(value, node.inputs[0])
        self.link(self.math("SUBTRACT", threshold, softness), node.inputs[1])
        self.link(self.math("ADD", threshold, softness), node.inputs[2])
        return node.outputs[0]

    def band(self, value, position, width, softness):
        d = self.math("ABSOLUTE", self.math("SUBTRACT", value, position))
        return self.math("SUBTRACT", 1.0, self.step(d, width, softness), clamp=True)

    def cel(self, value, threshold):
        return self.step(value, self.value(threshold), self.value(threshold * 0.18))

    def luminance(self, colour):
        node = self.add("ShaderNodeRGBToBW")
        self.link(colour, node.inputs[0])
        return node.outputs[0]

    def received(self, shader):
        node = self.add("ShaderNodeShaderToRGB")
        self.link(shader.outputs[0], node.inputs[0])
        return node.outputs[0]

    def scene_light(self, colour, roughness, glint):
        """Cel colour under the real lights: three flat levels, their tint, hard glints."""
        diffuse = self.add("ShaderNodeBsdfDiffuse")
        diffuse.inputs["Color"].default_value = (1.0, 1.0, 1.0, 1.0)
        light = self.received(diffuse)
        energy = self.luminance(light)
        level = self.math("ADD", 0.11, self.math("MULTIPLY", self.cel(energy, 0.06), 0.17))
        level = self.math("ADD", level, self.math("MULTIPLY", self.cel(energy, 0.24), 0.26))
        level = self.math("ADD", level, self.math("MULTIPLY", self.cel(energy, 0.62), 0.46))
        # coloured light keeps its colour, more so in the dark
        hue = self.vec("SCALE", light, scale=self.math("DIVIDE", 1.0, self.math("MAXIMUM", energy, 0.001)))
        hue = self.vec("MINIMUM", self.vec("MAXIMUM", hue, (0.5, 0.5, 0.5)), (1.8, 1.8, 1.8))
        strength = self.math("SUBTRACT", 0.8, self.math("MULTIPLY", self.cel(energy, 0.62), 0.55))
        tint = self.mix(strength, (1.0, 1.0, 1.0, 1.0), hue)
        lit = self.vec("SCALE", self.vec("MULTIPLY", colour, tint), scale=level)
        # glints: what the glossy surface sees beyond the diffuse light around it
        gloss = self.add("ShaderNodeBsdfGlossy")
        rough = self.math("MINIMUM", self.math("MAXIMUM", roughness, 0.12), 1.0)
        self.link(rough, gloss.inputs["Roughness"])
        seen = self.received(gloss)
        bright = self.luminance(seen)
        spill = self.math("SUBTRACT", bright, self.math("MULTIPLY", energy, 1.25))
        amount = self.math("ADD", self.math("MULTIPLY", self.cel(spill, 0.07), 0.3),
                           self.math("MULTIPLY", self.cel(spill, 0.7), 0.55))
        amount = self.math("MULTIPLY", amount, glint)
        amount = self.math("MULTIPLY", amount, self.math("SUBTRACT", 1.0, self.math("MULTIPLY", rough, 0.7)))
        shine = self.vec("SCALE", seen, scale=self.math("DIVIDE", 1.0, self.math("MAXIMUM", bright, 0.001)))
        shine = self.vec("MINIMUM", shine, (1.5, 1.5, 1.5))
        return self.vec("ADD", lit, self.vec("SCALE", shine, scale=amount))


def group_for(mode, scene):
    name = f"APX_Toon_{mode}_v{VERSION}"
    tree = bpy.data.node_groups.get(name)
    if tree is not None:
        return tree
    tree = bpy.data.node_groups.new(name, "ShaderNodeTree")
    face = tree.interface

    def inp(label, kind, default):
        s = face.new_socket(label, in_out="INPUT", socket_type=kind)
        s.default_value = default

    inp("Base Color", "NodeSocketColor", (0.5, 0.5, 0.5, 1.0))
    inp("Alpha", "NodeSocketFloat", 1.0)
    inp("Emission", "NodeSocketColor", (0.0, 0.0, 0.0, 1.0))
    inp("Roughness", "NodeSocketFloat", 0.5)
    for label, default in styles.BASE.items():
        if label in COLOR_INPUTS:
            inp(label, "NodeSocketColor", (*default, 1.0))
        else:
            inp(label, "NodeSocketFloat", float(default))
    face.new_socket("Shader", in_out="OUTPUT", socket_type="NodeSocketShader")

    g = _Group(tree)
    source = g.add("NodeGroupInput")
    I = source.outputs
    geo = g.add("ShaderNodeNewGeometry")
    normal = geo.outputs["Normal"]
    soft = g.math("ADD", g.math("MULTIPLY", g.math("SUBTRACT", 1.0, I["Hardness"], clamp=True), 0.22), 0.004)

    # ---- how lit is this point (0..1)
    direction = g.add("ShaderNodeGroup", node_tree=_light_group(scene)).outputs[0]
    ndl = g.vec("DOT_PRODUCT", normal, direction)
    lit = g.math("MULTIPLY_ADD", ndl, 0.5, clamp=True)
    lit.node.inputs[2].default_value = 0.5
    lit = g.math("ADD", lit, I["Ambient"], clamp=True)

    # saturate around luminance so red stays darker than white when desaturated
    grey = g.add("ShaderNodeRGBToBW")
    g.link(I["Base Color"], grey.inputs[0])
    saturated = g.mix(I["Saturation"], grey.outputs[0], I["Base Color"])
    saturated.node.clamp_factor = False
    base = g.vec("SCALE", g.vec("MAXIMUM", saturated, (0.0, 0.0, 0.0)), scale=I["Brightness"])
    shadow = g.mix(1.0, base, I["Shadow Tint"], "MULTIPLY")
    deep = g.mix(1.0, base, I["Deep Tint"], "MULTIPLY")
    colour = g.mix(g.step(lit, I["Light Threshold"], soft), shadow, base)
    colour = g.mix(g.step(lit, I["Deep Threshold"], soft), deep, colour)
    top = g.math("MULTIPLY", g.step(lit, I["Highlight Threshold"], soft), I["Highlight Amount"])
    colour = g.mix(top, colour, I["Highlight Color"])

    # ---- automotive reflections: a hard horizon, one broad and one thin streak
    coords = g.add("ShaderNodeTexCoord")
    reflection = g.vec("NORMALIZE", coords.outputs["Reflection"])
    sep = g.add("ShaderNodeSeparateXYZ")
    g.link(reflection, sep.inputs[0])
    up, side = sep.outputs["Z"], sep.outputs["X"]
    rsoft = g.math("ADD", g.math("MULTIPLY", g.math("SUBTRACT", 1.0, I["Band Sharpness"], clamp=True), 0.12), 0.004)
    ground = g.math("SUBTRACT", 1.0, g.step(up, g.value(-0.02), rsoft))
    ground = g.math("MULTIPLY", ground, g.math("MULTIPLY", I["Horizon Contrast"], 0.7))
    ground = g.math("MULTIPLY", ground, g.math("MINIMUM", I["Reflection"], 1.0))
    colour = g.mix(ground, colour, g.mix(1.0, colour, I["Deep Tint"], "MULTIPLY"))

    wave = g.math("MULTIPLY", g.math("SINE", g.math("MULTIPLY", side, 7.0)), 0.035)
    wavy = g.math("ADD", up, wave)
    main = g.band(wavy, I["Band Position"], I["Band Width"], rsoft)
    thin_pos = g.math("ADD", g.math("ADD", I["Band Position"], I["Band Width"]), 0.16)
    thin = g.band(wavy, thin_pos, g.math("MULTIPLY", I["Band Width"], 0.28), rsoft)
    streaks = g.math("MAXIMUM", g.math("MULTIPLY", main, 0.55), g.math("MULTIPLY", thin, I["Secondary Band"]))
    amount = g.math("MULTIPLY", streaks, I["Reflection"], clamp=True)
    tinted = g.mix(0.45, g.vec("SCALE", base, scale=g.value(1.9)), I["Highlight Color"])
    colour = g.mix(amount, colour, tinted)

    # metals read through a strong vertical gradient
    grad = g.math("ADD", 0.9, g.math("MULTIPLY", up, 0.9), clamp=False)
    grad = g.math("MAXIMUM", grad, 0.25)
    metal = g.vec("SCALE", colour, scale=grad)
    colour = g.mix(I["Metal Gradient"], colour, metal)

    # glass: diagonal streaks
    diag = g.math("ADD", g.math("MULTIPLY", up, 0.8), g.math("MULTIPLY", side, 0.6))
    gl = g.math("MAXIMUM", g.band(diag, g.value(0.35), g.value(0.09), rsoft),
                g.band(diag, g.value(0.58), g.value(0.025), rsoft))
    gl = g.math("MULTIPLY", gl, I["Glass Streaks"], clamp=True)
    colour = g.mix(gl, colour, I["Highlight Color"])

    spec = g.step(g.vec("DOT_PRODUCT", reflection, direction), g.value(0.965), rsoft)
    spec = g.math("MULTIPLY", spec, I["Spec Dot"], clamp=True)
    colour = g.mix(spec, colour, I["Highlight Color"])

    layer = g.add("ShaderNodeLayerWeight")
    layer.inputs["Blend"].default_value = 0.5
    rim = g.step(layer.outputs["Facing"], g.value(0.8), g.value(0.02))
    rim = g.math("MULTIPLY", rim, g.step(up, g.value(-0.1), g.value(0.05)))
    rim = g.math("MULTIPLY", rim, I["Rim"], clamp=True)
    colour = g.mix(rim, colour, I["Rim Color"])

    ao = g.add("ShaderNodeAmbientOcclusion", samples=6)
    ao.inputs["Distance"].default_value = 0.18
    occluded = g.math("SUBTRACT", 1.0, g.step(ao.outputs["AO"], g.value(0.55), g.value(0.12)))
    occluded = g.math("MULTIPLY", occluded, I["AO"], clamp=True)
    colour = g.mix(occluded, colour, deep)

    # ---- halftone dots in the shadows (screen space)
    window = coords.outputs["Window"]
    scaled = g.vec("MULTIPLY", window, (160.0, 90.0, 0.0))
    cell = g.vec("SUBTRACT", g.vec("FRACTION", scaled), (0.5, 0.5, 0.0))
    dist = g.vec("LENGTH", cell)
    darkness = g.math("SUBTRACT", 0.66, lit, clamp=True)
    dots = g.math("LESS_THAN", dist, g.math("MULTIPLY", darkness, 1.1))
    dots = g.math("MULTIPLY", dots, I["Halftone"], clamp=True)
    colour = g.mix(dots, colour, g.mix(1.0, colour, (0.25, 0.22, 0.3), "MULTIPLY"))

    if mode == "EEVEE":
        colour = g.scene_light(colour, I["Roughness"], I["Glint"])
    else:
        ambience = g.add("ShaderNodeGroup", node_tree=_ambience_group(scene)).outputs[0]
        colour = g.vec("MULTIPLY", colour, ambience)
    colour = g.vec("ADD", colour, I["Emission"])
    emission = g.add("ShaderNodeEmission")
    g.link(colour, emission.inputs["Color"])
    transparent = g.add("ShaderNodeBsdfTransparent")
    mix = g.add("ShaderNodeMixShader")
    # streaks and rim stay visible on otherwise clear glass
    alpha = g.math("MAXIMUM", I["Alpha"], g.math("MULTIPLY", g.math("MAXIMUM", gl, rim), 0.75), clamp=True)
    g.link(alpha, mix.inputs[0])
    g.link(transparent.outputs[0], mix.inputs[1])
    g.link(emission.outputs[0], mix.inputs[2])
    sink = g.add("NodeGroupOutput")
    g.link(mix.outputs[0], sink.inputs[0])
    return tree


def original_of(material):
    return material.get("apx_original") or material


def category_of(material):
    category = material.get("apx_category", "generic")
    if category == "paint" and material.metallic > 0.55:
        return "metallic_paint"
    return category


def make_variant(material, style, mode, scene):
    """Return a toon copy of `material` (an original, realistic material)."""
    variant = material.copy()
    variant.name = f"{material.name[:40]}~{style}"
    variant["apx_original"] = material
    material.use_fake_user = True
    variant.use_nodes = True
    tree = variant.node_tree
    nodes, links = tree.nodes, tree.links
    bsdf = nodes.get("APX_BSDF") or next((n for n in nodes if n.type == "BSDF_PRINCIPLED"), None)
    out = next((n for n in nodes if n.type == "OUTPUT_MATERIAL" and n.is_active_output), None)
    if out is None:
        out = nodes.new("ShaderNodeOutputMaterial")
    group = nodes.new("ShaderNodeGroup")
    group.name = group.label = "APX_Toon"
    group.node_tree = group_for(mode, scene)
    group.location = (out.location.x - 240, out.location.y + 200)

    category = category_of(material)
    try:
        overrides = json.loads(material.get("apx_toon", "{}"))
    except ValueError:
        overrides = {}
    for name, value in styles.values_for(style, category, overrides).items():
        if name in group.inputs:
            socket = group.inputs[name]
            socket.default_value = (*value[:3], 1.0) if name in COLOR_INPUTS else value

    def carry(source_name, target_name, is_color):
        if bsdf is None:
            return
        socket = bsdf.inputs[source_name]
        if socket.is_linked:
            links.new(socket.links[0].from_socket, group.inputs[target_name])
        else:
            value = socket.default_value
            group.inputs[target_name].default_value = tuple(value) if is_color else value

    if bsdf is None:
        group.inputs["Base Color"].default_value = tuple(material.diffuse_color)
    else:
        carry("Base Color", "Base Color", True)
        carry("Alpha", "Alpha", False)
        carry("Roughness", "Roughness", False)
        strength = bsdf.inputs["Emission Strength"]
        if strength.is_linked or strength.default_value > 0:
            scale = nodes.new("ShaderNodeVectorMath")
            scale.operation = "SCALE"
            colour = bsdf.inputs["Emission Color"]
            if colour.is_linked:
                links.new(colour.links[0].from_socket, scale.inputs[0])
            else:
                scale.inputs[0].default_value = tuple(colour.default_value)[:3]
            if strength.is_linked:
                half = nodes.new("ShaderNodeMath")
                half.operation = "MULTIPLY"
                half.inputs[1].default_value = 0.5
                links.new(strength.links[0].from_socket, half.inputs[0])
                links.new(half.outputs[0], scale.inputs["Scale"])
            else:
                scale.inputs["Scale"].default_value = strength.default_value * 0.5
            links.new(scale.outputs[0], group.inputs["Emission"])
    links.new(group.outputs[0], out.inputs["Surface"])
    # the toon mix is always "transparent"; opaque surfaces must not pay for
    # transparent shadows (they are redrawn at every sample)
    alpha = group.inputs["Alpha"]
    see_through = alpha.is_linked or alpha.default_value < 0.999
    variant.use_transparent_shadow = see_through and material.use_transparent_shadow
    variant["apx_style"] = f"{style}:{mode}"
    return variant


def convert(objects, style, mode, scene):
    """Swap every material on `objects` for its toon variant. Returns count."""
    mode = resolve_mode(mode, scene)
    cache, count = {}, 0
    stale = set()
    for obj in objects:
        for slot in obj.material_slots:
            current = slot.material
            if current is None:
                continue
            original = original_of(current)
            if current is not original:
                stale.add(current)
            if original.name not in cache:
                cache[original.name] = make_variant(original, style, mode, scene)
            slot.material = cache[original.name]
            count += 1
    for material in stale:
        if material.users == 0:
            bpy.data.materials.remove(material)
    return count


def restore(objects):
    """Put the realistic materials back."""
    stale, count = set(), 0
    for obj in objects:
        for slot in obj.material_slots:
            current = slot.material
            if current is not None and current.get("apx_original"):
                stale.add(current)
                slot.material = current["apx_original"]
                count += 1
    for material in stale:
        if material.users == 0:
            bpy.data.materials.remove(material)
    return count


def set_override(material, name, value):
    """Per-material style override; stored on the original and applied live."""
    original = original_of(material)
    data = json.loads(original.get("apx_toon", "{}"))
    data[name] = list(value[:3]) if name in COLOR_INPUTS else value
    original["apx_toon"] = json.dumps(data)
    if material is not original:
        socket = material.node_tree.nodes["APX_Toon"].inputs[name]
        socket.default_value = (*value[:3], 1.0) if name in COLOR_INPUTS else value
