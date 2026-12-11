# SPDX-License-Identifier: GPL-3.0-or-later
"""Day and night starting points for a world: one sun, one sky, optional lamps.

Everything created is an ordinary Blender light or world the artist can edit.
"""
import math

import bpy
from mathutils import Vector

from ..style_lab import toon
from . import build, materials

SKY = "APX_Sky"
SUN = "APX_Sun"
LIGHTS = "Apex World Lighting"

# sun: (energy, colour, elevation deg, azimuth deg, angle deg); sky: (zenith, horizon, strength)
PRESETS = {
    "DAYLIGHT": {"label": "Daylight", "sun": (4.0, (1.0, 0.95, 0.88), 48, 130, 0.5),
                 "sky": ((0.18, 0.36, 0.75), (0.62, 0.72, 0.85), 1.0), "night": 0.0, "wet": 0.0, "exposure": 0.0},
    "SUNSET": {"label": "Sunset", "sun": (3.0, (1.0, 0.45, 0.18), 8, 250, 1.2),
               "sky": ((0.08, 0.10, 0.28), (0.95, 0.42, 0.18), 0.8), "night": 0.35, "wet": 0.0, "exposure": 0.0},
    "OVERCAST": {"label": "Overcast", "sun": (0.8, (0.85, 0.88, 0.95), 60, 130, 20.0),
                 "sky": ((0.45, 0.48, 0.52), (0.6, 0.62, 0.65), 1.1), "night": 0.0, "wet": 0.0, "exposure": 0.0},
    "NIGHT": {"label": "Night", "sun": (0.12, (0.55, 0.68, 1.0), 38, 200, 0.5),
              "sky": ((0.006, 0.01, 0.03), (0.025, 0.032, 0.062), 1.0), "night": 1.0, "wet": 0.0, "exposure": 0.0},
    "NIGHT_RAIN": {"label": "Night Rain", "sun": (0.025, (0.55, 0.65, 0.9), 38, 200, 5.0),
                   "sky": ((0.006, 0.008, 0.014), (0.02, 0.023, 0.032), 1.0), "night": 1.0, "wet": 1.0,
                   "exposure": 0.0},
}


def _collection(scene, create=True):
    col = next((c for c in scene.collection.children if c.get("apx_lighting")), None)
    if col is None and create:
        col = bpy.data.collections.new(LIGHTS)
        col["apx_lighting"] = 1
        scene.collection.children.link(col)
    return col


def _sky(scene, settings, hdri, strength):
    world = bpy.data.worlds.get(SKY) or bpy.data.worlds.new(SKY)
    world.use_nodes = True
    tree = world.node_tree
    tree.nodes.clear()
    out = tree.nodes.new("ShaderNodeOutputWorld")
    background = tree.nodes.new("ShaderNodeBackground")
    background.name = "APX_Background"
    tree.links.new(background.outputs[0], out.inputs[0])
    zenith, horizon, power = settings
    background.inputs["Strength"].default_value = power * strength
    if hdri:
        env = tree.nodes.new("ShaderNodeTexEnvironment")
        env.image = bpy.data.images.load(hdri, check_existing=True)
        tree.links.new(env.outputs[0], background.inputs["Color"])
    else:
        coords = tree.nodes.new("ShaderNodeTexCoord")
        split = tree.nodes.new("ShaderNodeSeparateXYZ")
        tree.links.new(coords.outputs["Generated"], split.inputs[0])
        ramp = tree.nodes.new("ShaderNodeValToRGB")
        tree.links.new(split.outputs["Z"], ramp.inputs[0])
        ramp.color_ramp.elements[0].position, ramp.color_ramp.elements[0].color = 0.0, (*horizon, 1.0)
        ramp.color_ramp.elements[1].position, ramp.color_ramp.elements[1].color = 0.45, (*zenith, 1.0)
        tree.links.new(ramp.outputs[0], background.inputs["Color"])
    scene.world = world


def apply(scene, name, hdri="", ambient=1.0, wet=None):
    """Apply a preset. The previous world and exposure are remembered."""
    preset = PRESETS[name]
    if "apx_light_before" not in scene:
        scene["apx_light_before"] = {"world": scene.world.name if scene.world else "",
                                     "exposure": scene.view_settings.exposure}
    _sky(scene, preset["sky"], hdri, ambient)
    energy, colour, elevation, azimuth, angle = preset["sun"]
    folder = _collection(scene)
    sun = next((o for o in folder.objects if o.get("apx_sun")), None)
    if sun is None:
        data = bpy.data.lights.new(SUN, "SUN")
        sun = bpy.data.objects.new(SUN, data)
        sun["apx_sun"] = 1
        folder.objects.link(sun)
    sun.data.energy, sun.data.color, sun.data.angle = energy, colour, math.radians(angle)
    sun.rotation_euler = (math.radians(90 - elevation), 0.0, math.radians(azimuth))
    scene.view_settings.exposure = preset["exposure"]
    if preset["night"] > 0.5 and int(scene.eevee.shadow_pool_size) < 1024:
        scene["apx_light_before"] = {**scene["apx_light_before"].to_dict(),
                                     "shadow_pool": scene.eevee.shadow_pool_size}
        scene.eevee.shadow_pool_size = "1024"  # many lamps overflow the default
    materials.set_night(preset["night"])
    materials.set_cutout_shadows(preset["night"] <= 0.5)
    materials.set_wet(preset["wet"] if wet is None else wet)
    toon.set_ambience(name)
    scene["apx_light_preset"] = name


def remove(scene):
    folder = _collection(scene, create=False)
    if folder is not None:
        for obj in list(folder.objects):
            if obj.type == "LIGHT" and (obj.get("apx_sun") or obj.get("apx_lamp")):
                data = obj.data
                bpy.data.objects.remove(obj)
                if data.users == 0:
                    bpy.data.lights.remove(data)
        for obj in list(folder.objects):
            scene.collection.objects.link(obj)
        bpy.data.collections.remove(folder)
    before = scene.get("apx_light_before")
    if before:
        scene.world = bpy.data.worlds.get(before["world"])
        scene.view_settings.exposure = before["exposure"]
        if "shadow_pool" in before:
            scene.eevee.shadow_pool_size = before["shadow_pool"]
        del scene["apx_light_before"]
    sky = bpy.data.worlds.get(SKY)
    if sky is not None and sky.users == 0:
        bpy.data.worlds.remove(sky)
    materials.set_night(0.0)
    materials.set_cutout_shadows(True)
    materials.set_wet(0.0)
    toon.set_ambience("")
    if "apx_light_preset" in scene:
        del scene["apx_light_preset"]


def _add_lamp(scene, position, power, colour, radius=0.25):
    data = bpy.data.lights.new("APX_Lamp", "POINT")
    data.energy, data.color, data.shadow_soft_size = power, colour, radius
    data.use_custom_distance, data.cutoff_distance = True, 45.0
    obj = bpy.data.objects.new("APX_Lamp", data)
    obj.location = position
    obj["apx_lamp"] = 1
    _collection(scene).objects.link(obj)
    return obj


def lamp_candidates(scene, centre, radius):
    """Places that look like lamps (by the track's own naming) near `centre`,
    nearest first. This is a guess from names, nothing more."""
    found = []
    for obj in build.world_objects(scene, "Lights"):
        corners = [obj.matrix_world @ Vector(c) for c in obj.bound_box]
        middle = sum(corners, Vector()) / 8
        top = max(c.z for c in corners)
        if (middle.xy - centre.xy).length > radius:
            continue
        place = Vector((middle.x, middle.y, top - 0.3))
        if all((place - other).length > 3.0 for other in found):  # one lamp per cluster
            found.append(place)
    return sorted(found, key=lambda p: (p - centre).length)


def add_lamps(scene, positions, power=600.0, colour=(1.0, 0.78, 0.52), limit=48):
    clear_lamps(scene)
    for place in positions[:limit]:
        _add_lamp(scene, place, power, colour)
    return min(len(positions), limit)


def clear_lamps(scene):
    folder = _collection(scene, create=False)
    if folder is None:
        return 0
    lamps = [o for o in folder.objects if o.get("apx_lamp")]
    for obj in lamps:
        data = obj.data
        bpy.data.objects.remove(obj)
        if data.users == 0:
            bpy.data.lights.remove(data)
    return len(lamps)
