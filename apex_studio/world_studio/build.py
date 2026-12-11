# SPDX-License-Identifier: GPL-3.0-or-later
"""Track index -> Blender objects in the "Apex World" collection.

`build` is a generator so that a modal operator can show progress and cancel;
everything it creates is tagged `apx_world` and only that is ever removed.
"""
import hashlib
import json
import math
import time

import bpy
import numpy as np
from mathutils import Matrix, Vector

from ..core import scene as vscene
from ..materials import pbr
from . import index as indexing
from . import materials, textures

ROOT_COLLECTION = "Apex World"
ROOT_OBJECT = "APX_World"


def root_collection(scene):
    return next((c for c in scene.collection.children_recursive if c.get("apx_world") and "apx_data" in c), None)


def data_of(scene):
    col = root_collection(scene)
    return json.loads(col["apx_data"]) if col else {}


def root_object(scene):
    col = root_collection(scene)
    return next((o for o in col.objects if o.get("apx_world_root")), None) if col else None


def world_objects(scene, category=None):
    col = root_collection(scene)
    if col is None:
        return []
    return [o for o in col.all_objects
            if o.get("apx_world") and (category is None or o.get("apx_category") == category)]


def road_objects(scene, selected=()):
    """What road snapping uses: the chosen meshes, else the track's drivable
    surfaces, else whatever was sorted into Road."""
    chosen = [o for o in selected if o.type == "MESH"]
    if chosen:
        return chosen
    meshes = [o for o in world_objects(scene) if o.type == "MESH"]
    return [o for o in meshes if o.get("apx_surface") == "road"] or \
        [o for o in meshes if o.get("apx_category") == "Road"]


def _collection(parent, name, world_id):
    for child in parent.children:
        if child.get("apx_world") == world_id and child.get("apx_name") == name:
            return child
    child = bpy.data.collections.new(name)
    child["apx_world"], child["apx_name"] = world_id, name
    parent.children.link(child)
    return child


def remove(scene):
    """Delete every Apex World item. Objects the user added to these
    collections are moved to the scene collection, never deleted."""
    col = root_collection(scene)
    if col is None:
        return 0
    removed, kept = 0, []
    collections = [col, *col.children_recursive]
    for obj in list(col.all_objects):
        if obj.get("apx_world"):
            data = obj.data
            bpy.data.objects.remove(obj)
            removed += 1
            if data is not None and data.users == 0:
                {bpy.types.Mesh: bpy.data.meshes, bpy.types.PointLight: bpy.data.lights,
                 bpy.types.SunLight: bpy.data.lights, bpy.types.Curve: bpy.data.curves}.get(
                    type(data), bpy.data.meshes).remove(data)
        else:
            kept.append(obj)
    for obj in kept:
        if obj.name not in scene.collection.objects:
            scene.collection.objects.link(obj)
    for child in reversed(collections):
        if child.get("apx_world"):
            bpy.data.collections.remove(child)
    # materials that styles or the user made from ours are only removed once unused
    for _round in range(2):
        for material in list(bpy.data.materials):
            if material.get("apx_world") and material.users <= (1 if material.use_fake_user else 0):
                bpy.data.materials.remove(material)
    for image in list(bpy.data.images):
        if image.get("apx_world") and image.users == 0:
            bpy.data.images.remove(image)
    return removed


def _external_texture(folder, name):
    for sub in ("texture", "textures", "skins/default"):
        path = folder / sub / name
        if path.is_file():
            return path
    return None


class _Images:
    def __init__(self, world_id, limit, track_folder, report):
        self.world_id, self.limit, self.folder, self.report = world_id, limit, track_folder, report
        self.cache = {}
        self.bytes = 0

    def get(self, data, entry, name, non_color):
        offset, size, width, height, ident = entry
        key = (ident, non_color)
        if key in self.cache:
            return self.cache[key]
        blob = data[offset:offset + size]
        if not size:  # not embedded: look beside the track
            path = _external_texture(self.folder, name)
            if path is None:
                self.report["missing_textures"].append(name)
                self.cache[key] = None
                return None
            blob = path.read_bytes()
        image = self._load(blob, name, non_color)
        if image is None:
            self.report["warnings"].append(f"texture {name} could not be decoded")
        else:
            self.bytes += textures.memory(*image.size)
        self.cache[key] = image
        return image

    def _load(self, blob, name, non_color):
        smaller = textures.shrink_dds(blob, self.limit)
        if smaller is not None:
            blob = smaller
        from ..importers.assetto_corsa.importer import texture_ext

        stem = "".join(c if c.isalnum() or c in "-_." else "_" for c in name)[:100]
        path = pbr.cache_dir() / f"{self.world_id}_{stem}{texture_ext(blob)}"
        path.write_bytes(blob)
        try:
            image = bpy.data.images.load(str(path), check_existing=False)
            width, height = image.size
            if width == 0:
                bpy.data.images.remove(image)
                return None
            if self.limit and max(width, height) > self.limit:  # no mip chain to drop
                factor = self.limit / max(width, height)
                image.scale(max(1, int(width * factor)), max(1, int(height * factor)))
                self.report["rescaled"] += 1
            image.pack()
        except RuntimeError:
            return None
        finally:
            path.unlink(missing_ok=True)
        image.name = f"{name}.{self.world_id}"
        image["apx_world"] = self.world_id
        if non_color:
            image.colorspace_settings.name = "Non-Color"
        image.alpha_mode = "CHANNEL_PACKED"
        return image


NON_COLOR = ("txNormal", "txMask")


def _mesh(name, positions, normals, uvs, triangles):
    me = bpy.data.meshes.new(name)
    me.vertices.add(len(positions))
    me.vertices.foreach_set("co", np.ascontiguousarray(positions, np.float32).ravel())
    me.loops.add(triangles.size)
    me.loops.foreach_set("vertex_index", np.ascontiguousarray(triangles, np.int32).ravel())
    me.polygons.add(len(triangles))
    me.polygons.foreach_set("loop_start", np.arange(0, triangles.size, 3, dtype=np.int32))
    layer = me.uv_layers.new(name="UVMap", do_init=False)
    layer.uv.foreach_set("vector", np.ascontiguousarray(uvs[triangles.ravel()], np.float32).ravel())
    me.update(calc_edges=True)
    me.validate(clean_customdata=False)
    if len(me.vertices) == len(normals):
        me.polygons.foreach_set("use_smooth", np.ones(len(me.polygons), dtype=bool))
        me.normals_split_custom_set_from_vertices(np.ascontiguousarray(normals, np.float32))
    return me


def _spawn_name(kind, number, side):
    label = {"START": "Grid", "PIT": "Pit", "HOTLAP_START": "Hotlap", "AB_START": "A-B Start",
             "AB_FINISH": "A-B Finish", "TIME": "Timing"}[kind]
    return f"{label} {number + 1}{' ' + side if side else ''}"


def _add_spawns(context, parent, root, world_id, spawns):
    folder = _collection(parent, "Spawn Points", world_id)
    out = []
    for kind, number, side, position, forward in sorted(spawns):
        name = _spawn_name(kind, number, side)
        obj = bpy.data.objects.new(f"{name}.{world_id}", None)
        obj.empty_display_type, obj.empty_display_size = "SINGLE_ARROW", 2.0
        obj.location = position
        obj.rotation_euler = Vector(forward).to_track_quat("Z", "Y").to_euler()
        obj.hide_render = True
        obj.parent = root
        obj["apx_world"] = world_id
        obj["apx_spawn"] = name
        obj["apx_forward"] = list(forward)
        folder.objects.link(obj)
        out.append(obj.name)
    return out


def build(context, track, layout, index, chosen, options, skipped=None):
    """Generator: yields (fraction, message) and returns the report dict.
    Closing it early (cancel) leaves a partial world that `remove` clears."""
    started = time.perf_counter()
    scene = context.scene
    if root_collection(scene) is not None:
        remove(scene)
    world_id = vscene.new_id()
    parent = bpy.data.collections.new(f"{ROOT_COLLECTION}")
    parent["apx_world"] = world_id
    scene.collection.children.link(parent)
    root = bpy.data.objects.new(ROOT_OBJECT, None)
    root.empty_display_size = 4.0
    root["apx_world"], root["apx_world_root"] = world_id, 1
    parent.objects.link(root)
    report = {"warnings": list(index.notes), "missing_textures": [], "rescaled": 0, "instances": 0,
              "skipped": dict(skipped or {}), "categories": {}}
    parent["apx_data"] = json.dumps({"track": track.id, "layout": layout.id, "name": layout.name,
                                     "folder": str(layout.folder), "complete": False})
    images = _Images(world_id, options.texture_limit, track.path, report)
    made_materials, shared_meshes = {}, {}
    folders = {}
    total = len(chosen) or 1
    triangles = 0
    maps = {}
    # group by file so each source is mapped once, and by name for a stable order
    ordered = sorted(chosen, key=lambda m: (m.model, m.name))
    for number, info in enumerate(ordered):
        file = index.files[info.model]
        data = maps.get(info.model)
        if data is None:
            data = maps[info.model] = indexing.open_map(file.path)
        source = file.materials[info.material]
        kind = materials.classify(source, info.surface)
        material_key = (materials.key_of(source, file.textures), kind)
        material = made_materials.get(material_key)
        collision = info.category == "Collision"
        if material is None and not collision:
            loaded = {}
            for sampler, name in indexing.texture_names(source):
                entry = file.textures.get(name)
                if entry is None:
                    entry = (0, 0, 0, 0, name)
                image = images.get(data, entry, name, sampler in NON_COLOR)
                if image is not None:
                    loaded[sampler] = image
            material = made_materials[material_key] = materials.create(world_id, source, loaded, kind)

        vertex_at, vertex_size, index_at, index_size = info.spans
        digest = hashlib.blake2b(data[vertex_at:vertex_at + vertex_size], digest_size=16)
        digest.update(data[index_at:index_at + index_size])
        mesh_key = (digest.digest(), None if collision else material.name)
        shared = shared_meshes.get(mesh_key)
        matrix = indexing.AXES @ info.matrix.T @ indexing.AXES.T
        if shared is None:
            try:
                positions, normals, uvs, tris, matrix = indexing.geometry(info, data)
            except ValueError as exc:
                report["warnings"].append(str(exc))
                continue
            shared = shared_meshes[mesh_key] = _mesh(f"{info.name}.{world_id}", positions, normals, uvs, tris)
            if material is not None:
                shared.materials.append(material)
        else:
            report["instances"] += 1
        obj = bpy.data.objects.new(f"{info.name}.{world_id}", shared)
        obj.visible_shadow = materials.casts_shadow(material)
        obj.parent = root
        obj.matrix_basis = Matrix([[float(v) for v in row] for row in matrix])
        obj["apx_world"] = world_id
        obj["apx_category"] = info.category
        obj["apx_surface"] = info.surface
        obj["apx_evidence"] = info.evidence
        obj["apx_source"] = f"{file.path.name}:{'/'.join(info.chain[::-1])[-160:]}"
        folder = folders.get(info.category)
        if folder is None:
            folder = folders[info.category] = _collection(parent, info.category, world_id)
        folder.objects.link(obj)
        if collision:
            obj.display_type = "WIRE"
        triangles += info.triangles
        report["categories"][info.category] = report["categories"].get(info.category, 0) + 1
        if number % 40 == 0:
            yield number / total * 0.97, f"{info.category}: {info.name}"
    yield 0.98, "spawn points"
    spawns = _add_spawns(context, parent, root, world_id, index.spawns)
    if "Collision" in folders:
        folders["Collision"].hide_viewport = folders["Collision"].hide_render = True

    # distant maps need a longer view
    for window in context.window_manager.windows:
        for area in window.screen.areas:
            if area.type == "VIEW_3D":
                area.spaces.active.clip_end = max(area.spaces.active.clip_end, 20000.0)

    report.update({
        "objects": sum(report["categories"].values()), "triangles": triangles,
        "materials": len(made_materials), "textures": sum(1 for v in images.cache.values() if v),
        "texture_mb": round(images.bytes / 2 ** 20, 1), "spawns": len(spawns),
        "seconds": round(time.perf_counter() - started, 1),
    })
    report["missing_textures"] = sorted(set(report["missing_textures"]))
    ai = {name: str(layout.ai_file(name)) for name in ("fast_lane.ai", "pit_lane.ai") if layout.ai_file(name)}
    parent["apx_data"] = json.dumps({"track": track.id, "layout": layout.id, "name": layout.name,
                                     "folder": str(layout.folder), "complete": True, "ai": ai,
                                     "report": report, "texture_limit": options.texture_limit})
    context.view_layer.update()
    return report


def run(context, track, layout, index, chosen, options, skipped=None):
    """Drive `build` to completion (scripts and tests)."""
    steps = build(context, track, layout, index, chosen, options, skipped)
    while True:
        try:
            next(steps)
        except StopIteration as done:
            return done.value


def road_tree(objects, depsgraph=None):
    """BVH of the road surfaces in world space, or None."""
    from mathutils.bvhtree import BVHTree

    vertices, polygons = [], []
    for obj in objects:
        mesh = obj.data
        if not len(mesh.polygons):
            continue
        points = np.empty(len(mesh.vertices) * 3, np.float32)
        mesh.vertices.foreach_get("co", points)
        matrix = np.array(obj.matrix_world, dtype=np.float64)
        world = points.reshape(-1, 3) @ matrix[:3, :3].T + matrix[:3, 3]
        base = len(vertices)
        vertices.extend(world.tolist())
        flip = np.linalg.det(matrix[:3, :3]) < 0
        for polygon in mesh.polygons:
            loop = [base + v for v in polygon.vertices]
            polygons.append(loop[::-1] if flip else loop)
    if not polygons:
        return None
    return BVHTree.FromPolygons(vertices, polygons)


def hits_function(tree, top=10000.0):
    """hits(x, y) -> [(z, |normal z|), ...] for roadline.project."""
    down = Vector((0.0, 0.0, -1.0))

    def hits(x, y):
        out, z = [], top
        for _ in range(12):  # stacked decks: a few levels at most
            location, normal, _index, _distance = tree.ray_cast(Vector((x, y, z)), down)
            if location is None:
                break
            out.append((location.z, abs(normal.z) if math.isfinite(normal.z) else 0.0))
            z = location.z - 0.05
        return out

    return hits
