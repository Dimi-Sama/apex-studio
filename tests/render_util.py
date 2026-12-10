"""Minimal studio for visual checks (used by tests, not shipped)."""
import math

import bpy
from mathutils import Vector


def studio(samples=48):
    scene = bpy.context.scene
    world = scene.world or bpy.data.worlds.new("w")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes["Background"]
    bg.inputs[0].default_value = (0.35, 0.37, 0.42, 1.0)
    bg.inputs[1].default_value = 0.7
    for name, loc, energy, size in (("key", (4, -5, 5), 500, 4), ("fill", (-6, -1, 3), 200, 5),
                                    ("rim", (0, 6, 4), 400, 3), ("top", (0, 0, 5), 150, 8)):
        light = bpy.data.lights.new(name, "AREA")
        light.energy, light.size = energy, size
        obj = bpy.data.objects.new(name, light)
        scene.collection.objects.link(obj)
        obj.location = loc
        obj.rotation_euler = Vector(loc).to_track_quat("Z", "Y").to_euler()
    me = bpy.data.meshes.new("floor")
    me.from_pydata([(-300, -300, 0), (300, -300, 0), (300, 300, 0), (-300, 300, 0)], [], [(0, 1, 2, 3)])
    floor = bpy.data.objects.new("floor", me)
    scene.collection.objects.link(floor)
    mat = bpy.data.materials.new("floor")
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (0.18, 0.18, 0.19, 1)
    bsdf.inputs["Roughness"].default_value = 0.35
    me.materials.append(mat)
    sun = bpy.data.lights.new("sun", "SUN")
    sun.energy = 2.2
    obj = bpy.data.objects.new("sun", sun)
    obj.rotation_euler = (0.75, 0.0, 0.7)
    scene.collection.objects.link(obj)
    scene.render.engine = "BLENDER_EEVEE"
    scene.eevee.taa_render_samples = samples
    scene.render.resolution_x, scene.render.resolution_y = 960, 540


def camera(location, target=(0, 0, 0.55), lens=55):
    scene = bpy.context.scene
    cam = scene.camera
    if cam is None:
        cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
        scene.collection.objects.link(cam)
        scene.camera = cam
    cam.location = location
    cam.data.lens = lens
    cam.rotation_euler = (Vector(location) - Vector(target)).to_track_quat("Z", "Y").to_euler()
    return cam


def render(path):
    bpy.context.scene.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)
