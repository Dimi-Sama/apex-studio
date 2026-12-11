# SPDX-License-Identifier: GPL-3.0-or-later
"""3D Viewport > Sidebar > Apex Studio."""
import bpy

from ..core import scene as vscene
from ..core import steam
from ..core.vehicle import WHEEL_KEYS
from . import ops_motion, properties, state

STATE_TEXT = {"NOT_DETECTED": "Not detected", "INSTALLING": "Installing / updating", "PARTIAL": "Partial install",
              "DETECTED": "Detected", "SUPPORTED": "Ready", "VALIDATED": "Ready (import verified)",
              "UNSUPPORTED_VERSION": "Unsupported version"}


class APEX_UL_cars(bpy.types.UIList):
    bl_idname = "APEX_UL_cars"

    def draw_item(self, context, layout, data, item, icon, active_data, active_property, index=0, flt_flag=0):
        row = layout.row(align=True)
        row.label(text=item.label, icon="SOLO_ON" if item.favorite else ("AUTO" if item.supported else "ERROR"))
        if item.year:
            sub = row.row()
            sub.alignment = "RIGHT"
            sub.label(text=str(item.year))


class Panel:
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Apex Studio"
    bl_options = {"DEFAULT_CLOSED"}


class VehiclePanel(Panel):
    def draw(self, context):
        col = vscene.active_vehicle(context)
        if col is None:
            self.layout.label(text="Import a car in the Garage first.", icon="INFO")
            return
        self.layout.label(text=vscene.get_data(col).get("display_name", col.name), icon="AUTO")
        self.draw_vehicle(context, self.layout, col)


def _need_rig(layout, col):
    if vscene.rig_of(col) is None:
        layout.label(text="This car has no rig yet.", icon="INFO")
        layout.operator("apex.rig")
        return False
    return True


def _basic_garage(context, layout):
    s = context.scene.apex
    from .ops_look import draw_gallery

    draw_gallery(context, layout)
    entry = properties.selected_entry(s)
    if entry:
        for warning in entry["warnings"][:2]:
            layout.label(text=warning, icon="ERROR")
        layout.prop(s, "skin" if s.game == "AC" else "paint_index")
        column = layout.column()
        column.scale_y = 1.3
        column.operator("apex.import_car", icon="IMPORT")


class APEX_PT_garage(Panel, bpy.types.Panel):
    bl_idname = "APEX_PT_garage"
    bl_label = "Garage"
    bl_options = set()

    def draw(self, context):
        layout = self.layout
        s = context.scene.apex
        row = layout.row()
        row.prop(context.scene.apex_look, "advanced", text="Advanced Mode", icon="PREFERENCES", toggle=True)
        layout.prop(s, "game", expand=True)
        status = state._status.get(s.game)
        box = layout.box()
        row = box.row()
        row.label(text=STATE_TEXT.get(status.state, status.state) if status else "Press Refresh to detect",
                  icon="CHECKMARK" if status and status.state in ("SUPPORTED", "VALIDATED") else "QUESTION")
        row.operator("apex.refresh", text=s.scan_progress or "Refresh", icon="FILE_REFRESH")
        if status:
            if status.root:
                box.label(text=status.root)
            for note in status.notes[:3]:
                box.label(text=note, icon="ERROR")
            if status.state == "NOT_DETECTED":
                box.label(text=f"Set the {steam.GAMES[s.game]['name']} folder in Preferences.")
        layout.prop(s, "search", text="", icon="VIEWZOOM")
        if not context.scene.apex_look.advanced:  # pictures instead of the list
            _basic_garage(context, layout)
            return
        row = layout.row(align=True)
        row.prop(s, "brand", text="")
        row.prop(s, "kind", text="")
        row = layout.row(align=True)
        row.prop(s, "year_from", text="From")
        row.prop(s, "year_to", text="To")
        if not s.cars:
            layout.label(text="No cars listed. Refresh, or relax the filters.")
        layout.template_list("APEX_UL_cars", "", s, "cars", s, "car_index", rows=8)
        layout.label(text=f"{len(s.cars)} cars")

        entry = properties.selected_entry(s)
        if entry:
            box = layout.box()
            row = box.row()
            row.label(text=entry["name"])
            row.operator("apex.favorite", text="", icon="SOLO_ON" if s.cars[s.car_index].favorite else "SOLO_OFF")
            icon = state.thumbnail(entry.get("thumbnail", ""))
            if icon:
                box.template_icon(icon_value=icon, scale=8.0)
            box.label(text=f"{entry['brand']}  {entry['year'] or ''}  {entry.get('class', '')}")
            box.label(text=f"{'Mod' if entry['mod'] else 'Original'} - {entry['id']}")
            for warning in entry["warnings"]:
                box.label(text=warning, icon="ERROR")
            if s.game == "AC":
                box.prop(s, "skin")
                box.prop(s, "include_collision")
            else:
                box.prop(s, "paint_index")
                box.prop(s, "tyre_radius_front")
                box.prop(s, "tyre_radius_rear")
            box.prop(s, "lod")
            box.prop(s, "auto_rig")
            box.operator("apex.import_car", icon="IMPORT")
        layout.separator()
        layout.operator("apex.adopt", icon="MESH_DATA")


class APEX_PT_vehicle(VehiclePanel, bpy.types.Panel):
    bl_idname = "APEX_PT_vehicle"
    bl_label = "Vehicle"

    def draw_vehicle(self, context, layout, col):
        for other in vscene.vehicle_collections(context.scene):
            data = vscene.get_data(other)
            layout.operator("apex.select_vehicle", text=data.get("display_name", other.name),
                            icon="RADIOBUT_ON" if other == col else "RADIOBUT_OFF").vehicle = other["apx_id"]
        layout.operator("apex.duplicate", icon="DUPLICATE")
        data = vscene.get_data(col)
        box = layout.box()
        lo, hi = data.get("bounds", [[0] * 3] * 2)
        box.label(text=f"{data.get('source_game')} - {hi[1] - lo[1]:.2f} x {hi[0] - lo[0]:.2f} x {hi[2] - lo[2]:.2f} m")
        for key, wheel in data.get("wheels", {}).items():
            box.label(text=f"{key}: radius {wheel['radius']:.3f} m, confidence {wheel.get('confidence', 0):.0%}",
                      icon="CHECKMARK" if wheel.get("confidence", 0) >= 0.7 else "ERROR")
        report = layout.box()
        report.label(text="Import report")
        for line in data.get("report", [])[:14]:
            report.label(text=line[:90])


class APEX_PT_rig(VehiclePanel, bpy.types.Panel):
    bl_idname = "APEX_PT_rig"
    bl_label = "Rig"

    def draw_vehicle(self, context, layout, col):
        v = col.apex
        rig = vscene.rig_of(col)
        row = layout.row(align=True)
        row.operator("apex.rig", icon="ARMATURE_DATA")
        row.operator("apex.unrig", text="", icon="TRASH")
        data = vscene.get_data(col)
        for warning in data.get("rig", {}).get("warnings", []):
            layout.label(text=warning, icon="ERROR")
        if rig is not None:
            box = layout.box()
            box.label(text="Controls (keyframeable)")
            for name in ("steering", "wheel_spin", "ride_height", "pitch", "roll", "drift_angle"):
                box.prop(rig, f'["{name}"]', text=name.replace("_", " ").title())
            for name in sorted(k for k in rig.keys() if k.startswith("open_")):
                box.prop(rig, f'["{name}"]', text=name.replace("_", " ").title(), slider=True)
            lights = layout.box()
            lights.label(text="Lights")
            grid = lights.grid_flow(columns=2, even_columns=True, align=True)
            # the automatic switches are in Vehicle Lights, where their names fit
            for name in sorted(k for k in rig.keys() if k.startswith("lights_") and "_auto_" not in k):
                label = name[7:].replace("indicator_", "turn ").replace("_", " ").title()
                grid.prop(rig, f'["{name}"]', text=label, slider=True)
            radii = layout.box()
            radii.label(text="Wheel radius overrides")
            row = radii.row(align=True)
            for key in WHEEL_KEYS:
                row.prop(rig, f'["radius_{key}"]', text=key)
        tools = layout.box()
        tools.label(text="Fix detection (select meshes first)")
        for what, prop, label in (("ROLE", "assign_role", "Set Part"), ("WHEEL", "assign_wheel", "Set Wheel"),
                                  ("MOVABLE", "assign_movable", "Set Hinged"), ("LIGHT", "assign_light", "Set Lamp"),
                                  ("CATEGORY", "category", "Set Material")):
            row = tools.row(align=True)
            row.prop(v, prop, text="")
            row.operator("apex.assign", text=label).what = what
        tools.operator("apex.assign", text="Make Body (unassign)").what = "BODY"
        row = tools.row(align=True)
        row.operator("apex.pivot", text="Wheel to Cursor").target = v.assign_wheel
        row.operator("apex.pivot", text="Hinge to Cursor").target = v.assign_movable
        row = tools.row(align=True)
        row.label(text="Hinge axis")
        for axis in "XYZ":
            row.operator("apex.hinge_axis", text=axis).axis = axis
        tools.operator("apex.add_exhaust", icon="EMPTY_SINGLE_ARROW")
        row = tools.row(align=True)
        row.operator("apex.mapping_save", text="Save Preset")
        row.operator("apex.mapping_load", text="Load Preset")


class APEX_PT_drive(VehiclePanel, bpy.types.Panel):
    bl_idname = "APEX_PT_drive"
    bl_label = "Drive"

    def draw_vehicle(self, context, layout, col):
        if not _need_rig(layout, col):
            return
        s = context.scene.apex
        row = layout.row(align=True)
        row.prop(s, "start")
        row.prop(s, "end")

        box = layout.box()
        box.label(text="Presets")
        box.prop(s, "preset", text="")
        row = box.row(align=True)
        row.prop(s, "preset_speed")
        row.prop(s, "preset_intensity")
        box.prop(s, "preset_direction", expand=True)
        box.operator("apex.preset", icon="PLAY")

        box = layout.box()
        box.label(text="Path")
        row = box.row(align=True)
        for kind, label in (("S", "S-Bend"), ("CORNER", "Corner"), ("STRAIGHT", "Straight")):
            row.operator("apex.demo_path", text=label).kind = kind
        box.prop(s, "path")
        box.prop(s, "easing")
        row = box.row()
        row.prop(s, "reverse")
        row.prop(s, "distance")
        row = box.row(align=True)
        row.operator("apex.attach_path", icon="CURVE_BEZCURVE")
        row.operator("apex.detach_path", text="", icon="X")

        box = layout.box()
        box.label(text="Assist (animate CTRL_Master yourself)")
        box.prop(s, "auto_steer")
        box.prop(s, "ground")
        row = box.row(align=True)
        row.prop(s, "suspension_stiffness")
        row.prop(s, "suspension_damping")
        box.operator("apex.solve", icon="DRIVER")
        rig = vscene.rig_of(col)
        box.prop(rig, '["speed_target"]', text="Speed Target (m/s)")
        box.prop(rig, '["handbrake"]', text="Handbrake")
        box.prop(rig, '["suspension_intensity"]', text="Weight Transfer")
        box.operator("apex.from_speed")
        box.operator("apex.clear_solve")

        row = layout.row(align=True)
        row.operator("apex.bake")
        row.operator("apex.push_nla")
        layout.operator("apex.clear_animation", icon="TRASH")


class APEX_PT_materials(VehiclePanel, bpy.types.Panel):
    bl_idname = "APEX_PT_materials"
    bl_label = "Materials"

    def draw_vehicle(self, context, layout, col):
        v = col.apex
        data = vscene.get_data(col)
        layout.prop(v, "paint_color")
        layout.prop(v, "finish")
        if v.finish != "ORIGINAL":
            sub = layout.column(align=True)
            for name in ("metallic", "roughness", "coat", "flake"):
                sub.prop(v, name, slider=True)
        options = data.get("paint_options", [])
        if options:
            box = layout.box()
            box.label(text=f"Factory paints ({len(options)})")
            grid = box.grid_flow(columns=2, even_columns=True, align=True)
            for i, (name, _colour) in enumerate(options[:24]):
                grid.operator("apex.factory_paint", text=name[:22]).index = i
        for name in ("secondary_color", "wheel_color", "caliper_color", "interior_color", "glass_tint"):
            layout.prop(v, name)
        for name in ("glass_opacity", "carbon_gloss", "dirt"):
            layout.prop(v, name, slider=True)
        layout.operator("apex.restore_materials", icon="LOOP_BACK")
        layout.operator("apex.repair_textures", icon="FILE_FOLDER")


class APEX_PT_style(VehiclePanel, bpy.types.Panel):
    bl_idname = "APEX_PT_style"
    bl_label = "Style Lab"

    def draw_vehicle(self, context, layout, col):
        v = col.apex
        layout.prop(v, "style")
        if v.style != "REALISTIC":
            layout.prop(v, "light_mode")
            if v.light_mode == "UNIVERSAL":
                layout.label(text="Rotate APX_ToonLight to move the light.", icon="INFO")
            else:
                layout.label(text="Cycles renders need the Arrow mode.", icon="ERROR")
        layout.prop(v, "outline")
        row = layout.row(align=True)
        row.operator("apex.apply_style", icon="SHADING_RENDERED")
        row.operator("apex.apply_style", text="Restore Realistic", icon="LOOP_BACK").restore = True
        if col.get("apx_outline", "OFF") != "OFF":
            box = layout.box()
            box.prop(v, "outline_width")
            box.prop(v, "outline_color")
            obj = context.active_object
            if obj is not None and obj.get("apx_id") == col["apx_id"] and obj.type == "MESH":
                box.prop(obj, "apex_no_outline")
        if col.get("apx_style", "REALISTIC") != "REALISTIC":
            box = layout.box()
            box.label(text="Reflections")
            for name in ("toon_reflection", "toon_band_width", "toon_band_sharpness", "toon_secondary_band",
                         "toon_horizon_contrast", "toon_metal_gradient"):
                box.prop(v, name, slider=True)
            box = layout.box()
            box.label(text="Shading")
            for name in ("toon_light_threshold", "toon_hardness", "toon_saturation", "toon_rim"):
                box.prop(v, name, slider=True)
            box.prop(v, "toon_shadow_tint")
            box.prop(v, "toon_highlight_color")
            material = context.active_object.active_material if context.active_object else None
            if material is not None and material.get("apx_original"):
                node = material.node_tree.nodes.get("APX_Toon")
                if node:
                    box = layout.box()
                    box.label(text=f"Selected material: {material['apx_original'].name[:30]}")
                    for socket in ("Light Threshold", "Deep Threshold", "Highlight Threshold", "Reflection", "AO"):
                        box.prop(node.inputs[socket], "default_value", text=socket)


class APEX_PT_vfx(VehiclePanel, bpy.types.Panel):
    bl_idname = "APEX_PT_vfx"
    bl_label = "VFX"

    def draw_vehicle(self, context, layout, col):
        if not _need_rig(layout, col):
            return
        v = col.apex
        s = context.scene.apex
        rig = vscene.rig_of(col)
        row = layout.row(align=True)
        row.prop(s, "start")
        row.prop(s, "end")
        layout.prop(v, "vfx_style", expand=True)
        box = layout.box()
        box.prop(v, "vfx_kind")
        box.prop(rig, '["smoke"]', text="Manual Trigger", slider=True)
        grid = box.grid_flow(columns=2, align=True)
        for name in ("vfx_auto_burnout", "vfx_auto_drift", "vfx_auto_brake", "vfx_auto_driving", "vfx_skid_marks"):
            grid.prop(v, name)
        box.prop(v, "vfx_quality")
        if v.vfx_style == "REALISTIC":
            box.prop(v, "vfx_volumetric")
        sub = box.column(align=True)
        for name in ("vfx_intensity", "vfx_size", "vfx_lifetime", "vfx_expansion", "vfx_turbulence"):
            sub.prop(v, name)
        box.prop(v, "vfx_wind")
        box.prop(v, "vfx_ground")
        box.prop(v, "vfx_use_color")
        if v.vfx_use_color:
            box.prop(v, "vfx_color")
        box.prop(v, "vfx_seed")
        box.operator("apex.vfx_build", text="Generate Tyre Effect").effect = "PARTICLES"

        box = layout.box()
        box.label(text="Exhaust flames")
        box.prop(rig, '["exhaust_flame"]', text="Manual Trigger", slider=True)
        box.prop(v, "flame_auto")
        for name in ("flame_length", "flame_radius", "flame_core", "flame_tip", "flame_light"):
            box.prop(v, name)
        box.operator("apex.vfx_build", text="Generate Flames").effect = "FLAME"

        box = layout.box()
        box.label(text="Brakes")
        box.prop(rig, '["brake_heat"]', text="Manual Heat", slider=True)
        box.prop(v, "heat_gain")
        box.operator("apex.vfx_build", text="Heat From Braking").effect = "HEAT"
        layout.operator("apex.vfx_build", text="Add Headlight Beams").effect = "BEAMS"
        layout.operator("apex.vfx_build", text="Add Stylized Speed Lines").effect = "SPEED"
        layout.operator("apex.vfx_clear", icon="TRASH")


class APEX_PT_capture(Panel, bpy.types.Panel):
    bl_idname = "APEX_PT_capture"
    bl_label = "Capture"

    def draw(self, context):
        layout = self.layout
        s = context.scene.apex
        layout.prop(s, "capture_game")
        layout.prop(s, "capture_host")
        if s.capture_game == "FH6":
            layout.prop(s, "capture_port")
            layout.label(text="FH6: enable Data Out to this address.")
        else:
            layout.label(text="AC: start a session, then record.")
        if ops_motion.capturing():
            layout.operator("apex.capture_stop", icon="SNAP_FACE")
        else:
            layout.operator("apex.capture_start", icon="REC")
        if s.capture_status:
            layout.label(text=s.capture_status)
        box = layout.box()
        box.prop(s, "recording_file")
        for name in ("start", "trim_start", "trim_end", "play_speed", "smoothing", "influence", "rotate_recording",
                     "reduce_keys"):
            box.prop(s, name)
        box.operator("apex.apply_recording", icon="IMPORT")


class APEX_PT_cinematic(VehiclePanel, bpy.types.Panel):
    bl_idname = "APEX_PT_cinematic"
    bl_label = "Cinematic"

    def draw_vehicle(self, context, layout, col):
        s = context.scene.apex
        layout.prop(s, "camera_preset")
        layout.operator("apex.add_camera", icon="CAMERA_DATA")
        camera = context.scene.camera
        if camera is not None and camera.type == "CAMERA":
            box = layout.box()
            box.label(text=camera.name)
            box.prop(camera.data, "lens")
            box.prop(camera.data.dof, "use_dof")
            if camera.data.dof.use_dof:
                box.prop(camera.data.dof, "aperture_fstop")
                box.prop(camera.data.dof, "focus_object")
            box.prop(s, "shake")
            box.prop(s, "follow_lag")
            box.operator("apex.camera_adjust")
        box = layout.box()
        box.label(text="Studio")
        box.prop(s, "studio_brightness")
        box.prop(s, "wet_floor")
        box.prop(s, "hdri")
        row = box.row(align=True)
        row.operator("apex.studio", icon="LIGHT_AREA")
        row.operator("apex.studio", text="", icon="TRASH").remove = True


class APEX_PT_diagnostics(Panel, bpy.types.Panel):
    bl_idname = "APEX_PT_diagnostics"
    bl_label = "Diagnostics"

    def draw(self, context):
        layout = self.layout
        layout.label(text=f"Blender {bpy.app.version_string}")
        for game in ("AC", "FH6"):
            status = state._status.get(game)
            layout.label(text=f"{game}: {STATE_TEXT.get(status.state, '') if status else 'not checked'}")
        layout.operator("apex.report", text="Write Report to Text Editor")
        layout.operator_context = "INVOKE_DEFAULT"


CLASSES = (APEX_UL_cars, APEX_PT_garage, APEX_PT_vehicle, APEX_PT_rig, APEX_PT_drive, APEX_PT_materials,
           APEX_PT_style, APEX_PT_vfx, APEX_PT_capture, APEX_PT_cinematic, APEX_PT_diagnostics)
