# SPDX-License-Identifier: GPL-3.0-or-later
"""Driver Studio operators and panels."""
import json
from pathlib import Path

import bpy
from bpy.props import (BoolProperty, CollectionProperty, EnumProperty, FloatProperty, IntProperty, PointerProperty,
                       StringProperty)
from mathutils import Vector

from ..core import scene as vscene
from ..driver_studio import animate, binding, cabin, character, diagnostics, presets
from ..driver_studio import mapping as maps
from . import state
from .ops_garage import ApexOperator
from .ops_vehicle import vehicle
from .panels import Panel

_enum_refs = {}


def _is_character(self, obj):
    return obj.type == "ARMATURE" and not obj.get("apx_rig")


def _preset_items(self, context):
    table = presets.DRIVER if self.seat == "DRIVER" else presets.PASSENGER
    _enum_refs["presets"] = [(k, label, "") for k, (label, _) in table.items()]
    return _enum_refs["presets"]


def _preset_changed(self, context):
    values = {**binding.DEFAULTS, **presets.options(self.seat, self.preset)}
    for name in ("recline", "grip_angle", "steer_limit", "lean_gain", "hands", "gaze", "head_tilt"):
        setattr(self, name, values[name])


class ApexCharacterItem(bpy.types.PropertyGroup):
    path: StringProperty()
    group: StringProperty()
    format: StringProperty()
    size_mb: FloatProperty()


class ApexDriver(bpy.types.PropertyGroup):
    files: CollectionProperty(type=ApexCharacterItem)
    file_index: IntProperty()
    character: PointerProperty(name="Character", type=bpy.types.Object, poll=_is_character,
                               description="The armature to seat")
    seat: EnumProperty(name="Seat", update=_preset_changed, items=[
        ("DRIVER", "Driver", ""), ("PASSENGER", "Front Passenger", ""),
        ("REAR_LEFT", "Rear Left", ""), ("REAR_RIGHT", "Rear Right", "")])
    preset: EnumProperty(name="Preset", items=_preset_items, update=_preset_changed)
    hands: EnumProperty(name="Hands", items=[
        ("WHEEL", "Both on Wheel", ""), ("ONE", "One Hand", "Outer hand on the wheel"),
        ("SILL", "Arm on Window", ""), ("LAP", "On Lap", "")])
    recline: FloatProperty(name="Recline", default=20.0, min=0.0, max=45.0, description="Degrees")
    seat_forward: FloatProperty(name="Forward/Back", default=0.0, min=-0.4, max=0.4, subtype="DISTANCE",
                                description="Positive moves back")
    seat_height: FloatProperty(name="Height", default=0.0, min=-0.2, max=0.2, subtype="DISTANCE")
    seat_side: FloatProperty(name="Sideways", default=0.0, min=-0.2, max=0.2, subtype="DISTANCE")
    adjust_seat: BoolProperty(name="Slide Seat to Fit", default=True,
                              description="Move the occupant forward or back so arms and legs reach")
    grip_angle: FloatProperty(name="Grip Angle", default=82.0, min=20.0, max=120.0,
                              description="Degrees from the top of the wheel (90 = nine and three)")
    steer_limit: FloatProperty(name="Hand Turn Limit", default=58.0, min=0.0, max=120.0,
                               description="The hands follow the wheel up to this angle, then it slides under them")
    shift_hand: EnumProperty(name="Shifting Hand", items=[
        ("AUTO", "Automatic", "The hand nearest the lever"), ("L", "Left", ""), ("R", "Right", "")])
    gaze: FloatProperty(name="Look", default=0.0, min=-90.0, max=90.0, description="Degrees, positive = left")
    head_tilt: FloatProperty(name="Head Tilt", default=0.0, min=-30.0, max=40.0)
    lean_gain: FloatProperty(name="Body Motion", default=1.0, min=0.0, max=3.0)
    grip_fingers: BoolProperty(name="Curl Fingers", default=True)
    share_seat: BoolProperty(name="Allow Shared Seat", default=False)
    steering_style: EnumProperty(name="Steering", items=[
        ("REGRIP", "Hand over Hand", "Hands let go and take the wheel again on large turns"),
        ("FIXED", "Fixed Grip", "Hands stay put; past the turn limit the rim slides under them")])
    grip_offset_L: FloatProperty(name="Left Grip", min=-40.0, max=40.0, description="Degrees along the rim")
    grip_offset_R: FloatProperty(name="Right Grip", min=-40.0, max=40.0, description="Degrees along the rim")
    wrist_roll: FloatProperty(name="Wrist Roll", min=-45.0, max=45.0, description="Degrees")
    curl: FloatProperty(name="Grip Strength", default=1.0, min=0.0, max=1.4, description="How far fingers close")
    shift_reach: FloatProperty(name="Lead-in", default=0.3, min=0.1, max=1.0, subtype="TIME_ABSOLUTE",
                               description="Seconds the hand takes to reach the lever")
    shift_hold: FloatProperty(name="Hold", default=0.12, min=0.0, max=1.0, subtype="TIME_ABSOLUTE")
    shift_return: FloatProperty(name="Return", default=0.35, min=0.1, max=1.0, subtype="TIME_ABSOLUTE")
    arc_height: FloatProperty(name="Reach Arc", default=0.05, min=0.0, max=0.15, subtype="DISTANCE")
    use_corrections: BoolProperty(name="Use Saved Corrections", default=True)
    role: EnumProperty(name="Role", items=[(r, r.replace("_", " ").title(), "") for r in maps.ROLES])

    def options(self):
        values = {**binding.DEFAULTS, **presets.options(self.seat, self.preset)}
        for name in ("recline", "grip_angle", "steer_limit", "lean_gain", "hands", "gaze", "head_tilt",
                     "seat_forward", "seat_height", "seat_side", "adjust_seat", "shift_hand", "grip_fingers",
                     "steering_style", "grip_offset_L", "grip_offset_R", "wrist_roll", "curl", "shift_reach",
                     "shift_hold", "shift_return", "arc_height"):
            values[name] = getattr(self, name)
        return values


def _character(context):
    arm = context.scene.apex_driver.character
    if arm is None:
        arm = character.armature_of(context.active_object)
    if arm is None:
        raise ValueError("Pick a character first.")
    return arm


def _bound(context):
    root = binding.binding_of(_character(context), context.scene)
    if root is None:
        raise ValueError("This character is not seated.")
    return root


class DriverOperator(ApexOperator):
    @classmethod
    def poll(cls, context):
        if not super().poll(context):
            return False
        d = context.scene.apex_driver
        if d.character is None and character.armature_of(context.active_object) is None:
            cls.poll_message_set("Pick a character first.")
            return False
        return True


class APEX_OT_char_refresh(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.char_refresh"
    bl_label = "Scan Character Folder"
    bl_description = "List the model files in the character folder without opening them"

    def run(self, context):
        prefs = state.preferences()
        folder = prefs.characters_path if prefs else ""
        if not folder or not Path(bpy.path.abspath(folder)).is_dir():
            raise ValueError("Set the Character Folder in the add-on preferences.")
        d = context.scene.apex_driver
        d.files.clear()
        for entry in character.catalogue(bpy.path.abspath(folder)):
            item = d.files.add()
            item.name, item.path, item.group = entry["name"], entry["path"], entry["group"]
            item.format, item.size_mb = entry["format"], entry["size"] / 1e6
        self.report({"INFO"}, f"{len(d.files)} model files")


class APEX_OT_char_import(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.char_import"
    bl_label = "Import Character"
    bl_description = "Bring the selected model into the scene (scripts inside the file are not run)"

    filepath: StringProperty(subtype="FILE_PATH", options={"SKIP_SAVE"})

    def run(self, context):
        d = context.scene.apex_driver
        path = self.filepath
        if not path:
            if not 0 <= d.file_index < len(d.files):
                raise ValueError("Scan the folder and select a model first.")
            path = d.files[d.file_index].path
        prefs = state.preferences()
        textures = bpy.path.abspath(prefs.textures_path) if prefs and prefs.textures_path else ""
        arm, notes = character.import_character(context, path, textures)
        d.character = arm
        for note in notes:
            self.report({"WARNING"}, note)


class APEX_OT_char_use(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.char_use"
    bl_label = "Use Selected"
    bl_description = "Take the skeleton of the active object, or of the active collection"

    def run(self, context):
        arm = character.armature_of(context.active_object)
        if arm is None and context.collection is not None:
            arm = character.primary_armature(context.collection)
        if arm is None:
            raise ValueError("Select a character armature or one of its meshes.")
        context.scene.apex_driver.character = arm


class APEX_OT_map_role(DriverOperator, bpy.types.Operator):
    bl_idname = "apex.map_role"
    bl_label = "Use Active Bone"
    bl_description = "Give the chosen role to the active bone (Pose or Edit Mode)"

    def run(self, context):
        bone = context.active_bone
        if bone is None:
            raise ValueError("Select a bone in Pose Mode first.")
        character.assign_role(_character(context), context.scene.apex_driver.role, bone.name)


class APEX_OT_map_reset(DriverOperator, bpy.types.Operator):
    bl_idname = "apex.map_reset"
    bl_label = "Automatic Mapping"

    def run(self, context):
        character.reset_mapping(_character(context))


class APEX_OT_map_file(DriverOperator, bpy.types.Operator):
    bl_idname = "apex.map_file"
    bl_label = "Rig Profile File"

    filepath: StringProperty(subtype="FILE_PATH")
    save: BoolProperty()

    def invoke(self, context, event):
        if not self.filepath:
            self.filepath = f"{_character(context).name}.apxrig.json"
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def run(self, context):
        arm = _character(context)
        if self.save:
            character.save_profile(arm, bpy.path.abspath(self.filepath))
        else:
            character.load_profile(arm, bpy.path.abspath(self.filepath))


class APEX_OT_driver_assign(DriverOperator, bpy.types.Operator):
    bl_idname = "apex.driver_assign"
    bl_label = "Seat Character"
    bl_description = "Sit the character in the chosen seat of the active car, or apply new seat settings"
    needs = "RIG"

    def run(self, context):
        d = context.scene.apex_driver
        arm, col = _character(context), vehicle(context)
        old = binding.binding_of(arm, context.scene)
        animated = None
        if old is not None:
            animated = old.get("apx_signature")
            binding.release(context, old)
        root = binding.assign(context, col, arm, d.seat, d.options(), d.share_seat, use_corrections=d.use_corrections)
        if animated:
            start, end, _signature = json.loads(animated)
            animate.generate(context, root, start, end)
        for line in diagnostics.warnings(context, root):
            self.report({"WARNING"}, line)


class APEX_OT_driver_release(DriverOperator, bpy.types.Operator):
    bl_idname = "apex.driver_release"
    bl_label = "Release Character"
    bl_description = "Remove everything Apex added; the character's own data and animation are untouched"

    def run(self, context):
        binding.release(context, _bound(context))


class APEX_OT_driver_animate(DriverOperator, bpy.types.Operator):
    bl_idname = "apex.driver_animate"
    bl_label = "Animate from Car"
    bl_description = "Key shifting, pedal and body motion for the scene's drive frame range"
    needs = "RIG"

    def run(self, context):
        s = context.scene.apex
        counts = animate.generate(context, _bound(context), s.start, s.end)
        self.report({"INFO"}, ", ".join(f"{v} {k}" for k, v in counts.items()))


class APEX_OT_driver_clear(DriverOperator, bpy.types.Operator):
    bl_idname = "apex.driver_clear"
    bl_label = "Clear Driver Animation"

    def run(self, context):
        animate.clear(context, _bound(context))


class APEX_OT_driver_bake(DriverOperator, bpy.types.Operator):
    bl_idname = "apex.driver_bake"
    bl_label = "Bake"
    bl_description = "Write ordinary keyframes into a copy of the character's action"
    needs = "RIG"

    everyone: BoolProperty(name="All Seated Characters")
    remove: BoolProperty(name="Back to Live")

    def run(self, context):
        s = context.scene.apex
        roots = binding.bindings(context.scene) if self.everyone else [_bound(context)]
        if self.remove:
            for root in roots:
                animate.unbake(context, root)
        else:
            animate.bake_all(context, roots, s.start, s.end)


class APEX_OT_driver_accessory(DriverOperator, bpy.types.Operator):
    bl_idname = "apex.driver_accessory"
    bl_label = "Hide / Show Weapons"
    bl_description = "Toggle the character's weapon meshes"

    def run(self, context):
        found = [m for m in character.meshes_of(_character(context)) if "weapon" in m.name.lower()]
        if not found:
            raise ValueError("No mesh named like a weapon.")
        hide = not found[0].hide_render
        for mesh in found:
            mesh.hide_render = hide
            mesh.hide_set(hide)


class APEX_OT_driver_check(DriverOperator, bpy.types.Operator):
    bl_idname = "apex.driver_check"
    bl_label = "Estimate Clipping"
    needs = "RIG"

    def run(self, context):
        shares = diagnostics.clipping(context, _bound(context))
        text = ", ".join(f"{region} {share:.0%}" for region, share in sorted(shares.items()))
        self.report({"INFO"}, "Beyond a car surface (estimate): " + (text or "nothing measured"))


CAMERAS = {  # name: (position, target, lens), relative to the pelvis
    "FACE": ((-0.25, -0.85, 0.72), (0.0, 0.0, 0.62), 50),
    "HANDS": ((-0.3, 0.22, 0.72), (0.02, -0.45, 0.05), 22),
    "SHIFTER": ((-0.15, 0.05, 0.62), (-0.3, -0.35, 0.08), 28),
    "FEET": ((-0.42, -0.05, 0.3), (0.02, -0.72, -0.22), 22),
}


class APEX_OT_driver_camera(DriverOperator, bpy.types.Operator):
    bl_idname = "apex.driver_camera"
    bl_label = "Character Camera"
    bl_description = "Add a camera inside the car aimed at this character and make it active"
    needs = "RIG"

    kind: EnumProperty(items=[(k, k.title(), "") for k in CAMERAS])

    def run(self, context):
        root = _bound(context)
        col = animate.vehicle_of(context, root)
        seat = Vector(cabin.seat(col, binding.info(root)["seat"])["point"])
        position, target, lens = CAMERAS[self.kind]
        mirror = 1.0 if seat.x >= 0 else -1.0
        place = seat + Vector((position[0] * mirror, position[1], position[2]))
        aim = seat + Vector((target[0] * mirror, target[1], target[2]))
        data = bpy.data.cameras.new(f"APX_{self.kind.title()}")
        data.lens, data.clip_start = lens, 0.02
        camera = bpy.data.objects.new(data.name, data)
        context.scene.collection.objects.link(camera)
        camera.parent = vscene.rig_of(col)
        camera.location = place
        camera.rotation_euler = (aim - place).to_track_quat("-Z", "Y").to_euler()
        context.scene.camera = camera


class APEX_OT_driver_targets(DriverOperator, bpy.types.Operator):
    bl_idname = "apex.driver_targets"
    bl_label = "Show Anchors"
    bl_description = "Show or hide the grip, pole and foot targets so they can be moved"

    def run(self, context):
        found = [o for n, o in binding.helpers_of(_bound(context)).items() if n.startswith(binding.ADJUSTABLE)]
        hide = not found[0].hide_get()
        for obj in found:
            obj.hide_set(hide)
            obj.show_in_front = True
            obj.show_name = not hide


class APEX_OT_driver_anchor_select(DriverOperator, bpy.types.Operator):
    bl_idname = "apex.driver_anchor_select"
    bl_label = "Select Anchor"
    bl_description = "Select this target; move or rotate it to correct the pose"

    anchor: bpy.props.StringProperty()

    def run(self, context):
        obj = binding.helpers_of(_bound(context)).get(self.anchor)
        if obj is None:
            raise ValueError("This character has no such target.")
        if context.object and context.object.mode != "OBJECT":
            bpy.ops.object.mode_set(mode="OBJECT")
        for other in context.selected_objects:
            other.select_set(False)
        obj.hide_set(False)
        obj.show_in_front = True
        obj.select_set(True)
        context.view_layer.objects.active = obj


class APEX_OT_driver_corrections(DriverOperator, bpy.types.Operator):
    bl_idname = "apex.driver_corrections"
    bl_label = "Save Corrections"
    bl_description = "Remember the moved targets for this character in this car model (stored on the character)"

    reset: BoolProperty(name="Reset Pose")

    def run(self, context):
        root = _bound(context)
        if self.reset:
            binding.forget_corrections(context, root)
            self.report({"INFO"}, "Targets back to the automatic pose")
        else:
            count = binding.save_corrections(context, root)
            self.report({"INFO"}, f"{count} corrected targets saved; save the .blend to keep them")


class APEX_OT_driver_reach(DriverOperator, bpy.types.Operator):
    bl_idname = "apex.driver_reach"
    bl_label = "Reach for Switch"
    bl_description = "Key a hand going to a target you place (window switch, start button) at the current frame"

    side: EnumProperty(name="Hand", items=[("L", "Left", ""), ("R", "Right", "")], default="R")

    def run(self, context):
        root = _bound(context)
        new = f"reach_{self.side}" not in binding.helpers_of(root)
        target = binding.add_reach(context, root, self.side)
        fps = context.scene.render.fps / context.scene.render.fps_base
        now = context.scene.frame_current
        for offset, value in ((-0.5, 0.0), (0.0, 1.0), (0.3, 1.0), (0.85, 0.0)):
            root["w_reach"] = value
            root.keyframe_insert('["w_reach"]', frame=max(1, round(now + offset * fps)))
        context.scene.frame_set(now)
        if new:
            self.report({"INFO"}, f"Move {target.name} onto the switch")


class APEX_OT_driver_contacts(DriverOperator, bpy.types.Operator):
    bl_idname = "apex.driver_contacts"
    bl_label = "Measure Contacts"
    needs = "RIG"

    def run(self, context):
        s = context.scene.apex
        found = diagnostics.contacts(context, _bound(context), s.start, s.end)
        self.report({"INFO"}, "Largest gap to target: " + ", ".join(
            f"{limb} {row['max_cm']:.1f} cm" for limb, row in found.items()))


class APEX_UL_characters(bpy.types.UIList):
    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        row = layout.row()
        row.label(text=f"{item.group}/{item.name}" if item.group else item.name, icon="ARMATURE_DATA")
        row.label(text=f"{item.format}  {item.size_mb:.0f} MB")


class APEX_PT_driver(Panel, bpy.types.Panel):
    bl_idname = "APEX_PT_driver"
    bl_label = "Driver Studio"

    def draw(self, context):
        layout = self.layout
        d = context.scene.apex_driver
        box = layout.box()
        box.label(text="Character")
        row = box.row(align=True)
        row.prop(d, "character", text="")
        row.operator("apex.char_use", text="", icon="EYEDROPPER")
        row = box.row(align=True)
        row.operator("apex.char_refresh", icon="FILE_REFRESH")
        if d.files:
            box.template_list("APEX_UL_characters", "", d, "files", d, "file_index", rows=3)
            box.operator("apex.char_import", icon="IMPORT")
        arm = d.character or character.armature_of(context.active_object)
        if arm is None:
            return
        mapping = character.mapping_of(arm)
        box = layout.box()
        box.label(text=f"Rig: {mapping.family.title()}, confidence {mapping.confidence:.0%}",
                  icon="CHECKMARK" if not mapping.missing else "ERROR")
        if mapping.missing:
            box.label(text="Missing: " + ", ".join(mapping.missing[:4]))
        for note in mapping.notes[:3]:
            box.label(text=note, icon="INFO")
        row = box.row(align=True)
        row.prop(d, "role", text="")
        row.operator("apex.map_role", text="Use Active Bone")
        box.label(text=f"{d.role}: {mapping.roles.get(d.role, '-')}")
        row = box.row(align=True)
        row.operator("apex.map_reset", text="Auto")
        row.operator("apex.map_file", text="Save").save = True
        row.operator("apex.map_file", text="Load").save = False


class APEX_PT_seating(Panel, bpy.types.Panel):
    bl_idname = "APEX_PT_seating"
    bl_label = "Seating"
    bl_parent_id = "APEX_PT_driver"
    bl_options = set()

    def draw(self, context):
        layout = self.layout
        d = context.scene.apex_driver
        col = vscene.active_vehicle(context)
        if col is None:
            layout.label(text="Import a car in the Garage first.", icon="INFO")
            return
        layout.label(text=vscene.get_data(col).get("display_name", col.name), icon="AUTO")
        layout.prop(d, "seat")
        layout.prop(d, "preset")
        column = layout.column(align=True)
        column.prop(d, "recline")
        column.prop(d, "seat_forward")
        column.prop(d, "seat_height")
        column.prop(d, "seat_side")
        layout.prop(d, "hands")
        if d.seat == "DRIVER":
            layout.prop(d, "steering_style")
        if context.scene.apex_look.advanced:
            layout.prop(d, "adjust_seat")
            if d.seat == "DRIVER":
                column = layout.column(align=True)
                column.prop(d, "grip_angle")
                column.prop(d, "steer_limit")
                layout.prop(d, "shift_hand")
                column = layout.column(align=True)
                column.prop(d, "grip_offset_L")
                column.prop(d, "grip_offset_R")
                column.prop(d, "wrist_roll")
                column.prop(d, "curl")
                column = layout.column(align=True)
                column.prop(d, "shift_reach")
                column.prop(d, "shift_hold")
                column.prop(d, "shift_return")
                column.prop(d, "arc_height")
            column = layout.column(align=True)
            column.prop(d, "gaze")
            column.prop(d, "head_tilt")
            layout.prop(d, "grip_fingers")
            layout.prop(d, "share_seat")
            layout.prop(d, "use_corrections")
        arm = d.character or character.armature_of(context.active_object)
        seated = arm is not None and binding.binding_of(arm, context.scene) is not None
        row = layout.row(align=True)
        row.operator("apex.driver_assign", text="Apply Seat Settings" if seated else "Seat Character",
                     icon="USER")
        row.operator("apex.driver_release", text="", icon="X")


class APEX_PT_driving(Panel, bpy.types.Panel):
    bl_idname = "APEX_PT_driving"
    bl_label = "Driving Animation"
    bl_parent_id = "APEX_PT_driver"

    def draw(self, context):
        layout = self.layout
        d = context.scene.apex_driver
        arm = d.character or character.armature_of(context.active_object)
        root = binding.binding_of(arm, context.scene) if arm else None
        if root is None:
            layout.label(text="Seat the character first.", icon="INFO")
            return
        s = context.scene.apex
        row = layout.row(align=True)
        row.prop(s, "start")
        row.prop(s, "end")
        layout.prop(d, "lean_gain")
        row = layout.row(align=True)
        row.operator("apex.driver_animate", icon="ACTION")
        row.operator("apex.driver_clear", text="", icon="TRASH")
        box = layout.box()
        box.label(text="Apex control (0 = your own animation)")
        grid = box.grid_flow(columns=2, align=True)
        for name, label in (("inf_hand_L", "Left Hand"), ("inf_hand_R", "Right Hand"), ("inf_foot_L", "Left Foot"),
                            ("inf_foot_R", "Right Foot"), ("inf_torso", "Torso"), ("inf_head", "Head")):
            grid.prop(root, f'["{name}"]', text=label, slider=True)
        box.prop(root, '["gaze"]', text="Look (rad)")
        box.prop(root, '["head_tilt"]', text="Head Tilt (rad)")
        baked = bool(root.get("apx_baked"))
        row = layout.row(align=True)
        row.operator("apex.driver_bake", text="Re-bake" if baked else "Bake", icon="REC")
        if baked:
            row.operator("apex.driver_bake", text="Back to Live").remove = True
        layout.operator("apex.driver_bake", text="Bake All Seated").everyone = True
        row = layout.row(align=True)
        for kind in CAMERAS:
            row.operator("apex.driver_camera", text=kind.title()).kind = kind


class APEX_PT_corrections(Panel, bpy.types.Panel):
    bl_idname = "APEX_PT_corrections"
    bl_label = "Hand and Foot Corrections"
    bl_parent_id = "APEX_PT_driver"

    def draw(self, context):
        layout = self.layout
        d = context.scene.apex_driver
        arm = d.character or character.armature_of(context.active_object)
        root = binding.binding_of(arm, context.scene) if arm else None
        if root is None:
            layout.label(text="Seat the character first.", icon="INFO")
            return
        layout.operator("apex.driver_targets", icon="HIDE_OFF")
        names = binding.helpers_of(root)
        grid = layout.grid_flow(columns=2, align=True)
        for name, label in (("grip_L", "Left Grip"), ("grip_R", "Right Grip"), ("elbow_L", "Left Elbow"),
                            ("elbow_R", "Right Elbow"), ("knee_L", "Left Knee"), ("knee_R", "Right Knee"),
                            ("rest_foot_L", "Left Foot"), ("rest_foot_R", "Right Foot"),
                            ("press_foot_R", "Brake Foot"), ("press_foot_L", "Clutch Foot"),
                            ("knob_L", "Gear Knob"), ("knob_R", "Gear Knob")):
            if name in names:
                grid.operator("apex.driver_anchor_select", text=label).anchor = name
        row = layout.row(align=True)
        row.operator("apex.driver_corrections", text="Save", icon="FILE_TICK")
        row.operator("apex.driver_corrections", text="Reset Pose", icon="LOOP_BACK").reset = True
        row = layout.row(align=True)
        row.operator("apex.driver_reach", text="Left Hand Reach").side = "L"
        row.operator("apex.driver_reach", text="Right Hand Reach").side = "R"


class APEX_PT_driver_diag(Panel, bpy.types.Panel):
    bl_idname = "APEX_PT_driver_diag"
    bl_label = "Checks"
    bl_parent_id = "APEX_PT_driver"

    def draw(self, context):
        layout = self.layout
        d = context.scene.apex_driver
        arm = d.character or character.armature_of(context.active_object)
        root = binding.binding_of(arm, context.scene) if arm else None
        if root is None:
            layout.label(text="Seat the character first.", icon="INFO")
            return
        report = binding.info(root)["report"]
        layout.label(text=f"Height {report['height_m']} m, recline {report['recline_deg']}°, "
                          f"lean {report['lean_deg']}°")
        try:
            warnings = diagnostics.warnings(context, root)
        except ValueError as exc:
            warnings = [str(exc)]
        for line in warnings:
            layout.label(text=line, icon="ERROR")
        layout.operator("apex.driver_check")
        layout.operator("apex.driver_contacts")
        layout.operator("apex.driver_accessory")


CLASSES = (ApexCharacterItem, ApexDriver, APEX_OT_char_refresh, APEX_OT_char_import, APEX_OT_char_use,
           APEX_OT_map_role, APEX_OT_map_reset, APEX_OT_map_file, APEX_OT_driver_assign, APEX_OT_driver_release,
           APEX_OT_driver_animate, APEX_OT_driver_clear, APEX_OT_driver_bake, APEX_OT_driver_accessory,
           APEX_OT_driver_check, APEX_OT_driver_camera,
           APEX_OT_driver_targets, APEX_OT_driver_anchor_select, APEX_OT_driver_corrections, APEX_OT_driver_reach,
           APEX_OT_driver_contacts, APEX_UL_characters, APEX_PT_driver, APEX_PT_seating,
           APEX_PT_driving, APEX_PT_corrections, APEX_PT_driver_diag)
