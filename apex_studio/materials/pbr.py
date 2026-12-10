# SPDX-License-Identifier: GPL-3.0-or-later
"""Realistic material studio: MaterialSpec -> Blender node trees."""
import json
import tempfile
from dataclasses import asdict
from pathlib import Path

import bpy

PAINT_FINISHES = {
    # metallic, roughness, coat, coat_roughness, flake
    "GLOSS": (0.0, 0.25, 1.0, 0.03, 0.0),
    "METALLIC": (0.75, 0.35, 1.0, 0.03, 0.25),
    "PEARL": (0.5, 0.3, 1.0, 0.02, 0.15),
    "MATTE": (0.2, 0.62, 0.0, 0.3, 0.0),
    "SATIN": (0.4, 0.45, 0.35, 0.2, 0.05),
}


LAMP_POWER = {"head": 3.0, "high": 5.0, "drl": 2.5, "tail": 2.5, "brake": 3.0, "reverse": 2.0,
              "fog": 2.5, "indicator_l": 2.0, "indicator_r": 2.0, "interior": 0.8, "dash": 0.8}


def cache_dir():
    try:
        base = Path(bpy.utils.extension_path_user(__package__.rsplit(".", 1)[0], path="cache", create=True))
    except (ValueError, AttributeError, OSError):
        base = Path(tempfile.gettempdir()) / "apex_studio_cache"
    base.mkdir(parents=True, exist_ok=True)
    return base


def load_image(key, source, vehicle_id, non_color):
    """`source` is a file path or (extension, bytes); the result is packed."""
    name = f"{key}.{vehicle_id}" + (".nc" if non_color else "")
    image = bpy.data.images.get(name)
    if image is not None:
        return image
    if isinstance(source, str):
        path = Path(source)
        data = None
    else:
        ext, data = source
        safe = "".join(c if c.isalnum() or c in "-_." else "_" for c in key)[:120]
        path = cache_dir() / f"{vehicle_id}_{safe}{ext}"
        path.write_bytes(data)
    try:
        image = bpy.data.images.load(str(path), check_existing=False)
        image.name = name
        # pack so the .blend does not depend on the cache or the game install
        image.pack()
        if not image.has_data and image.size[0] == 0:
            raise RuntimeError("no pixel data")
    except RuntimeError:
        return None
    finally:
        if data is not None:
            path.unlink(missing_ok=True)
    if non_color:
        image.colorspace_settings.name = "Non-Color"
    image.alpha_mode = "CHANNEL_PACKED"
    return image


class _Tree:
    def __init__(self, material):
        self.tree = material.node_tree
        self.tree.nodes.clear()
        self.x = -1400

    def add(self, kind, name="", **props):
        node = self.tree.nodes.new(kind)
        if name:
            node.name = node.label = name
        node.location = (self.x, -len(self.tree.nodes) * 40)
        self.x += 60
        for k, v in props.items():
            setattr(node, k, v)
        return node

    def link(self, out, inp):
        self.tree.links.new(out, inp)

    def math(self, op, a, b=None, name="", clamp=False):
        node = self.add("ShaderNodeMath", name, operation=op, use_clamp=clamp)
        for i, v in enumerate((a, b)):
            if v is None:
                continue
            if isinstance(v, (int, float)):
                node.inputs[i].default_value = v
            else:
                self.link(v, node.inputs[i])
        return node.outputs[0]

    def mix(self, factor, a, b, blend="MIX", name=""):
        node = self.add("ShaderNodeMix", name, data_type="RGBA", blend_type=blend)
        for socket, v in ((node.inputs[0], factor), (node.inputs[6], a), (node.inputs[7], b)):
            if isinstance(v, (int, float)):
                socket.default_value = v
            elif isinstance(v, (tuple, list)):
                socket.default_value = (*v[:3], 1.0)
            else:
                self.link(v, socket)
        return node.outputs[2]

    def rgb(self, color, name=""):
        node = self.add("ShaderNodeRGB", name)
        node.outputs[0].default_value = (*color[:3], 1.0)
        return node.outputs[0]

    def value(self, v, name=""):
        node = self.add("ShaderNodeValue", name)
        node.outputs[0].default_value = v
        return node.outputs[0]


def build(material, spec, images):
    """(Re)build `material` from `spec`. `images` maps slot name -> bpy image."""
    material.use_nodes = True
    t = _Tree(material)
    out = t.add("ShaderNodeOutputMaterial")
    bsdf = t.add("ShaderNodeBsdfPrincipled", "APX_BSDF")
    t.link(bsdf.outputs[0], out.inputs[0])

    def sock(name):
        return bsdf.inputs[name]

    sock("Metallic").default_value = spec.metallic
    sock("Roughness").default_value = spec.roughness
    sock("Coat Weight").default_value = spec.coat
    sock("Coat Roughness").default_value = 0.03
    if spec.category in ("glass", "glass_tint", "lens"):
        sock("IOR").default_value = 1.45

    uv_cache = {}

    def uv(tiled):
        if not tiled and not spec.uv_map:
            return None
        key = bool(tiled)
        if key not in uv_cache:
            node = t.add("ShaderNodeUVMap")
            node.uv_map = spec.uv_map
            socket = node.outputs[0]
            scale = (spec.uv_scale[0], spec.uv_scale[1]) if tiled else (1.0, 1.0)
            if scale != (1.0, 1.0):
                mul = t.add("ShaderNodeVectorMath", operation="MULTIPLY")
                t.link(socket, mul.inputs[0])
                mul.inputs[1].default_value = (scale[0], scale[1], 1.0)
                socket = mul.outputs[0]
            uv_cache[key] = socket
        return uv_cache[key]

    def tex(slot, tiled=False, scale=1.0):
        image = images.get(slot)
        if image is None:
            return None
        node = t.add("ShaderNodeTexImage", f"APX_{slot}", image=image)
        vector = uv(tiled)
        if scale != 1.0:
            mul = t.add("ShaderNodeVectorMath", operation="SCALE")
            if vector is None:
                vector = t.add("ShaderNodeUVMap").outputs[0]
            t.link(vector, mul.inputs[0])
            mul.inputs["Scale"].default_value = scale
            vector = mul.outputs[0]
        if vector is not None:
            t.link(vector, node.inputs[0])
        return node

    # ---- base colour
    tiled = spec.tint_base or spec.uv_scale != (1.0, 1.0)
    base_node = tex("base_tex", tiled=tiled)
    paintable = spec.category in ("paint", "paint_secondary", "rim", "caliper", "interior", "leather",
                                  "plastic", "carbon", "fabric")
    colour = None
    if spec.category in ("paint", "paint_secondary", "rim", "caliper"):
        colour = t.rgb(spec.base_color, "APX_Color")
    if base_node is not None:
        texture = base_node.outputs[0]
        if spec.detail_tex and images.get("detail_tex") is not None:
            detail = tex("detail_tex", scale=spec.detail_scale)
            tinted = t.mix(1.0, texture, detail.outputs[0], "MULTIPLY")
            colour = t.mix(base_node.outputs[1], tinted, texture, name="APX_Livery")
        elif spec.tint_base:
            colour = t.mix(1.0, texture, t.rgb(spec.base_color, "APX_Color"), "MULTIPLY")
        else:
            colour = texture
    elif colour is None:
        colour = t.rgb(spec.base_color, "APX_Color")
    if spec.category == "carbon" and base_node is None:  # twill weave in UV space
        weave = t.add("ShaderNodeTexChecker")
        weave.inputs["Scale"].default_value = 400.0
        weave.inputs["Color1"].default_value = (1.0, 1.0, 1.0, 1.0)
        weave.inputs["Color2"].default_value = (3.2, 3.2, 3.2, 1.0)
        uv_node = t.add("ShaderNodeUVMap")
        uv_node.uv_map = spec.uv_map
        t.link(uv_node.outputs[0], weave.inputs["Vector"])
        colour = t.mix(1.0, colour, weave.outputs["Color"], "MULTIPLY")
    if paintable:
        colour = t.mix(1.0, colour, (1.0, 1.0, 1.0), "MULTIPLY", name="APX_Recolor")

    if spec.category in ("paint", "paint_secondary") and base_node is not None:
        # lets a chosen colour replace a skin whose colour is in the texture
        colour = t.mix(0.0, colour, t.rgb(spec.base_color, "APX_CoverColor"), name="APX_Cover")

    rmao = tex("rmao_tex", tiled=True)
    maps = tex("maps_tex")
    if rmao is not None:
        sep = t.add("ShaderNodeSeparateColor")
        t.link(rmao.outputs[0], sep.inputs[0])
        rough = t.math("ADD", sep.outputs[0], spec.roughness_shift * 0.5, clamp=True)
        t.link(rough, sock("Roughness"))
        t.link(sep.outputs[1], sock("Metallic"))
        colour = t.mix(0.6, colour, t.mix(1.0, colour, sep.outputs[2], "MULTIPLY"))
    elif maps is not None and spec.category not in ("glass", "chrome"):
        sep = t.add("ShaderNodeSeparateColor")
        t.link(maps.outputs[0], sep.inputs[0])
        gloss = t.math("MULTIPLY", sep.outputs[1], 0.6)
        t.link(t.math("SUBTRACT", min(spec.roughness + 0.3, 0.95), gloss, clamp=True), sock("Roughness"))

    # ---- dirt overlay (amount 0 by default, driven by the material panel)
    noise = t.add("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 6.0
    noise.inputs["Detail"].default_value = 8.0
    coords = t.add("ShaderNodeNewGeometry")
    t.link(coords.outputs["Position"], noise.inputs["Vector"])
    mask = t.math("MULTIPLY_ADD", noise.outputs[0], 3.0, clamp=True)
    mask.node.inputs[2].default_value = -1.2
    dirt = t.math("MULTIPLY", mask, t.value(0.0, "APX_Dirt"))
    if spec.category not in ("glass", "glass_tint", "emissive", "lens", "mirror"):
        colour = t.mix(dirt, colour, (0.12, 0.085, 0.05))
        sock("Coat Weight").default_value = spec.coat
    t.link(colour, sock("Base Color"))

    # ---- normals: BC5-safe reconstruction, DirectX green flipped
    normal = tex("normal_tex", tiled=True)
    if normal is not None:
        sep = t.add("ShaderNodeSeparateColor")
        t.link(normal.outputs[0], sep.inputs[0])
        x = t.math("MULTIPLY_ADD", sep.outputs[0], 2.0)
        x.node.inputs[2].default_value = -1.0
        y = t.math("MULTIPLY_ADD", sep.outputs[1], -2.0)
        y.node.inputs[2].default_value = 1.0
        zz = t.math("SUBTRACT", 1.0, t.math("ADD", t.math("MULTIPLY", x, x), t.math("MULTIPLY", y, y)), clamp=True)
        z = t.math("SQRT", zz)
        comb = t.add("ShaderNodeCombineXYZ")
        for i, v in enumerate((x, y, z)):
            t.link(v, comb.inputs[i])
        half = t.add("ShaderNodeVectorMath", operation="MULTIPLY_ADD")
        t.link(comb.outputs[0], half.inputs[0])
        half.inputs[1].default_value = (0.5, 0.5, 0.5)
        half.inputs[2].default_value = (0.5, 0.5, 0.5)
        nmap = t.add("ShaderNodeNormalMap", "APX_NormalMap")
        if spec.uv_map:
            nmap.uv_map = spec.uv_map
        t.link(half.outputs[0], nmap.inputs["Color"])
        t.link(nmap.outputs[0], sock("Normal"))
    elif spec.category in ("paint", "paint_secondary"):
        flakes = t.add("ShaderNodeTexVoronoi")
        flakes.inputs["Scale"].default_value = 2500.0
        t.link(coords.outputs["Position"], flakes.inputs["Vector"])
        bump = t.add("ShaderNodeBump", "APX_Flake")
        bump.inputs["Strength"].default_value = 0.12
        bump.inputs["Distance"].default_value = 0.0006
        t.link(flakes.outputs["Distance"], bump.inputs["Height"])
        # flakes live under a smooth clear coat
        t.link(bump.outputs[0], sock("Normal"))

    # ---- transparency
    if spec.category in ("glass", "glass_tint"):
        tint = t.rgb(spec.base_color, "APX_GlassTint")
        # a lit diffuse tint reads as milk: keep the body of the glass dark and let reflections show
        t.link(t.mix(1.0, tint, (0.12, 0.12, 0.12), "MULTIPLY"), sock("Base Color"))
        sock("Alpha").default_value = spec.alpha
        facing = t.add("ShaderNodeLayerWeight")
        facing.inputs["Blend"].default_value = 0.35
        grazing = t.math("MULTIPLY", facing.outputs["Facing"], 0.35)
        alpha = t.math("ADD", spec.alpha, grazing, name="APX_GlassAlpha", clamp=True)
        t.link(alpha, sock("Alpha"))
    else:
        source = None
        alpha_node = tex("alpha_tex")
        if alpha_node is not None:
            source = alpha_node.outputs[0]
        elif spec.alpha_from_base and base_node is not None:
            source = base_node.outputs[1]
        if spec.category == "lens" and spec.alpha < 0.5:
            sock("Base Color").links and material.node_tree.links.remove(sock("Base Color").links[0])
            sock("Base Color").default_value = (0.1, 0.1, 0.1, 1.0)
        if source is not None:
            if spec.alpha_clip:
                source = t.math("GREATER_THAN", source, 0.45)
            t.link(source, sock("Alpha"))
        else:
            sock("Alpha").default_value = spec.alpha

    transparent = (spec.category in ("glass", "glass_tint") or (spec.category == "lens" and spec.alpha < 0.999)
                   or (spec.alpha_from_base and not spec.alpha_clip))
    if hasattr(material, "surface_render_method"):
        material.surface_render_method = "BLENDED" if transparent else "DITHERED"
    material.use_backface_culling = False

    # ---- emission
    if spec.light_group:
        # strength comes from the object, so one material serves any rig state
        attr = t.add("ShaderNodeAttribute", "APX_Lit", attribute_type="OBJECT", attribute_name="apx_lit")
        sock("Emission Color").default_value = (*spec.emissive, 1.0)
        power = t.value(LAMP_POWER.get(spec.light_group, 2.0), "APX_LightPower")
        t.link(t.math("MULTIPLY", attr.outputs["Fac"], power), sock("Emission Strength"))
    elif max(spec.emissive) > 0.05:
        sock("Emission Color").default_value = (*spec.emissive, 1.0)
        sock("Emission Strength").default_value = 0.6
    if spec.category == "disc":
        attr = t.add("ShaderNodeAttribute", "APX_Heat", attribute_type="OBJECT", attribute_name="apx_heat")
        ramp = t.add("ShaderNodeValToRGB")
        e = ramp.color_ramp.elements
        e[0].position, e[0].color = 0.0, (0.25, 0.0, 0.0, 1.0)
        e[1].position, e[1].color = 1.0, (1.0, 0.35, 0.04, 1.0)
        ramp.color_ramp.elements.new(0.5).color = (1.0, 0.12, 0.01, 1.0)
        t.link(attr.outputs["Fac"], ramp.inputs[0])
        t.link(ramp.outputs[0], sock("Emission Color"))
        t.link(t.math("MULTIPLY", t.math("POWER", attr.outputs["Fac"], 2.0), 1.6), sock("Emission Strength"))

    material.diffuse_color = (*spec.base_color, 1.0 if not transparent else 0.35)
    material.metallic = spec.metallic
    material.roughness = spec.roughness


def create(spec, textures, vehicle_id, diagnostics=None):
    material = bpy.data.materials.new(f"{spec.name}.{vehicle_id}")
    images = {}
    for slot in ("base_tex", "normal_tex", "rmao_tex", "maps_tex", "alpha_tex", "detail_tex"):
        key = getattr(spec, slot)
        if not key or key not in textures:
            continue
        image = load_image(key, textures[key], vehicle_id, slot not in ("base_tex", "detail_tex"))
        if image is None:
            if diagnostics is not None:
                diagnostics.warn(f"texture {key} could not be decoded by Blender")
            continue
        images[slot] = image
    build(material, spec, images)
    material["apx_id"] = vehicle_id
    material["apx_category"] = spec.category
    data = {k: v for k, v in asdict(spec).items()}
    data["images"] = {slot: img.name for slot, img in images.items()}
    material["apx_spec"] = json.dumps(data)
    return material


def spec_of(material):
    """Rebuild (MaterialSpec, images) stored on a material."""
    from ..core.vehicle import MaterialSpec

    data = json.loads(material["apx_spec"])
    images = {k: bpy.data.images.get(v) for k, v in data.pop("images", {}).items()}
    for key in ("base_color", "emissive", "uv_scale"):
        data[key] = tuple(data[key])
    return MaterialSpec(**data), images


def restore(material):
    """Reset user edits: rebuild from the stored import specification."""
    spec, images = spec_of(material)
    build(material, spec, images)


def vehicle_materials(vehicle_id):
    return [m for m in bpy.data.materials if m.get("apx_id") == vehicle_id and "apx_spec" in m]


def _set_rgb(material, name, color):
    node = material.node_tree.nodes.get(name)
    if node is None:
        return False
    if node.type == "RGB":
        node.outputs[0].default_value = (*color[:3], 1.0)
    else:  # Mix node used as a multiplier
        node.inputs[7].default_value = (*color[:3], 1.0)
    return True


def _paint(material, color, cover):
    """Tint the paint (decals and livery stay) or cover the skin with `color`."""
    nodes = material.node_tree.nodes
    covering = cover and "APX_Cover" in nodes
    if covering:
        _set_rgb(material, "APX_CoverColor", color)
    if "APX_Cover" in nodes:
        nodes["APX_Cover"].inputs[0].default_value = 1.0 if covering else 0.0
    node = nodes.get("APX_Color")
    if node is not None and node.outputs[0].is_linked:
        _set_rgb(material, "APX_Color", color)
        _set_rgb(material, "APX_Recolor", (1.0, 1.0, 1.0))
    else:  # the colour comes from the texture: multiply it
        _set_rgb(material, "APX_Recolor", (1.0, 1.0, 1.0) if covering else color)


def apply_controls(vehicle_id, controls):
    """Apply artist controls (dict) to one vehicle's realistic materials."""
    for material in vehicle_materials(vehicle_id):
        category = material.get("apx_category")
        nodes = material.node_tree.nodes
        bsdf = nodes.get("APX_BSDF")
        if "dirt" in controls and "APX_Dirt" in nodes:
            nodes["APX_Dirt"].outputs[0].default_value = controls["dirt"]
        if category == "paint":
            if "paint_color" in controls:
                _paint(material, controls["paint_color"], controls.get("paint_cover", False))
            if "finish" in controls and bsdf is not None:
                metallic, rough, coat, coat_rough, flake = PAINT_FINISHES[controls["finish"]]
                values = {"Metallic": controls.get("metallic", metallic), "Roughness": controls.get("roughness", rough),
                          "Coat Weight": controls.get("coat", coat), "Coat Roughness": coat_rough}
                for name, v in values.items():
                    if not bsdf.inputs[name].is_linked:
                        bsdf.inputs[name].default_value = v
                bump = nodes.get("APX_Flake")
                if bump is not None:
                    bump.inputs["Strength"].default_value = controls.get("flake", flake) * 0.5
                if "Coat Tint" in bsdf.inputs:
                    bsdf.inputs["Coat Tint"].default_value = (*controls.get("pearl_color", (1, 1, 1))[:3], 1.0)
        elif category == "paint_secondary" and "secondary_color" in controls:
            _paint(material, controls["secondary_color"], controls.get("paint_cover", False))
        elif category == "rim" and "wheel_color" in controls:
            _set_rgb(material, "APX_Color", controls["wheel_color"])
        elif category == "caliper" and "caliper_color" in controls:
            _set_rgb(material, "APX_Color", controls["caliper_color"])
        elif category in ("interior", "leather", "fabric") and "interior_color" in controls:
            _set_rgb(material, "APX_Recolor", controls["interior_color"])
        elif category == "carbon" and bsdf is not None and "carbon_gloss" in controls:
            bsdf.inputs["Coat Weight"].default_value = controls["carbon_gloss"]
        elif category in ("glass", "glass_tint"):
            if "glass_tint" in controls:
                _set_rgb(material, "APX_GlassTint", controls["glass_tint"])
            if "glass_opacity" in controls and "APX_GlassAlpha" in nodes:
                nodes["APX_GlassAlpha"].inputs[0].default_value = controls["glass_opacity"]
