# SPDX-License-Identifier: GPL-3.0-or-later
"""Vehicle Lights: create them, switch and key them, correct them per car."""
import bpy
from bpy.props import FloatProperty, StringProperty

from ..animation import keys
from ..core import scene as vscene
from ..rigging import lights
from .ops_garage import ApexOperator
from .ops_vehicle import vehicle
from .panels import Panel, VehiclePanel

SWITCHES = (("lights_head", "Low Beam"), ("lights_high", "High Beam"), ("lights_parking", "Position"),
            ("lights_fog", "Fog"), ("lights_indicator_l", "Left Turn"), ("lights_indicator_r", "Right Turn"),
            ("lights_hazard", "Hazards"), ("lights_brake", "Brake"), ("lights_reverse", "Reverse"))


class APEX_OT_lights_build(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.lights_build"
    bl_label = "Create Vehicle Lights"
    bl_description = "Add real Blender lights at the car's lamps, switched by the same channels as the lamp meshes"
    needs = "RIG"

    def run(self, context):
        report = lights.build(context, vehicle(context))
        text = f"{report['lights']} lights"
        if report["estimated"]:
            text += f"; {len(report['estimated'])} placed by estimate (no lamp mesh found there)"
        self.report({"INFO"}, text)


class APEX_OT_lights_remove(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.lights_remove"
    bl_label = "Remove Vehicle Lights"
    bl_description = "Delete the real lights; the lamp meshes keep glowing"
    needs = "RIG"

    def run(self, context):
        self.report({"INFO"}, f"{lights.remove(vehicle(context))} lights removed")


class APEX_OT_light_key(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.light_key"
    bl_label = "Switch and Key"
    bl_description = "Set this switch and keyframe it at the current frame"
    needs = "RIG"

    channel: StringProperty()
    value: FloatProperty(default=-1.0)  # -1 toggles

    def run(self, context):
        rig = vscene.rig_of(vehicle(context))
        lights.ensure_channels(rig)
        frame = context.scene.frame_current
        new = (0.0 if rig[self.channel] > 0.5 else 1.0) if self.value < 0 else self.value
        path = f'["{self.channel}"]'
        rig[self.channel] = new
        rig.keyframe_insert(path, frame=frame)
        keys.step(rig, path)  # a switch jumps; it does not fade between keys
        rig.update_tag()


class APEX_OT_lights_save(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.lights_save"
    bl_label = "Save Corrections"
    bl_description = "Remember how you moved, aimed or re-powered the lights, for every import of this car"
    needs = "RIG"

    def run(self, context):
        col = vehicle(context)
        if not lights.objects(col):
            raise ValueError("Create the lights first.")
        self.report({"INFO"}, f"Saved corrections for {lights.save_corrections(col)} light(s)")


class APEX_OT_lights_reset(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.lights_reset"
    bl_label = "Reset Corrections"
    bl_description = "Forget the saved corrections of this car and rebuild its lights"
    needs = "RIG"

    def run(self, context):
        col = vehicle(context)
        lights.forget_corrections(col)
        lights.build(context, col)


class APEX_OT_light_select(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.light_select"
    bl_label = "Select Light"
    bl_description = "Select this light to move (G), aim (R) or hide it"
    needs = "RIG"

    key: StringProperty()

    def run(self, context):
        found = next((o for o in lights.objects(vehicle(context)) if o.get("apx_light_key") == self.key), None)
        if found is None:
            raise ValueError("That light is gone; create the lights again.")
        if context.object and context.object.mode != "OBJECT":
            bpy.ops.object.mode_set(mode="OBJECT")
        for other in context.selected_objects:
            other.select_set(False)
        found.select_set(True)
        context.view_layer.objects.active = found
        context.scene.apex.active_vehicle = vehicle(context)["apx_id"]


class APEX_PT_lights(VehiclePanel, bpy.types.Panel):
    bl_idname = "APEX_PT_lights"
    bl_label = "Vehicle Lights"

    def draw_vehicle(self, context, layout, col):
        rig = vscene.rig_of(col)
        if rig is None:
            layout.label(text="This car has no rig yet.", icon="INFO")
            return
        layout.operator("apex.lights_build", icon="LIGHT_SPOT")
        if "lights_auto_brake" not in rig:
            layout.label(text="Create the lights to enable the switches.", icon="INFO")
            return
        box = layout.box()
        box.label(text="Switches (keyed at the current frame)")
        grid = box.grid_flow(row_major=True, columns=2, even_columns=True, align=True)
        for channel, label in SWITCHES:
            grid.operator("apex.light_key", text=label, depress=rig.get(channel, 0.0) > 0.5).channel = channel
        box = layout.box()
        box.label(text="Automatic (1 = on)")
        for channel, label in (("lights_auto_brake", "Brake from Braking"),
                               ("lights_auto_reverse", "Reverse from Gear"),
                               ("headlights_auto", "Pop-ups with Headlights")):
            if channel in rig:
                box.prop(rig, f'["{channel}"]', text=label, slider=True)
        box.prop(rig, '["blink_rate"]', text="Blinks per Second")


class APEX_PT_lights_fix(Panel, bpy.types.Panel):
    bl_idname = "APEX_PT_lights_fix"
    bl_parent_id = "APEX_PT_lights"
    bl_label = "Corrections"

    def draw(self, context):
        layout = self.layout
        col = vscene.active_vehicle(context)
        found = lights.objects(col) if col else []
        if not found:
            layout.label(text="No lights yet.", icon="INFO")
            return
        for obj in sorted(found, key=lambda o: o.get("apx_light_key", "")):
            row = layout.row(align=True)
            key = obj.get("apx_light_key", "")
            kind, side, end = key.rsplit("_", 2)
            row.operator("apex.light_select", text=f"{kind.replace('_', ' ')} {side} {end}").key = key
            if "apx_power" in obj:
                row.prop(obj, '["apx_power"]', text="W")
            row.prop(obj, "hide_render", text="", emboss=False)
        row = layout.row(align=True)
        row.operator("apex.lights_save", icon="FILE_TICK")
        row.operator("apex.lights_reset", text="", icon="LOOP_BACK")
        layout.operator("apex.lights_remove", icon="TRASH")


CLASSES = (APEX_OT_lights_build, APEX_OT_lights_remove, APEX_OT_light_key, APEX_OT_lights_save,
           APEX_OT_lights_reset, APEX_OT_light_select, APEX_PT_lights, APEX_PT_lights_fix)
