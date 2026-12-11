# SPDX-License-Identifier: GPL-3.0-or-later
"""Blender side of road snapping, AI racing lines and spawn points."""
import math

import bpy
from mathutils import Matrix, Vector

from ..animation import drive, path_tools
from ..core import scene as vscene
from . import ai_line, build, roadline


def road_hits(context, selected=()):
    """hits(x, y) over the road surfaces, or None when there are none."""
    objects = build.road_objects(context.scene, selected)
    ground = context.scene.apex.ground
    if not objects and ground is not None and ground.type == "MESH":
        objects = [ground]
    context.view_layer.update()
    tree = build.road_tree(objects) if objects else None
    return build.hits_function(tree) if tree else None


def _write(context, curve, points, banks, spacing):
    """Replace the curve by editable Bezier points following the snapped line."""
    keep = ai_line.simplify(points, tolerance=0.12, spacing=spacing)
    world = [Vector(points[i]) for i in keep]
    curve.parent = None
    curve.matrix_world = Matrix.Identity(4)
    data = curve.data
    data.splines.clear()
    spline = data.splines.new("BEZIER")
    spline.bezier_points.add(len(world) - 1)
    for point, co, i in zip(spline.bezier_points, world, keep):
        point.co = co
        point.handle_left_type = point.handle_right_type = "AUTO"
        point.tilt = banks[i]
    data.twist_mode = "Z_UP"
    data.twist_smooth = 2.0
    data.use_path = True
    context.view_layer.update()
    return len(world)


def snap(context, curve, hits, settings, spacing=8.0, start_z=None, closed=None):
    """Project `curve` onto the road. The previous points are kept on the curve
    so that the snap can be undone."""
    path_tools.check(curve)
    if closed is None:
        closed = curve.data.splines[0].use_cyclic_u
    line = [tuple(p) for p in path_tools.polyline(curve, 24)]
    if "apx_unsnapped" not in curve:
        spline = curve.data.splines[0]
        curve["apx_unsnapped"] = [c for p in spline.bezier_points for c in (curve.matrix_world @ p.co)] \
            if spline.type == "BEZIER" else [c for p in line for c in p]
    points, banks, report = roadline.project(line, hits, settings, start_z)
    if not report["snapped"]:
        raise ValueError("No road under this path. Check the road surfaces (or select them first).")
    report["points"] = _write(context, curve, points, banks, spacing)
    curve.data.splines[0].use_cyclic_u = closed
    curve["apx_snapped"] = 1
    path_tools.refresh_markers(context, curve)
    return report


def unsnap(context, curve):
    saved = curve.get("apx_unsnapped")
    if not saved:
        raise ValueError("This path has not been snapped.")
    values = list(saved)
    closed = curve.data.splines[0].use_cyclic_u
    path_tools.set_points(curve, [Vector(values[i:i + 3]) for i in range(0, len(values), 3)], closed)
    for point in curve.data.splines[0].bezier_points:
        point.tilt = 0.0
    del curve["apx_unsnapped"]
    if "apx_snapped" in curve:
        del curve["apx_snapped"]
    path_tools.refresh_markers(context, curve)


def world_matrix(context):
    root = build.root_object(context.scene)
    context.view_layer.update()
    return root.matrix_world.copy() if root else Matrix.Identity(4)


def import_ai(context, path, col=None, start=0.0, end=1.0, reverse=False, tolerance=0.3, spacing=14.0,
              offset=0.0, bank=True, name="APX_AILine"):
    """An AI spline of the track as an editable Bezier path."""
    with open(path, "rb") as handle:
        line = ai_line.parse(handle.read())
    points = ai_line.portion(line.points, start, end)
    if reverse:
        points = points[::-1]
    if len(points) < 2:
        raise ValueError("That portion of the line is too short.")
    place = world_matrix(context)
    points = [tuple(place @ Vector(p)) for p in points]
    hits = road_hits(context) if bank else None
    if hits:
        settings = roadline.Settings(step=2.0, offset=offset, smoothing=8.0, max_step=1.5)
        snapped, banks, _report = roadline.project(points, hits, settings, start_z=points[0][2])
    else:
        snapped = [(x, y, z + offset) for x, y, z in points]
        banks = [0.0] * len(snapped)
    data = bpy.data.curves.new(name, "CURVE")
    data.dimensions = "3D"
    curve = bpy.data.objects.new(name, data)
    curve["apx_path"] = col["apx_id"] if col else ""
    context.scene.collection.objects.link(curve)
    keep = ai_line.simplify(snapped, tolerance=tolerance, spacing=spacing)
    spline = data.splines.new("BEZIER")
    spline.bezier_points.add(len(keep) - 1)
    for point, i in zip(spline.bezier_points, keep):
        point.co = snapped[i]
        point.handle_left_type = point.handle_right_type = "AUTO"
        point.tilt = banks[i]
    data.twist_mode = "Z_UP"
    data.use_path = True
    context.view_layer.update()
    path_tools.refresh_markers(context, curve)
    return curve, {"points": len(keep), "length": path_tools.length_of(curve), "source_points": len(points)}


def spawns(context):
    """{label: object} of the world's start, pit and hotlap markers."""
    col = build.root_collection(context.scene)
    if col is None:
        return {}
    return {o["apx_spawn"]: o for o in col.all_objects if o.get("apx_spawn")}


def place_car(context, col, position, forward, bank=0.0):
    """Stand the car at `position` heading along `forward`, its left side raised
    by `bank` radians. Only CTRL_Master is touched; keys on it are removed, as a
    path or a hand drive would replace them."""
    rig = vscene.rig_of(col)
    if rig is None:
        raise ValueError("Create the car's rig first.")
    from ..animation import keys

    drive.detach_path(col)
    keys.remove(rig, lambda p: p.startswith('pose.bones["CTRL_Master"]'))
    drive.recentre(context, col)
    rig = vscene.rig_of(col)
    forward = Vector(forward).normalized()
    side = Vector((0, 0, 1)).cross(forward)  # the car faces -Y with +X to its left
    if side.length < 1e-6:
        raise ValueError("The direction points straight up.")
    side.normalize()
    side = Matrix.Rotation(bank, 3, forward) @ side
    up = side.cross(-forward)
    world = Matrix((side, -forward, up)).transposed().to_4x4()
    world.translation = Vector(position)
    context.view_layer.update()
    bone = rig.pose.bones["CTRL_Master"]
    rest = rig.data.bones["CTRL_Master"].matrix_local
    bone.rotation_mode = "XYZ"
    # CTRL_Master has no parent: pose basis = rest^-1 @ wanted pose-space matrix
    basis = rest.inverted() @ rig.matrix_world.inverted() @ world @ rest
    bone.location = basis.to_translation()
    bone.rotation_euler = basis.to_euler("XYZ")
    context.view_layer.update()
    return world


def place_on_road(context, col, position, forward, hits=None):
    """`place_car`, resting on the road under `position` with its slope and bank."""
    hits = hits or road_hits(context)
    position, forward = Vector(position), Vector(forward)
    forward.z = 0.0
    forward.normalize()
    bank = 0.0
    if hits:
        def height(p, near, reach=3.0):
            found = [z for z, up in hits(p.x, p.y) if up > 0.5 and abs(z - near) < reach]
            return min(found, key=lambda z: abs(z - near)) if found else None

        found = height(position, position.z)
        position.z = position.z if found is None else found
        ahead, behind = (height(position + forward * d, position.z, 1.0) for d in (1.3, -1.3))
        left = Vector((0, 0, 1)).cross(forward)
        zl, zr = (height(position + left * d, position.z, 1.0) for d in (0.8, -0.8))
        if zl is not None and zr is not None:
            bank = math.atan2(zl - zr, 1.6)
        if ahead is not None and behind is not None:
            forward = Vector((forward.x, forward.y, (ahead - behind) / 2.6)).normalized()
    place_car(context, col, position, forward, bank)
    return position
