# SPDX-License-Identifier: GPL-3.0-or-later
"""A still of one vehicle with its real materials, in a throwaway scene."""
import math

import bpy
from mathutils import Vector

from ..core import scene as vscene

CACHE_LIMIT = 200 * 1024 * 1024


def render(context, col, path, size=(480, 270), samples=16):
    """Render `col` three-quarter front into `path`. The open scene, its
    cameras and lights are not touched."""
    data = vscene.get_data(col)
    lo, hi = (Vector(v) for v in data.get("bounds", [[-1, -2.2, 0], [1, 2.2, 1.4]]))
    rig = vscene.rig_of(col)
    base = rig.matrix_world.copy() if rig else None
    centre, extent = (lo + hi) / 2, max(hi - lo)
    scene = bpy.data.scenes.new("APX_Preview")
    made = []
    try:
        scene.collection.children.link(col)
        world = bpy.data.worlds.new("APX_Preview")
        made.append((bpy.data.worlds, world))
        world.use_nodes = True
        background = world.node_tree.nodes["Background"]
        background.inputs["Color"].default_value = (0.22, 0.23, 0.25, 1.0)
        background.inputs["Strength"].default_value = 1.0
        scene.world = world

        def add(name, data_block, location, aim):
            obj = bpy.data.objects.new(name, data_block)
            scene.collection.objects.link(obj)
            location, aim = Vector(location), Vector(aim)
            if base is not None:
                location, aim = base @ location, base @ aim
            obj.location = location
            obj.rotation_euler = (aim - location).to_track_quat("-Z", "Y").to_euler()
            made.append((bpy.data.objects, obj))
            return obj

        camera = bpy.data.cameras.new("APX_Preview")
        camera.lens = 70
        scene.camera = add("APX_PreviewCam", camera, centre + Vector((0.78, -1.0, 0.34)) * extent * 1.75, centre)
        made.append((bpy.data.cameras, camera))
        for i, (offset, energy) in enumerate((((1.0, -0.7, 1.3), 3.5), ((-1.2, -0.2, 0.8), 1.5),
                                               ((0.0, 1.2, 1.0), 2.0))):
            sun = bpy.data.lights.new(f"APX_PreviewSun{i}", "SUN")
            sun.energy, sun.angle = energy, math.radians(20)
            add(sun.name, sun, centre + Vector(offset) * extent, centre)
            made.append((bpy.data.lights, sun))
        scene.render.engine = "BLENDER_EEVEE"
        scene.eevee.taa_render_samples = samples
        scene.render.resolution_x, scene.render.resolution_y = size
        scene.render.resolution_percentage = 100
        scene.render.image_settings.file_format = "PNG"
        scene.render.filepath = str(path)
        bpy.ops.render.render(write_still=True, scene=scene.name)
    finally:
        bpy.data.scenes.remove(scene)
        for owner, block in sorted(made, key=lambda pair: pair[0] != bpy.data.objects):  # objects first
            owner.remove(block)
    return path


def trim(folder, limit=CACHE_LIMIT):
    """Delete the oldest previews once the cache is over its size limit."""
    files = sorted(folder.glob("*.png"), key=lambda p: p.stat().st_mtime, reverse=True)
    total = 0
    for f in files:
        total += f.stat().st_size
        if total > limit:
            f.unlink()
