# SPDX-License-Identifier: GPL-3.0-or-later
"""Driving, effects, capture and camera operators."""
from pathlib import Path

import bpy
from bpy.props import BoolProperty, EnumProperty, StringProperty

from ..animation import drive, presets
from ..cinematics import cameras
from ..telemetry import apply as telemetry_apply
from ..telemetry import capture, recording
from ..vfx import effects
from .ops_garage import ApexOperator
from .ops_vehicle import vehicle

_session = {"capture": None, "recording": None}


class APEX_OT_solve(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.solve"
    bl_label = "Solve Wheels + Suspension"
    bl_description = "Compute wheel spin, steering and body motion from the car's animation (your keys are kept)"
    needs = "RIG"

    def run(self, context):
        s = context.scene.apex
        if s.end <= s.start:
            raise ValueError("End must be after Start.")
        drive.solve(context, vehicle(context), s.start, s.end, ground=s.ground, auto_steer=s.auto_steer,
                    stiffness=s.suspension_stiffness, damping=s.suspension_damping)
        self.report({"INFO"}, f"Solved frames {s.start}-{s.end}")


class APEX_OT_clear_solve(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.clear_solve"
    bl_label = "Clear Solved Motion"
    bl_description = "Remove computed channels only; hand-made keys stay"
    needs = "RIG"

    def run(self, context):
        drive.clear(vehicle(context))


class APEX_OT_demo_path(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.demo_path"
    bl_label = "New Path"
    bl_description = "Add an editable Bezier path"
    needs = "VEHICLE"

    kind: EnumProperty(items=[("S", "S-Bend", ""), ("CORNER", "Corner", ""), ("STRAIGHT", "Straight", "")])

    def run(self, context):
        context.scene.apex.path = drive.make_demo_path(context, vehicle(context), self.kind)


class APEX_OT_attach_path(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.attach_path"
    bl_label = "Drive Along Path"
    needs = "RIG"

    def run(self, context):
        s = context.scene.apex
        col = vehicle(context)
        drive.attach_path(context, col, s.path, s.start, s.end, s.reverse, s.easing, distance=s.distance)
        drive.solve(context, col, s.start, s.end, ground=s.ground, auto_steer=s.auto_steer,
                    stiffness=s.suspension_stiffness, damping=s.suspension_damping)
        context.scene.frame_end = max(context.scene.frame_end, s.end)


class APEX_OT_detach_path(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.detach_path"
    bl_label = "Detach from Path"
    needs = "RIG"

    def run(self, context):
        drive.detach_path(vehicle(context))


class APEX_OT_from_speed(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.from_speed"
    bl_label = "Drive From Speed Keys"
    bl_description = "Integrate the keyed Speed Target and Steering into movement of CTRL_Master"
    needs = "RIG"

    def run(self, context):
        s = context.scene.apex
        col = vehicle(context)
        drive.drive_from_speed(context, col, s.start, s.end)
        drive.solve(context, col, s.start, s.end, ground=s.ground, auto_steer=False,
                    stiffness=s.suspension_stiffness, damping=s.suspension_damping)


class APEX_OT_bake(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.bake"
    bl_label = "Bake to Keyframes"
    bl_description = "Replace constraints and drivers of the controllers with plain keyframes"
    needs = "RIG"

    selected_only: BoolProperty(name="Selected Bones Only")

    def run(self, context):
        s = context.scene.apex
        count = drive.bake(context, vehicle(context), s.start, s.end, self.selected_only)
        self.report({"INFO"}, f"Baked {count} bones. Rebuild the rig to restore automatic behaviour.")


class APEX_OT_push_nla(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.push_nla"
    bl_label = "Push Down to NLA"
    needs = "RIG"

    def run(self, context):
        drive.push_to_nla(vehicle(context))


class APEX_OT_preset(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.preset"
    bl_label = "Apply Animation Preset"
    bl_description = "Write editable keyframes from the Start frame"
    needs = "RIG"

    def run(self, context):
        s = context.scene.apex
        end = presets.apply(context, vehicle(context), s.preset, s.start, s.preset_speed, s.preset_intensity,
                            int(s.preset_direction))
        s.end = end


class APEX_OT_clear_animation(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.clear_animation"
    bl_label = "Clear All Car Animation"
    bl_description = "Delete every keyframe on this car's rig and detach it from paths"
    needs = "RIG"

    def run(self, context):
        presets.clear_animation(vehicle(context))

    def invoke(self, context, event):
        return context.window_manager.invoke_confirm(self, event)


def _frames(context):
    s = context.scene.apex
    if s.end <= s.start:
        raise ValueError("End must be after Start.")
    return s.start, s.end


class APEX_OT_vfx(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.vfx_build"
    bl_label = "Generate Effect"
    bl_description = "Bake the effect for the Start-End range; regenerate after changing the animation"
    needs = "RIG"

    effect: EnumProperty(items=[("PARTICLES", "Tyre Effect", ""), ("FLAME", "Exhaust Flames", ""),
                                ("HEAT", "Brake Heat", ""), ("SPEED", "Speed Lines", ""),
                                ("BEAMS", "Headlight Beams", "")])

    def run(self, context):
        col = vehicle(context)
        v = col.apex
        start, end = _frames(context)
        if self.effect == "PARTICLES":
            count = effects.build_particles(
                context, col, start, end, kind=v.vfx_kind, style=v.vfx_style, quality=v.vfx_quality,
                volumetric=v.vfx_volumetric, intensity=v.vfx_intensity, size=v.vfx_size, lifetime=v.vfx_lifetime,
                expansion=v.vfx_expansion, turbulence=v.vfx_turbulence,
                color=list(v.vfx_color) if v.vfx_use_color else None, wind=list(v.vfx_wind), ground=v.vfx_ground,
                seed=v.vfx_seed, auto_burnout=v.vfx_auto_burnout, auto_drift=v.vfx_auto_drift,
                auto_brake=v.vfx_auto_brake, auto_driving=v.vfx_auto_driving, skid_marks=v.vfx_skid_marks)
            if not count:
                self.report({"WARNING"}, "Nothing triggered the effect. Key the Smoke channel, apply a burnout or "
                                         "drift preset, or enable While Driving.")
            else:
                self.report({"INFO"}, f"{count} particles")
        elif self.effect == "FLAME":
            effects.build_flames(context, col, start, end, auto=v.flame_auto, length=v.flame_length,
                                 radius=v.flame_radius, style=v.vfx_style, base=tuple(v.flame_core),
                                 tip=tuple(v.flame_tip), light=v.flame_light, seed=v.vfx_seed)
        elif self.effect == "HEAT":
            peak = effects.build_brake_heat(context, col, start, end, v.heat_gain)
            self.report({"INFO"}, f"Peak disc heat {peak:.0%}")
        elif self.effect == "BEAMS":
            effects.build_headlights(context, col)
        else:
            effects.build_speed_lines(context, col, seed=v.vfx_seed)


class APEX_OT_vfx_clear(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.vfx_clear"
    bl_label = "Clear Effects"
    needs = "VEHICLE"

    def run(self, context):
        effects.clear_all(vehicle(context))


def _poll_capture():
    cap = _session["capture"]
    if cap is None or cap.socket is None:
        return None
    cap.poll()
    for window in bpy.context.window_manager.windows:
        window.scene.apex.capture_status = cap.status()
        for area in window.screen.areas:
            if area.type == "VIEW_3D":
                area.tag_redraw()
    return 1 / 120


def capturing():
    cap = _session["capture"]
    return cap is not None and cap.socket is not None


def stop_capture():
    cap = _session["capture"]
    if cap is not None:
        cap.poll()
        cap.stop()
    if bpy.app.timers.is_registered(_poll_capture):
        bpy.app.timers.unregister(_poll_capture)


class APEX_OT_capture_start(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.capture_start"
    bl_label = "Start Recording"
    bl_description = "Listen for the game's telemetry over UDP until you press Stop"

    @classmethod
    def poll(cls, context):
        return not capturing()

    def run(self, context):
        s = context.scene.apex
        cap = capture.Capture(s.capture_game, host=s.capture_host,
                              port=s.capture_port if s.capture_game == "FH6" else 0)
        cap.start()
        _session["capture"] = cap
        s.capture_status = cap.status()
        bpy.app.timers.register(_poll_capture)


class APEX_OT_capture_stop(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.capture_stop"
    bl_label = "Stop Recording"

    filepath: StringProperty(subtype="FILE_PATH")

    @classmethod
    def poll(cls, context):
        return capturing()

    def run(self, context):
        s = context.scene.apex
        stop_capture()
        cap = _session["capture"]
        data = cap.recording()  # raises if nothing arrived
        folder = Path(bpy.data.filepath).parent if bpy.data.filepath else Path.home()
        path = Path(self.filepath) if self.filepath else \
            folder / f"apex_{cap.game}_{data['timestamp'].replace(':', '-')}.apxrec"
        recording.save(path, data)
        s.recording_file = str(path)
        s.capture_status = f"Saved {data['duration']:.1f} s to {path.name}"
        self.report({"INFO"}, s.capture_status)


class APEX_OT_apply_recording(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.apply_recording"
    bl_label = "Apply Recording"
    bl_description = "Convert the recording to keyframes on the active car, starting at its current position"
    needs = "RIG"

    def run(self, context):
        s = context.scene.apex
        data = recording.load(bpy.path.abspath(s.recording_file))
        end, missing = telemetry_apply.apply(
            context, vehicle(context), data, start=s.start, trim_start=s.trim_start, trim_end=s.trim_end,
            speed=s.play_speed, smoothing=s.smoothing, reduce=s.reduce_keys, rotate=s.rotate_recording,
            influence=s.influence)
        s.end = end
        if missing:
            self.report({"WARNING"}, f"Recording has no data for: {', '.join(missing)}")


class APEX_OT_camera(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.add_camera"
    bl_label = "Add Camera"
    needs = "VEHICLE"

    def run(self, context):
        cameras.create(context, vehicle(context), context.scene.apex.camera_preset)


class APEX_OT_camera_adjust(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.camera_adjust"
    bl_label = "Apply to Active Camera"
    bl_description = "Apply shake and follow smoothing to the scene camera"

    @classmethod
    def poll(cls, context):
        camera = context.scene.camera
        if camera is None or not camera.get("apx_camera"):
            cls.poll_message_set("The scene camera must be one made by Apex Studio.")
            return False
        return True

    def run(self, context):
        s = context.scene.apex
        camera = context.scene.camera
        cameras.set_shake(camera, s.shake)
        if camera.parent is not None:
            cameras.set_smoothing(context, camera, s.follow_lag)


class APEX_OT_studio(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.studio"
    bl_label = "Create Studio Lighting"

    remove: BoolProperty()

    def run(self, context):
        s = context.scene.apex
        if self.remove:
            cameras.remove_studio()
        else:
            cameras.studio(context, wet=s.wet_floor, hdri=bpy.path.abspath(s.hdri) if s.hdri else "",
                           brightness=s.studio_brightness)


CLASSES = (APEX_OT_solve, APEX_OT_clear_solve, APEX_OT_demo_path, APEX_OT_attach_path, APEX_OT_detach_path,
           APEX_OT_from_speed, APEX_OT_bake, APEX_OT_push_nla, APEX_OT_preset, APEX_OT_clear_animation,
           APEX_OT_vfx, APEX_OT_vfx_clear, APEX_OT_capture_start, APEX_OT_capture_stop, APEX_OT_apply_recording,
           APEX_OT_camera, APEX_OT_camera_adjust, APEX_OT_studio)
