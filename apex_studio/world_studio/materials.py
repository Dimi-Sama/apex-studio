# SPDX-License-Identifier: GPL-3.0-or-later
"""Track materials: a Principled approximation of the Assetto Corsa shaders.

Node names are shared with the vehicle materials (APX_BSDF, apx_category) so
that Style Lab converts and restores them the same way.
"""
import json
import re

import bpy

from ..materials.pbr import _Tree

CLASSES = ("asphalt", "marking", "concrete", "metal", "glass", "vegetation", "terrain", "sign",
           "emissive", "generic")
_RULES = [
    ("glass", r"glass|window|vetro|windscreen"),
    ("marking", r"marking|\blines?\b|zebra|crosswalk|arrow"),
    ("asphalt", r"asphalt|asfalt|tarmac|tarm\b|road|aspha|asph\b|trm\b"),
    ("concrete", r"concrete|cement|beton|kerb|curb|pavement|sidewalk|\bwall"),
    ("metal", r"metal|steel|iron|alum|guard ?rail|\brail|fence|armco|pole"),
    ("terrain", r"grass|sand|dirt|ground|terrain|gravel|soil|rock|mud|snow|mountain"),
    ("sign", r"sign|advert|banner|billboard|\bads?\b|poster|logo"),
]
# roughness, metallic, how strongly rain shows
LOOK = {"asphalt": (0.82, 0.0, 1.0), "marking": (0.6, 0.0, 1.0), "concrete": (0.78, 0.0, 0.75),
        "metal": (0.45, 0.7, 0.3), "glass": (0.04, 0.0, 0.0), "vegetation": (0.9, 0.0, 0.0),
        "terrain": (0.95, 0.0, 0.35), "sign": (0.5, 0.0, 0.0), "emissive": (0.5, 0.0, 0.0),
        "generic": (0.7, 0.0, 0.15)}
# the Style Lab material class each one behaves like
TOON_CLASS = {"asphalt": "fabric", "marking": "plastic", "concrete": "plastic", "metal": "metal",
              "glass": "glass", "vegetation": "fabric", "terrain": "fabric", "sign": "plastic",
              "emissive": "emissive", "generic": "generic"}


def classify(material, surface=""):
    shader = material.shader.lower()
    if shader.startswith(("kstree", "ksgrass")):
        return "vegetation"
    if "windscreen" in shader:
        return "glass"
    if surface == "road" and material.blend == 0:
        return "asphalt"
    for text in (material.name, material.textures.get("txDiffuse", "")):
        words = re.sub(r"[_.\-]+", " ", text.lower())
        for name, pattern in _RULES:
            if re.search(pattern, words):
                return name
    return "terrain" if surface == "terrain" else "generic"


def key_of(material, file_textures):
    """Equal materials across files share one Blender material."""
    textures = tuple(sorted((k, file_textures[v][4]) for k, v in material.textures.items() if v in file_textures))
    props = tuple(sorted((k, round(v[0], 3), tuple(round(c, 3) for c in v[2])) for k, v in material.props.items()))
    return (material.shader, material.blend, material.alpha_tested, textures, props)


def create(world_id, source, images, kind):
    """`images`: sampler -> bpy image."""
    material = bpy.data.materials.new(f"{source.name}.{world_id}")
    material.use_nodes = True
    t = _Tree(material)
    shader = source.shader.lower()
    out = t.add("ShaderNodeOutputMaterial")
    bsdf = t.add("ShaderNodeBsdfPrincipled", "APX_BSDF")
    t.link(bsdf.outputs[0], out.inputs[0])
    roughness, metallic, wetness = LOOK[kind]
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Roughness"].default_value = roughness
    if kind in ("terrain", "vegetation", "asphalt"):
        bsdf.inputs["Specular IOR Level"].default_value = 0.25

    def image(sampler, vector=None, non_color=False):
        picture = images.get(sampler)
        if picture is None:
            return None
        node = t.add("ShaderNodeTexImage", f"APX_{sampler}", image=picture)
        if vector is not None:
            t.link(vector, node.inputs[0])
        return node

    base = image("txDiffuse")
    colour = base.outputs[0] if base else t.rgb((0.18, 0.18, 0.18), "APX_Color")
    if base is not None and "multilayer" in shader:
        # AC blends four world-tiled detail maps by a mask and multiplies by the base
        mask = image("txMask")
        if mask is not None:
            channels = t.add("ShaderNodeSeparateColor")
            t.link(mask.outputs[0], channels.inputs[0])
            weights = (channels.outputs[0], channels.outputs[1], channels.outputs[2], mask.outputs[1])
            geometry = t.add("ShaderNodeNewGeometry")
            total = None
            for letter, weight in zip("RGBA", weights):
                scale = source.value(f"mult{letter}", 1.0) or 1.0
                tiled = t.add("ShaderNodeVectorMath", operation="SCALE")
                t.link(geometry.outputs["Position"], tiled.inputs[0])
                tiled.inputs["Scale"].default_value = scale
                detail = image(f"txDetail{letter}", tiled.outputs[0])
                if detail is None:
                    continue
                part = t.add("ShaderNodeVectorMath", operation="SCALE")
                t.link(detail.outputs[0], part.inputs[0])
                t.link(weight, part.inputs["Scale"])
                if total is None:
                    total = part.outputs[0]
                else:
                    add = t.add("ShaderNodeVectorMath", operation="ADD")
                    t.link(total, add.inputs[0])
                    t.link(part.outputs[0], add.inputs[1])
                    total = add.outputs[0]
            if total is not None:
                gain = t.add("ShaderNodeVectorMath", operation="SCALE", name="APX_Detail")
                t.link(total, gain.inputs[0])
                gain.inputs["Scale"].default_value = min(8.0, max(0.1, source.value("magicMult", 2.0)))
                colour = t.mix(1.0, colour, gain.outputs[0], "MULTIPLY")
    elif base is not None and source.value("useDetail") >= 0.5 and "txDetail" in images:
        uv = t.add("ShaderNodeUVMap").outputs[0]
        tiled = t.add("ShaderNodeVectorMath", operation="SCALE")
        t.link(uv, tiled.inputs[0])
        tiled.inputs["Scale"].default_value = source.value("detailUVMultiplier", 1.0)
        detail = image("txDetail", tiled.outputs[0])
        tinted = t.mix(1.0, colour, detail.outputs[0], "MULTIPLY")
        colour = t.mix(base.outputs[1], tinted, colour)

    # rain: darker and glossy, in patches; 0 until a wet preset raises APX_Wet
    if wetness > 0:
        noise = t.add("ShaderNodeTexNoise")
        noise.inputs["Scale"].default_value = 0.22
        place = t.add("ShaderNodeNewGeometry")
        t.link(place.outputs["Position"], noise.inputs["Vector"])
        puddle = t.math("MULTIPLY_ADD", noise.outputs[0], 3.0, clamp=True)
        puddle.node.inputs[2].default_value = -0.9
        wet = t.math("MULTIPLY", t.value(0.0, "APX_Wet"), wetness)
        colour = t.mix(t.math("MULTIPLY", wet, 0.45), colour, (0.015, 0.016, 0.02))
        target = t.math("MULTIPLY_ADD", puddle, -0.2)
        target.node.inputs[2].default_value = 0.24
        mix = t.add("ShaderNodeMix", data_type="FLOAT")
        t.link(wet, mix.inputs[0])
        mix.inputs[2].default_value = roughness
        t.link(target, mix.inputs[3])
        t.link(mix.outputs[0], bsdf.inputs["Roughness"])
        t.link(t.math("MULTIPLY_ADD", wet, 0.35), bsdf.inputs["Specular IOR Level"])
        bsdf.inputs["Specular IOR Level"].links[0].from_node.inputs[2].default_value = 0.3
    t.link(colour, bsdf.inputs["Base Color"])

    normal = image("txNormal", non_color=True) if "nm" in shader or "multimap" in shader else None
    if normal is not None:
        sep = t.add("ShaderNodeSeparateColor")
        t.link(normal.outputs[0], sep.inputs[0])
        x = t.math("MULTIPLY_ADD", sep.outputs[0], 2.0)
        x.node.inputs[2].default_value = -1.0
        y = t.math("MULTIPLY_ADD", sep.outputs[1], -2.0)
        y.node.inputs[2].default_value = 1.0
        z = t.math("SQRT", t.math("SUBTRACT", 1.0, t.math("ADD", t.math("MULTIPLY", x, x),
                                                          t.math("MULTIPLY", y, y)), clamp=True))
        combine = t.add("ShaderNodeCombineXYZ")
        for i, v in enumerate((x, y, z)):
            t.link(v, combine.inputs[i])
        half = t.add("ShaderNodeVectorMath", operation="MULTIPLY_ADD")
        t.link(combine.outputs[0], half.inputs[0])
        half.inputs[1].default_value = half.inputs[2].default_value = (0.5, 0.5, 0.5)
        nmap = t.add("ShaderNodeNormalMap", "APX_NormalMap")
        t.link(half.outputs[0], nmap.inputs["Color"])
        t.link(nmap.outputs[0], bsdf.inputs["Normal"])

    blended = source.blend == 1 and kind != "vegetation"
    cutout = source.alpha_tested or "_at" in shader or kind == "vegetation" or shader.endswith("at")
    if kind == "glass":
        bsdf.inputs["Alpha"].default_value = 0.3
        bsdf.inputs["IOR"].default_value = 1.45
        blended = True
    elif base is not None and (cutout or blended):
        alpha = base.outputs[1]
        if cutout and not blended:
            alpha = t.math("GREATER_THAN", alpha, 0.45)
        t.link(alpha, bsdf.inputs["Alpha"])

    glow = max(source.color("ksEmissive"))
    night = "emissive" in shader or kind == "emissive"
    if glow > 0.05 or night:
        # AC drives night lighting from CSP; here one gain node per material is scaled by the sky presets
        t.link(colour, bsdf.inputs["Emission Color"])
        gain = t.value(0.0 if night else min(glow, 2.0), "APX_Emissive")
        gain.node["apx_day"] = gain.node.outputs[0].default_value
        gain.node["apx_night"] = max(2.0, min(glow, 6.0)) if night else max(1.0, min(glow * 2.0, 6.0))
        t.link(gain, bsdf.inputs["Emission Strength"])

    if hasattr(material, "surface_render_method"):
        material.surface_render_method = "BLENDED" if blended else "DITHERED"
    material.use_backface_culling = False
    # A shadow with holes is redrawn at every sample, 4 to 5 times slower on a
    # large map. Only cut-outs (fences, foliage) need one; see also casts_shadow.
    material.use_transparent_shadow = cutout and not blended
    if material.use_transparent_shadow:
        material["apx_cutout"] = 1
    if blended and kind != "glass":
        material["apx_decal"] = 1
    average = (0.12, 0.12, 0.13) if kind == "asphalt" else (0.1, 0.16, 0.06) if kind in ("vegetation", "terrain") \
        else (0.35, 0.35, 0.36)
    material.diffuse_color = (*average, 0.35 if kind == "glass" else 1.0)
    material.roughness = roughness
    material["apx_world"] = world_id
    material["apx_category"] = TOON_CLASS[kind]
    material["apx_world_class"] = kind
    material["apx_shader"] = json.dumps(source.shader)
    return material


def world_materials(world_id=None):
    return [m for m in bpy.data.materials if m.get("apx_world") and (world_id is None or m["apx_world"] == world_id)]


def _values(material, name):
    if material.node_tree is None:
        return []
    return [n for n in material.node_tree.nodes if n.name.split(".")[0] == name]


def set_wet(amount):
    count = 0
    for material in world_materials():
        for node in _values(material, "APX_Wet"):
            node.outputs[0].default_value = amount
            count += 1
    return count


def casts_shadow(material):
    """Flat blended layers (markings, stains) would shade the road under them."""
    return material is None or not material.get("apx_decal")


def set_cutout_shadows(detailed):
    """Holes in fence and foliage shadows; not visible at night, and costly."""
    for material in world_materials():
        if material.get("apx_cutout"):
            material.use_transparent_shadow = detailed


def set_night(factor):
    """0 = daytime emission, 1 = night emission."""
    for material in world_materials():
        for node in _values(material, "APX_Emissive"):
            day, night = node.get("apx_day", 0.0), node.get("apx_night", 1.0)
            node.outputs[0].default_value = day + (night - day) * factor
