# SPDX-License-Identifier: GPL-3.0-or-later
"""VehicleAsset -> Blender objects in an organised vehicle collection."""
from dataclasses import asdict

import bpy
import numpy as np

from ..core import scene as vscene
from ..core.vehicle import MaterialSpec
from ..materials import pbr


def _mesh_object(name, mesh, origin):
    me = bpy.data.meshes.new(name)
    positions = np.ascontiguousarray(mesh.positions - origin, dtype=np.float32)
    tris = np.ascontiguousarray(mesh.triangles, dtype=np.int32)
    me.vertices.add(len(positions))
    me.vertices.foreach_set("co", positions.ravel())
    me.loops.add(tris.size)
    me.loops.foreach_set("vertex_index", tris.ravel())
    me.polygons.add(len(tris))
    me.polygons.foreach_set("loop_start", np.arange(0, tris.size, 3, dtype=np.int32))
    corner = tris.ravel()
    for uv_name, uv in mesh.uvs:
        layer = me.uv_layers.new(name=uv_name, do_init=False)
        if layer is not None:
            layer.uv.foreach_set("vector", np.ascontiguousarray(uv[corner], dtype=np.float32).ravel())
    me.update(calc_edges=True)
    me.validate(clean_customdata=False)
    if mesh.normals is not None and len(me.vertices) == len(mesh.normals):
        me.polygons.foreach_set("use_smooth", np.ones(len(me.polygons), dtype=bool))
        me.normals_split_custom_set_from_vertices(mesh.normals.astype(np.float32))
    return bpy.data.objects.new(name, me)


def set_weights(obj, weights):
    """Store each vertex's share of the moving part in the 'apx_part' group."""
    group = obj.vertex_groups.get("apx_part") or obj.vertex_groups.new(name="apx_part")
    rounded = np.round(np.clip(weights, 0.0, 1.0), 2)
    for value in np.unique(rounded):
        group.add(np.flatnonzero(rounded == value).tolist(), float(value), "REPLACE")


def _origin_for(asset, mesh):
    if mesh.wheel and mesh.wheel in asset.wheels:
        return np.array(asset.wheels[mesh.wheel].center)
    if mesh.movable and mesh.movable in asset.movables and mesh.weights is None:
        return np.array(asset.movables[mesh.movable].pivot)
    if len(mesh.positions):
        return (mesh.positions.min(0) + mesh.positions.max(0)) / 2
    return np.zeros(3)


def build(asset, context, progress=None):
    """Create the vehicle in the current scene and return its collection."""
    vid = vscene.new_id()
    root = bpy.data.collections.new(f"APEX_{asset.display_name}.{vid}")
    context.scene.collection.children.link(root)
    root["apx_id"] = vid

    materials = {}
    total = len(asset.materials) + len(asset.meshes)
    done = 0
    for key, spec in asset.materials.items():
        materials[key] = pbr.create(spec, asset.textures, vid, asset.diagnostics)
        done += 1
        if progress:
            progress(done / total)

    for mesh in asset.meshes:
        if not len(mesh.triangles):
            continue
        origin = _origin_for(asset, mesh)
        obj = _mesh_object(f"{mesh.name}.{vid}", mesh, origin)
        obj.location = tuple(origin)
        if mesh.material not in materials:
            materials[mesh.material] = pbr.create(MaterialSpec(mesh.material), {}, vid)
        obj.data.materials.append(materials[mesh.material])
        obj["apx_id"] = vid
        obj["apx_role"] = mesh.role
        obj["apx_wheel"] = mesh.wheel
        obj["apx_movable"] = mesh.movable
        obj["apx_source"] = mesh.node_path[-200:]
        if mesh.weights is not None and mesh.movable:
            set_weights(obj, mesh.weights)
        obj["apx_lit"] = 0.0
        obj["apx_heat"] = 0.0
        vscene.child_collection(root, vscene.SUBCOLLECTIONS.get(mesh.role, "Geometry/Body"), vid).objects.link(obj)
        if not mesh.visible:
            obj.hide_set(True)
            obj.hide_render = True
        done += 1
        if progress:
            progress(done / total)

    lo, hi = asset.bounds()
    vscene.set_data(root, {
        "version": 1,
        "source_game": asset.source_game,
        "vehicle_id": asset.vehicle_id,
        "display_name": asset.display_name,
        "manufacturer": asset.manufacturer,
        "model": asset.model,
        "year": asset.year,
        "skin": asset.skin,
        "lod": asset.lod,
        "wheels": {k: asdict(w) for k, w in asset.wheels.items()},
        "movables": {k: asdict(m) for k, m in asset.movables.items()},
        "exhausts": [list(e) for e in asset.exhaust_locations],
        "paint_options": [[n, list(c)] for n, c in asset.paint_options],
        "steering_ratio": asset.steering_ratio,
        "max_steer": asset.max_steer,
        "bounds": [list(map(float, lo)), list(map(float, hi))],
        "report": asset.diagnostics.lines(),
        "anchors": {k: [float(x) for x in v] for k, v in asset.anchors.items()},
        "transmission": asset.transmission,
        "engine": asset.engine,
        "rig_version": 2,
    })
    return root
