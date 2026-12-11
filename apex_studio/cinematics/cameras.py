# SPDX-License-Identifier: GPL-3.0-or-later
"""Camera presets and procedural studio lighting.

Each camera has a target empty it always looks at. Cameras that travel with the
car copy its position and heading through a follow empty, so offsets stay
editable by moving the camera in local space.
"""
import math

import bpy
from mathutils import Vector

from ..animation import keys
from ..core import scene as vscene

# name: (label, offset, target, lens, mode); offsets in car space (-Y forward, +X left)
# mode: CHASE follows position+heading, STATIC stays put and tracks, ORBIT circles
PRESETS = {
    "FRONT_ROLLING": ("Front Rolling", (1.6, -5.5, 0.9), (0, -0.5, 0.6), 60, "CHASE"),
    "REAR_ROLLING": ("Rear Rolling", (-1.6, 5.5, 1.0), (0, 0.5, 0.6), 55, "CHASE"),
    "SIDE_ROLLING": ("Side Rolling", (7.0, 0.0, 0.9), (0, 0, 0.6), 65, "CHASE"),
    "CHASE": ("Chase", (0.0, 6.5, 1.9), (0, -1.0, 0.8), 40, "CHASE"),
    "LOW_BUMPER": ("Low Bumper", (1.0, -3.4, 0.25), (0, -1.2, 0.45), 28, "CHASE"),
    "WHEEL": ("Wheel Close-up", (2.2, -2.2, 0.45), "wheel", 70, "CHASE"),
    "INTERIOR": ("Interior", "cabin", (0.1, -1.5, 0.9), 20, "CHASE"),
    "DRIVER": ("Driver POV", "driver", (0.36, -4.0, 0.9), 22, "CHASE"),
    "DASHBOARD": ("Dashboard", (0.1, 0.35, 1.1), (0.25, -0.6, 0.85), 30, "CHASE"),
    "ORBIT": ("Orbit", (5.5, -3.0, 1.6), (0, 0, 0.55), 55, "ORBIT"),
    "ROADSIDE": ("Roadside", (5.0, -14.0, 1.1), (0, 0, 0.6), 70, "STATIC"),
    "SHOWROOM": ("Showroom", (4.4, -5.2, 1.7), (0, 0, 0.55), 60, "STATIC"),
    "DRIFT_TRACKING": ("Drift Tracking", (9.0, -9.0, 3.5), (0, 0, 0.5), 50, "STATIC"),
}


def _empty(name, location, collection, parent=None):
    obj = bpy.data.objects.new(name, None)
    obj.empty_display_size = 0.2
    collection.objects.link(obj)
    obj.location = location
    obj.parent = parent
    return obj


def _driver_position(col):
    data = vscene.get_data(col)
    wheel = data.get("movables", {}).get("steering_wheel")
    if wheel:
        p = wheel["pivot"]
        return (p[0], p[1] + 0.52, p[2] + 0.23)
    lo, hi = data["bounds"]
    return (0.36, 0.25, hi[2] * 0.85)


def create(context, col, preset):
    """Add the preset camera to the vehicle's Cameras collection and make it active."""
    label, offset, target, lens, mode = PRESETS[preset]
    data = vscene.get_data(col)
    vid = col["apx_id"]
    folder = vscene.child_collection(col, "Cameras", vid)
    if offset == "driver":
        offset = _driver_position(col)
    elif offset == "cabin":  # between the seats, just behind the driver's head
        driver = _driver_position(col)
        offset = (-0.1, driver[1] + 0.2, driver[2] + 0.08)
    if target == "wheel":
        wheel = data["wheels"]["FL"]["center"]
        target = tuple(wheel)
        offset = (wheel[0] + 1.7, wheel[1] - 1.4, wheel[2] + 0.15)
    camera = bpy.data.cameras.new(f"APX_{label}.{vid}")
    camera.lens = lens
    camera.clip_start = 0.02
    obj = bpy.data.objects.new(camera.name, camera)
    obj["apx_camera"], obj["apx_id"] = preset, vid
    folder.objects.link(obj)

    rig = vscene.rig_of(col)
    follow = None
    if rig is not None and mode != "STATIC":
        follow = _empty(f"APX_Follow.{label}.{vid}", (0, 0, 0), folder)
        con = follow.constraints.new("COPY_LOCATION")
        con.target, con.subtarget = rig, "CTRL_Drift"
        turn = follow.constraints.new("COPY_ROTATION")
        # follow the direction of travel, not the drift yaw, and ignore tilt
        turn.target, turn.subtarget = rig, "CTRL_Master"
        turn.use_x = turn.use_y = False
        folder_obj = follow
    else:
        folder_obj = None
    aim = _empty(f"APX_Target.{label}.{vid}", target, folder, folder_obj)
    if mode == "STATIC" and rig is not None:
        aim.location = target
        con = aim.constraints.new("COPY_LOCATION")
        con.target, con.subtarget = rig, "CTRL_Drift"
        con.use_offset = True
    obj.parent = folder_obj
    obj.location = offset
    if mode == "STATIC" and rig is not None:
        context.view_layer.update()
        master = rig.matrix_world @ rig.pose.bones["CTRL_Drift"].head
        ground = master.z - (rig.matrix_world @ rig.data.bones["CTRL_Drift"].head_local).z
        ground += rig.matrix_world.translation.z
        obj.location = Vector(offset) + Vector((master.x, master.y, ground))
    track = obj.constraints.new("TRACK_TO")
    track.target = aim
    track.track_axis, track.up_axis = "TRACK_NEGATIVE_Z", "UP_Y"
    if mode == "ORBIT":
        pivot = _empty(f"APX_Orbit.{vid}", (0, 0, 0), folder, follow)
        obj.parent = pivot
        scene = context.scene
        keys.write(pivot, "rotation_euler", [scene.frame_start, scene.frame_end], [0.0, 2 * math.pi], index=2)
    camera.dof.focus_object = aim
    camera.dof.aperture_fstop = 2.8
    context.scene.camera = obj
    return obj


def set_shake(camera, strength):
    """Deterministic handheld shake via the camera's lens shift."""
    data = camera.data
    for path, phase in (("shift_x", 0.0), ("shift_y", 2.1)):
        data.driver_remove(path)
        if strength > 0:
            driver = data.driver_add(path).driver
            amount = strength * 0.004
            driver.expression = (f"{amount:.6f}*(sin(frame*1.31+{phase})+0.6*sin(frame*2.77+{phase * 2})"
                                 f"+0.4*sin(frame*5.13+{phase * 3}))")


def set_smoothing(context, camera, frames):
    """Lag the follow motion: bake the follow empty with a trailing average."""
    follow = camera.parent
    while follow is not None and not follow.name.startswith("APX_Follow"):
        follow = follow.parent
    if follow is None:
        raise ValueError("This camera does not follow the car.")
    scene = context.scene
    current = scene.frame_current
    frames_range = list(range(scene.frame_start, scene.frame_end + 1))
    for con in follow.constraints:
        con.mute = False
    follow.animation_data_clear()
    if frames <= 0:
        return
    samples = []
    for f in frames_range:
        scene.frame_set(f)
        matrix = follow.matrix_world
        samples.append((matrix.translation.copy(), matrix.to_euler().z))
    yaws = []
    for _p, a in samples:
        if yaws:
            a += round((yaws[-1] - a) / (2 * math.pi)) * 2 * math.pi
        yaws.append(a)
    for con in follow.constraints:
        con.mute = True
    for axis in range(3):
        values = [sum(samples[j][0][axis] for j in range(max(0, i - frames), i + 1)) / (i - max(0, i - frames) + 1)
                  for i in range(len(samples))]
        keys.write(follow, "location", frames_range, values, index=axis)
    smooth = [sum(yaws[max(0, i - frames):i + 1]) / (i - max(0, i - frames) + 1) for i in range(len(yaws))]
    keys.write(follow, "rotation_euler", frames_range, smooth, index=2)
    scene.frame_set(current)


# ---- studio ------------------------------------------------------------------

STUDIO = {
    # name: (location, power, size, colour)
    "key": ((4.5, -5.0, 4.5), 450, 4.0, (1.0, 0.96, 0.92)),
    "fill": ((-6.0, -2.0, 2.5), 160, 5.0, (0.85, 0.9, 1.0)),
    "rim": ((-2.0, 6.0, 3.5), 380, 2.5, (1.0, 1.0, 1.0)),
    "strip": ((0.0, 0.0, 4.2), 220, 7.0, (1.0, 1.0, 1.0)),
}


def remove_studio():
    col = bpy.data.collections.get("APX_Studio")
    if col is None:
        return
    for obj in list(col.objects):
        vscene.remove_object(obj)
    bpy.data.collections.remove(col)


def studio(context, floor=True, wet=False, hdri="", brightness=1.0):
    """Create or replace a neutral studio: area lights, floor and world."""
    remove_studio()
    scene = context.scene
    col = bpy.data.collections.new("APX_Studio")
    scene.collection.children.link(col)
    for name, (location, power, size, colour) in STUDIO.items():
        light = bpy.data.lights.new(f"APX_{name}", "AREA")
        light.energy, light.color = power * brightness, colour
        light.shape = "RECTANGLE"
        light.size, light.size_y = size, size * (0.18 if name == "strip" else 0.6)
        obj = bpy.data.objects.new(light.name, light)
        obj.location = location
        obj.rotation_euler = Vector(location).to_track_quat("Z", "Y").to_euler()
        col.objects.link(obj)
    sun = bpy.data.lights.new("APX_sun", "SUN")  # keeps cars lit when they drive away
    sun.energy, sun.angle = 1.1 * brightness, 0.2
    obj = bpy.data.objects.new(sun.name, sun)
    obj.rotation_euler = (0.75, 0.0, 0.7)
    col.objects.link(obj)
    if floor:
        mesh = bpy.data.meshes.new("APX_Floor")
        r = 250
        mesh.from_pydata([(-r, -r, 0), (r, -r, 0), (r, r, 0), (-r, r, 0)], [], [(0, 1, 2, 3)])
        material = bpy.data.materials.get("APX_Floor") or bpy.data.materials.new("APX_Floor")
        material.use_nodes = True
        bsdf = next(n for n in material.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
        bsdf.inputs["Base Color"].default_value = (0.02, 0.02, 0.022, 1) if wet else (0.16, 0.16, 0.17, 1)
        bsdf.inputs["Roughness"].default_value = 0.04 if wet else 0.42
        bsdf.inputs["Coat Weight"].default_value = 1.0 if wet else 0.0
        mesh.materials.append(material)
        col.objects.link(bpy.data.objects.new("APX_Floor", mesh))
    world = bpy.data.worlds.get("APX_World") or bpy.data.worlds.new("APX_World")
    world.use_nodes = True
    tree = world.node_tree
    tree.nodes.clear()
    out = tree.nodes.new("ShaderNodeOutputWorld")
    background = tree.nodes.new("ShaderNodeBackground")
    tree.links.new(background.outputs[0], out.inputs[0])
    if hdri:
        env = tree.nodes.new("ShaderNodeTexEnvironment")
        env.image = bpy.data.images.load(hdri, check_existing=True)
        tree.links.new(env.outputs[0], background.inputs[0])
        background.inputs[1].default_value = brightness
    else:
        coords = tree.nodes.new("ShaderNodeTexCoord")
        sep = tree.nodes.new("ShaderNodeSeparateXYZ")
        tree.links.new(coords.outputs["Generated"], sep.inputs[0])
        ramp = tree.nodes.new("ShaderNodeValToRGB")
        stops = ramp.color_ramp.elements
        stops[0].position, stops[0].color = 0.0, (0.12, 0.12, 0.13, 1)
        stops[1].position, stops[1].color = 1.0, (0.5, 0.55, 0.66, 1)
        ramp.color_ramp.elements.new(0.08).color = (0.7, 0.72, 0.76, 1)
        tree.links.new(sep.outputs["Z"], ramp.inputs[0])
        tree.links.new(ramp.outputs[0], background.inputs[0])
        background.inputs[1].default_value = 0.8 * brightness
    scene.world = world
    return col
