# SPDX-License-Identifier: GPL-3.0-or-later
"""How vehicles are stored in a .blend: everything is plain collections and ID
properties, so files stay usable without the add-on.

Collection  apx_id, apx_vehicle (JSON metadata)
Object      apx_id, apx_role, apx_wheel, apx_movable
Rig object  apx_rig = vehicle id
"""
import contextlib
import json
import uuid

import bpy

SUBCOLLECTIONS = {
    "body": "Geometry/Body", "interior": "Geometry/Interior", "steering_wheel": "Geometry/Interior",
    "pedal": "Geometry/Interior", "shifter": "Geometry/Interior",
    "tyre": "Geometry/Wheels", "rim": "Geometry/Wheels",
    "disc": "Geometry/Brakes", "caliper": "Geometry/Brakes", "hub": "Geometry/Brakes",
    "suspension": "Geometry/Brakes",
    "glass": "Geometry/Glass", "light": "Geometry/Lights",
    "door": "Geometry/Movable_Parts", "hood": "Geometry/Movable_Parts",
    "trunk": "Geometry/Movable_Parts", "spoiler": "Geometry/Movable_Parts",
    "collision": "Helpers",
}


def new_id():
    return uuid.uuid4().hex[:8]


def child_collection(root, path, vid):
    """Get or create `path` (slash separated) below a vehicle collection."""
    current = root
    for part in path.split("/"):
        name = f"{part}.{vid}"
        found = next((c for c in current.children if c.name == name), None)
        if found is None:
            found = bpy.data.collections.new(name)
            current.children.link(found)
        current = found
    return current


def vehicle_collections(scene):
    out = []

    def walk(col):
        for child in col.children:
            if "apx_vehicle" in child:
                out.append(child)
            else:
                walk(child)

    walk(scene.collection)
    return out


def collection_of(vid, scene):
    return next((c for c in vehicle_collections(scene) if c.get("apx_id") == vid), None)


def active_vehicle(context):
    """Vehicle collection for the active object, else the panel selection."""
    obj = context.active_object
    if obj is not None:
        vid = obj.get("apx_id") or obj.get("apx_rig")
        if vid:
            col = collection_of(vid, context.scene)
            if col:
                return col
    cols = vehicle_collections(context.scene)
    wanted = getattr(getattr(context.scene, "apex", None), "active_vehicle", "")
    return next((c for c in cols if c.get("apx_id") == wanted), cols[0] if cols else None)


def get_data(col):
    try:
        return json.loads(col["apx_vehicle"])
    except (KeyError, ValueError):
        return {}


def set_data(col, data):
    col["apx_vehicle"] = json.dumps(data)


def objects(col, **match):
    """Mesh objects of a vehicle, optionally filtered by apx_* properties."""
    out = []
    for obj in col.all_objects:
        if obj.type != "MESH" or obj.get("apx_vfx") or obj.get("apx_widget"):
            continue
        if all(obj.get(f"apx_{k}", "") == v for k, v in match.items()):
            out.append(obj)
    return out


def rig_of(col):
    vid = col.get("apx_id")
    return next((o for o in col.all_objects if o.type == "ARMATURE" and o.get("apx_rig") == vid), None)


def world_points(obj):
    """Vertices of `obj` as an (n, 3) numpy array in world space."""
    import numpy as np

    mesh = obj.data
    co = np.empty(len(mesh.vertices) * 3, dtype=np.float64 if False else np.float32)
    mesh.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    m = np.array(obj.matrix_world)
    return co @ m[:3, :3].T + m[:3, 3]


def remove_object(obj):
    data = obj.data
    bpy.data.objects.remove(obj, do_unlink=True)
    if data is not None and data.users == 0:
        if isinstance(data, bpy.types.Mesh):
            bpy.data.meshes.remove(data)
        elif isinstance(data, bpy.types.Curve):
            bpy.data.curves.remove(data)
        elif isinstance(data, bpy.types.Light):
            bpy.data.lights.remove(data)
        elif isinstance(data, bpy.types.Armature):
            bpy.data.armatures.remove(data)


@contextlib.contextmanager
def quiet(context, keep=()):
    """Hide meshes and lights while stepping through frames to read the rig.
    A large track makes every frame_set about 30 times slower otherwise."""
    hidden = [o for o in context.scene.objects
              if o.type in {"MESH", "LIGHT"} and not o.hide_viewport and o not in keep]
    for obj in hidden:
        obj.hide_viewport = True
    try:
        yield
    finally:
        for obj in hidden:
            obj.hide_viewport = False
        if hidden:
            context.view_layer.update()
