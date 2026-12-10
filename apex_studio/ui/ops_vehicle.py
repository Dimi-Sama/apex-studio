# SPDX-License-Identifier: GPL-3.0-or-later
"""Rig, mapping, material and style operators."""
import json
from pathlib import Path

import bpy
from bpy.props import EnumProperty, IntProperty, StringProperty

from ..core import duplicate
from ..core import scene as vscene
from ..core.vehicle import WHEEL_KEYS
from ..materials import pbr
from ..rigging import manual
from ..rigging import rig as rigging
from ..style_lab import apply as style_apply
from ..style_lab import toon
from .ops_garage import ApexOperator


def vehicle(context):
    return vscene.active_vehicle(context)


def selected_parts(context, col):
    return [o for o in context.selected_objects if o.type == "MESH" and o.get("apx_id") == col["apx_id"]]


class APEX_OT_duplicate(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.duplicate"
    bl_label = "Duplicate Vehicle"
    bl_description = "Independent copy: own rig, materials, animation and style (effects are not copied)"
    needs = "VEHICLE"

    def run(self, context):
        duplicate.duplicate(context, vehicle(context))


class APEX_OT_rig(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.rig"
    bl_label = "Create / Rebuild Rig"
    bl_description = "Build the controllers and drivers; existing animation is kept"
    needs = "VEHICLE"

    def run(self, context):
        rig, warnings = rigging.build(vehicle(context), context)
        for line in warnings:
            self.report({"WARNING"}, line)
        context.view_layer.objects.active = rig


class APEX_OT_unrig(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.unrig"
    bl_label = "Remove Rig"
    bl_description = "Delete the rig; meshes return to their rest positions and the animation is kept as an action"
    needs = "RIG"

    def run(self, context):
        rigging.remove(vehicle(context))


class APEX_OT_assign(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.assign"
    bl_label = "Assign Selected"
    bl_description = "Reclassify the selected meshes of the active car"
    needs = "VEHICLE"

    what: EnumProperty(items=[("ROLE", "Part", ""), ("WHEEL", "Wheel", ""), ("MOVABLE", "Hinged Part", ""),
                              ("BODY", "Body", ""), ("LIGHT", "Lamp", ""), ("CATEGORY", "Material", "")])

    def run(self, context):
        col = vehicle(context)
        parts = selected_parts(context, col)
        if not parts:
            raise ValueError("Select one or more meshes of the active car in the viewport.")
        settings = col.apex
        if self.what == "ROLE":
            manual.assign(col, parts, role=settings.assign_role)
        elif self.what == "WHEEL":
            role = settings.assign_role if settings.assign_role in manual.WHEEL_ROLES else None
            manual.assign(col, parts, role=role, wheel=settings.assign_wheel)
        elif self.what == "MOVABLE":
            role = settings.assign_movable.split("_")[0] if settings.assign_movable != "steering_wheel" \
                else "steering_wheel"
            manual.assign(col, parts, role=role, movable=settings.assign_movable)
        elif self.what == "BODY":
            manual.assign(col, parts, role="body", wheel="", movable="")
        elif self.what == "LIGHT":
            manual.set_light(col, parts, settings.assign_light)
        else:
            for material in {s.material for o in parts for s in o.material_slots if s.material}:
                original = material.get("apx_original") or material
                original["apx_category"] = settings.category
            if settings.style != "REALISTIC":
                style_apply.apply(context, col, settings.style, settings.light_mode, settings.outline)
        self.report({"INFO"}, f"Updated {len(parts)} mesh(es)")


class APEX_OT_pivot(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.pivot"
    bl_label = "Pivot to 3D Cursor"
    bl_description = "Move the chosen wheel centre or hinge to the 3D cursor"
    needs = "VEHICLE"

    target: StringProperty()

    def run(self, context):
        col = vehicle(context)
        data = vscene.get_data(col)
        if self.target not in WHEEL_KEYS and self.target not in data.get("movables", {}):
            raise ValueError(f"This car has no {self.target.replace('_', ' ')}.")
        manual.set_pivot(col, self.target, tuple(context.scene.cursor.location))


class APEX_OT_hinge_axis(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.hinge_axis"
    bl_label = "Set Hinge Axis"
    bl_description = "Choose the axis the selected hinged part rotates around"
    needs = "VEHICLE"

    axis: EnumProperty(items=[("X", "Sideways (X)", ""), ("Y", "Lengthwise (Y)", ""), ("Z", "Vertical (Z)", "")])

    def run(self, context):
        col = vehicle(context)
        key = col.apex.assign_movable
        data = vscene.get_data(col)
        if key not in data.get("movables", {}):
            raise ValueError(f"This car has no {key.replace('_', ' ')}.")
        axis = {"X": (1, 0, 0), "Y": (0, 1, 0), "Z": (0, 0, 1)}[self.axis]
        manual.set_pivot(col, key, data["movables"][key]["pivot"], axis)


class APEX_OT_exhaust(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.add_exhaust"
    bl_label = "Add Exhaust at 3D Cursor"
    bl_description = "Place a flame position; move or rotate the arrow empty to adjust it"
    needs = "VEHICLE"

    def run(self, context):
        manual.add_exhaust_at(vehicle(context), tuple(context.scene.cursor.location))


class APEX_OT_mapping_save(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.mapping_save"
    bl_label = "Save Mapping Preset"
    needs = "VEHICLE"

    filepath: StringProperty(subtype="FILE_PATH")
    filename_ext = ".json"

    def run(self, context):
        path = Path(bpy.path.abspath(self.filepath)).with_suffix(".json")
        path.write_text(json.dumps(manual.export_mapping(vehicle(context)), indent=1), "utf-8")
        self.report({"INFO"}, f"Saved {path.name}")

    def invoke(self, context, event):
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}


class APEX_OT_mapping_load(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.mapping_load"
    bl_label = "Load Mapping Preset"
    needs = "VEHICLE"

    filepath: StringProperty(subtype="FILE_PATH")
    filter_glob: StringProperty(default="*.json", options={"HIDDEN"})

    def run(self, context):
        data = json.loads(Path(bpy.path.abspath(self.filepath)).read_text("utf-8"))
        count = manual.apply_mapping(vehicle(context), data)
        self.report({"INFO"}, f"Mapped {count} meshes")

    def invoke(self, context, event):
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}


class APEX_OT_factory_paint(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.factory_paint"
    bl_label = "Apply Factory Paint"
    needs = "VEHICLE"

    index: IntProperty()

    def run(self, context):
        col = vehicle(context)
        options = vscene.get_data(col).get("paint_options", [])
        if not 0 <= self.index < len(options):
            raise ValueError("No such paint.")
        col.apex.paint_cover = True
        col.apex.paint_color = options[self.index][1]


class APEX_OT_restore_materials(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.restore_materials"
    bl_label = "Reset Materials"
    bl_description = "Rebuild this car's materials as imported, discarding colour and finish edits"
    needs = "VEHICLE"

    def run(self, context):
        col = vehicle(context)
        toon.restore(vscene.objects(col))
        for material in pbr.vehicle_materials(col["apx_id"]):
            if not material.get("apx_original"):
                pbr.restore(material)
        col.apex["finish"] = 0
        col.apex["dirt"] = 0.0
        if col.apex.style != "REALISTIC":
            style_apply.apply(context, col, col.apex.style, col.apex.light_mode, col.apex.outline)


class APEX_OT_repair_textures(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.repair_textures"
    bl_label = "Find Missing Textures"
    bl_description = "Search a folder for missing image files and relink them"
    needs = "VEHICLE"

    directory: StringProperty(subtype="DIR_PATH")

    def run(self, context):
        folder = Path(bpy.path.abspath(self.directory))
        available = {p.name.lower(): p for p in folder.rglob("*") if p.is_file()}
        fixed = missing = 0
        for image in bpy.data.images:
            if image.source != "FILE" or image.packed_file or Path(bpy.path.abspath(image.filepath)).is_file():
                continue
            match = available.get(Path(image.filepath.replace("\\", "/")).name.lower())
            if match:
                image.filepath = str(match)
                image.reload()
                fixed += 1
            else:
                missing += 1
        self.report({"INFO"}, f"Relinked {fixed} image(s); {missing} still missing")

    def invoke(self, context, event):
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}


class APEX_OT_style(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.apply_style"
    bl_label = "Apply Style"
    bl_description = "Convert to the chosen style; originals are kept and nothing is re-imported"
    needs = "VEHICLE"

    restore: bpy.props.BoolProperty(default=False)

    def run(self, context):
        col = vehicle(context)
        if self.restore:
            col.apex.style = "REALISTIC"
            col.apex.outline = "STYLE"
        settings = col.apex
        count = style_apply.apply(context, col, settings.style, settings.light_mode, settings.outline)
        for name in [n for n in settings.bl_rna.properties.keys() if n.startswith("toon_")]:
            settings.property_unset(name)
        outline = col.get("apx_outline", "OFF")
        if outline != "OFF":
            from ..style_lab.styles import OUTLINES

            settings["outline_width"] = OUTLINES[outline]["width"]
        self.report({"INFO"}, f"{settings.style.title()}: {count} material slots")


CLASSES = (APEX_OT_duplicate, APEX_OT_rig, APEX_OT_unrig, APEX_OT_assign, APEX_OT_pivot, APEX_OT_hinge_axis,
           APEX_OT_exhaust, APEX_OT_mapping_save,
           APEX_OT_mapping_load, APEX_OT_factory_paint, APEX_OT_restore_materials,
           APEX_OT_repair_textures, APEX_OT_style)
