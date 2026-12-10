# SPDX-License-Identifier: GPL-3.0-or-later
"""Copy a vehicle so that rig, materials, animation and styles stay independent.

Blender's own duplicate keeps the vehicle id, which would make both copies
answer to the same controls; this gives the copy a new id. Effects are not
copied (they are generated from an animation; generate them again).
"""
import bpy
from mathutils import Matrix

from ..rigging import rig as rigging
from ..style_lab import apply as style
from . import scene as vscene


def duplicate(context, col, offset=(2.5, 0.0, 0.0)):
    vid = vscene.new_id()
    data = vscene.get_data(col)
    name = f"{data.get('display_name', 'Car')} copy"
    root = bpy.data.collections.new(f"APEX_{name}.{vid}")
    context.scene.collection.children.link(root)
    root["apx_id"] = vid
    materials = {}

    def material_copy(material):
        original = material.get("apx_original") or material
        if original.name not in materials:
            copy = original.copy()
            copy.name = f"{original.name.rsplit('.', 1)[0][:48]}.{vid}"
            copy["apx_id"] = vid
            materials[original.name] = copy
        return materials[original.name]

    source_rig = vscene.rig_of(col)
    for obj in vscene.objects(col):
        twin = obj.copy()
        twin.data = obj.data.copy()
        twin.animation_data_clear()
        twin.modifiers.clear()
        twin.parent = None
        twin.matrix_parent_inverse = Matrix()
        twin.matrix_basis = obj.matrix_basis.copy()  # rest transform, also when rigged
        twin.name = f"{obj.name.rsplit('.', 1)[0]}.{vid}"
        twin["apx_id"] = vid
        for slot in twin.material_slots:
            if slot.material is not None:
                slot.material = material_copy(slot.material)
        folder = vscene.SUBCOLLECTIONS.get(obj.get("apx_role"), "Geometry/Body")
        vscene.child_collection(root, folder, vid).objects.link(twin)
    data["display_name"] = name
    vscene.set_data(root, data)
    for key in col.apex.bl_rna.properties.keys():
        if key != "rna_type" and key in col.apex:
            root.apex[key] = col.apex[key]
    for key in ("apx_sound", "apx_backfire_seed"):
        if key in col:
            root[key] = col[key]
    if col.get("apx_anchors") or any(o.get("apx_anchor") for o in col.all_objects):
        root["apx_anchors"] = 1
    context.view_layer.update()

    if source_rig is not None:
        values = {k: source_rig[k] for k in source_rig.keys()
                  if not k.startswith("apx_") and isinstance(source_rig[k], (int, float))}
        anim = source_rig.animation_data
        action = anim.action.copy() if anim and anim.action else None
        rig, _ = rigging.build(root, context)
        for key, value in values.items():
            if key in rig:
                rig[key] = value
        if action is not None:
            rig.animation_data_create().action = action
            if action.slots:
                rig.animation_data.action_slot = action.slots[0]
        rig.location = offset  # moves the whole copy without touching its keys
        rig.update_tag()
    else:
        for obj in vscene.objects(root):
            obj.matrix_basis = Matrix.Translation(offset) @ obj.matrix_basis
    if col.get("apx_style", "REALISTIC") != "REALISTIC":
        style.apply(context, root, col["apx_style"], col.get("apx_style_mode", "UNIVERSAL"),
                    col.get("apx_outline", "STYLE"))
    if hasattr(context.scene, "apex"):
        context.scene.apex.active_vehicle = vid
    return root

