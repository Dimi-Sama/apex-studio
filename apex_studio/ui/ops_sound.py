# SPDX-License-Identifier: GPL-3.0-or-later
"""Interior and Sound Lab operators and panels."""
import json
from pathlib import Path

import bpy
from bpy.props import BoolProperty, EnumProperty, FloatProperty, StringProperty

from ..animation import keys, sync
from ..core import scene as vscene
from ..core import upgrade
from ..rigging import interior, manual
from ..sound_lab import bake, profiles, render
from ..sound_lab.sources import ac, custom
from . import state
from .ops_garage import ApexOperator
from .ops_vehicle import vehicle
from .panels import VehiclePanel, _need_rig

WINDOWS = ("window_FL", "window_FR", "window_RL", "window_RR")


# ---- interior ---------------------------------------------------------------

class APEX_OT_upgrade(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.upgrade"
    bl_label = "Upgrade Vehicle"
    bl_description = "Add the interior controls to a car saved by an older version; animation and look are kept"
    needs = "VEHICLE"

    def run(self, context):
        prefs = state.preferences()
        extra = [prefs.library_path] if prefs and prefs.library_path else [state.DEFAULT_LIBRARY]
        for line in upgrade.upgrade(context, vehicle(context), extra):
            self.report({"INFO"}, line)


class APEX_OT_gearbox(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.gearbox"
    bl_label = "Apply Gearbox"
    bl_description = "Rebuild the gear lever motion for this transmission"
    needs = "RIG"

    def run(self, context):
        col = vehicle(context)
        v = col.apex
        interior.set_gearbox(col, context, type=v.gear_type, gears=v.gear_count, reverse=v.reverse_place,
                             push_down=v.push_down)


class APEX_OT_select_gear(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.select_gear"
    bl_label = "Select Gear"
    bl_description = "Set and key the manual gear at the current frame"
    needs = "RIG"

    gear: bpy.props.IntProperty()

    def run(self, context):
        rig = vscene.rig_of(vehicle(context))
        rig["gear"] = float(self.gear)
        rig["override_gear"] = 1.0
        rig.keyframe_insert('["gear"]', frame=context.scene.frame_current)
        keys.step(rig, '["gear"]')  # a gear is engaged or not: no values in between
        rig.update_tag()


class APEX_OT_shifts(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.generate_shifts"
    bl_label = "Generate Gear Changes"
    bl_description = ("Create clutch, throttle, rpm and lever motion from the car's movement "
                      "(or from your gear keys)")
    needs = "RIG"

    def run(self, context):
        s, col = context.scene.apex, vehicle(context)
        count = sync.generate(context, col, s.start, s.end, col.apex.shift_style, col.apex.rev_match)
        self.report({"INFO"}, f"{count} gear changes")


class APEX_OT_neutral_rev(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.neutral_rev"
    bl_label = "Rev in Neutral"
    bl_description = "Two throttle blips starting at the current frame"
    needs = "RIG"

    def run(self, context):
        sync.neutral_rev(context, vehicle(context), context.scene.frame_current)


class APEX_OT_clear_shifts(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.clear_shifts"
    bl_label = "Clear Generated Shifts"
    bl_description = "Remove generated clutch, gear, rpm and lever motion; your keys stay"
    needs = "RIG"

    def run(self, context):
        sync.clear(vehicle(context))


class APEX_OT_windows(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.windows"
    bl_label = "Set All Windows"
    needs = "RIG"

    amount: FloatProperty(min=0.0, max=1.0)
    key: BoolProperty(name="Keyframe", default=False)

    def run(self, context):
        rig = vscene.rig_of(vehicle(context))
        for name in WINDOWS:
            rig[name] = self.amount
            if self.key:
                rig.keyframe_insert(f'["{name}"]', frame=context.scene.frame_current)
        rig.update_tag()


class APEX_OT_travel(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.part_travel"
    bl_label = "Adjust Travel"
    bl_description = "Change how far a window slides or a pedal, handbrake or lamp swings"
    needs = "RIG"

    part: StringProperty()
    amount: FloatProperty(name="Travel (m or rad)")

    def invoke(self, context, _event):
        part = vscene.get_data(vehicle(context)).get("movables", {}).get(self.part, {})
        self.amount = part.get("travel" if part.get("kind") == "slide" else "open_angle", 0.0)
        return context.window_manager.invoke_props_dialog(self)

    def run(self, context):
        interior.set_travel(vehicle(context), context, self.part, travel=self.amount)


class APEX_OT_bind(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.bind_vertices"
    bl_label = "Move Selected Vertices With Part"
    bl_description = "Edit Mode: make only the selected vertices of this mesh follow the chosen part"
    needs = "VEHICLE"

    def run(self, context):
        col, obj = vehicle(context), context.active_object
        if obj is None or obj.type != "MESH":
            raise ValueError("Select a mesh of the car and pick vertices in Edit Mode.")
        mode = obj.mode
        if mode == "EDIT":
            bpy.ops.object.mode_set(mode="OBJECT")
        indices = [v.index for v in obj.data.vertices if v.select]
        key = col.apex.assign_movable
        count = manual.bind_vertices(col, obj, indices, key)
        self.report({"INFO"}, f"{count} vertices now move with {key}")


class APEX_OT_anchors(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.driver_anchors"
    bl_label = "Add Driver Attach Points"
    bl_description = "Empties on the wheel, gear knob, handbrake, pedals, seat and head for a character rig"
    needs = "RIG"

    def run(self, context):
        self.report({"INFO"}, f"{len(interior.create_anchors(vehicle(context), context))} attach points")


# ---- sound ------------------------------------------------------------------

def cars_dir():
    return state.status("AC").cars_dir


def rigged_vehicles(context):
    found = []
    for col in context.scene.collection.children_recursive:
        if "apx_vehicle" in col and vscene.rig_of(col) is not None:
            found.append(col)
    return found


def bake_settings(scene):
    s = scene.apex_sound
    return render.Settings(
        rate=int(s.rate), bits=int(s.bits), perspective=s.perspective, normalise=s.normalise, limiter=s.limiter,
        fade_in=s.fade_in, fade_out=s.fade_out, doppler=s.doppler, muffle=s.muffle, seed=s.seed,
        engine_start=s.engine_start, engine_stop=s.engine_stop, surface=s.surface,
        volumes={name: getattr(s, f"volume_{name.lower()}") for name in render.spatial.STEMS})


def output_folder(scene):
    text = scene.apex_sound.output or "//audio/"
    if text.startswith("//") and not bpy.data.filepath:
        raise ValueError("Save the .blend file first, or choose an output folder.")
    return Path(bpy.path.abspath(text))


class APEX_OT_sound_assign(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.sound_assign"
    bl_label = "Use This Sound"
    bl_description = "Give the active car the chosen sound source"
    needs = "VEHICLE"

    def run(self, context):
        s, col = context.scene.apex_sound, vehicle(context)
        if s.source == "AUTO":
            profile = bake.default_profile(col, cars_dir())
        elif s.source == "PRESET":
            profile = profiles.preset(s.preset)
        elif s.source == "CUSTOM":
            folder = Path(bpy.path.abspath(s.folder))
            if not s.folder or not folder.is_dir():
                raise ValueError("Choose the folder that holds your recordings.")
            profile = custom.scan(folder)
            if not profile.layers:
                raise ValueError("No RPM-named audio files found, for example 3000_on.wav and 3000_off.wav.")
        else:
            profile = profiles.Library(bake.library_folder()).load(s.saved)
        bake.set_profile(col, profile)
        self.report({"INFO"}, profile.describe())


class APEX_OT_sound_save(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.sound_save"
    bl_label = "Save Profile"
    bl_description = "Keep this car's sound settings for reuse (stores paths, never audio)"
    needs = "VEHICLE"

    def run(self, context):
        s = context.scene.apex_sound
        profile = bake.get_profile(vehicle(context), cars_dir())
        if s.saved:
            profile.name = s.saved
        profiles.Library(bake.library_folder()).save(profile)
        s.saved = profile.name
        self.report({"INFO"}, f"Saved {profile.name}")


class APEX_OT_sound_edit(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.sound_edit"
    bl_label = "Edit Profile"
    bl_description = "Change the voice, rev range and extras of this car's sound"
    needs = "VEHICLE"

    layout_name: EnumProperty(name="Engine Layout", items=[(k, k.replace("_", " "), "") for k in (
        "I3", "I4", "I5", "I6", "F4", "F6", "V6", "V8", "V8_FLAT", "V10", "V12", "ROTARY", "ELECTRIC")])
    voice: EnumProperty(name="Voice", items=[(k, k.title(), "") for k in
                                             ("STOCK", "SPORT", "RACE", "MUSCLE", "SMOOTH", "RAW")])
    idle: FloatProperty(name="Idle RPM", min=1, max=4000)
    redline: FloatProperty(name="Redline RPM", min=1000, max=20000)
    turbo: BoolProperty(name="Turbo")
    supercharger: BoolProperty(name="Supercharger")
    blow_off: BoolProperty(name="Blow-off Valve")
    flutter: BoolProperty(name="Flutter")
    transmission: EnumProperty(name="Gear Noise", items=[
        ("SYNCHRO", "Road", ""), ("STRAIGHT_CUT", "Straight Cut", ""), ("SEQUENTIAL", "Sequential", ""),
        ("AUTOMATIC", "Automatic", ""), ("SILENT", "Silent", "")])

    def invoke(self, context, _event):
        p = bake.get_profile(vehicle(context), cars_dir())
        self.layout_name, self.voice, self.idle, self.redline = p.layout, p.voice, p.idle, p.redline
        self.turbo, self.supercharger = p.turbo, p.supercharger
        self.blow_off, self.flutter, self.transmission = p.blow_off, p.flutter, p.transmission_sound
        return context.window_manager.invoke_props_dialog(self)

    def run(self, context):
        col = vehicle(context)
        p = bake.get_profile(col, cars_dir())
        if self.properties.is_property_set("layout_name"):
            p.layout, p.voice = self.layout_name, self.voice
            p.idle, p.redline = self.idle, max(self.redline, self.idle + 500)
            p.turbo, p.supercharger = self.turbo, self.supercharger
            p.blow_off, p.flutter, p.transmission_sound = self.blow_off, self.flutter, self.transmission
        bake.set_profile(col, p)


class APEX_OT_sound_demo(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.sound_demo_loops"
    bl_label = "Write Demo Loops"
    bl_description = "Create an original set of synthetic loops to try the sample engine with"

    def run(self, context):
        folder = bake.library_folder() / "demo_loops"
        custom.demo(folder)
        s = context.scene.apex_sound
        s.source, s.folder = "CUSTOM", str(folder)
        self.report({"INFO"}, f"Demo loops written to {folder}")


class APEX_OT_sound_bake(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.sound_bake"
    bl_label = "Bake Audio"
    bl_description = "Render the vehicle sound to WAV and put it in the Sequencer"
    needs = "RIG"

    preview: BoolProperty(options={"SKIP_SAVE"})

    def run(self, context):
        scene = context.scene
        s, v = scene.apex_sound, scene.apex
        cols = rigged_vehicles(context) if s.all_vehicles else [vehicle(context)]
        if self.preview:
            fps = scene.render.fps / scene.render.fps_base
            start, end, name = scene.frame_current, scene.frame_current + int(fps * 4), "apex_preview"
            folder = Path(bpy.app.tempdir) / "apex_preview"
        else:
            start, end, name, folder = v.start, v.end, "apex", output_folder(scene)
        out = bake.bake(context, cols, start, end, bake_settings(scene), folder, stems=s.stems and not self.preview,
                        ac_cars_dir=cars_dir(), name=name)
        bake.add_strips(context, folder, out)
        scene.sync_mode = "AUDIO_SYNC"
        a = out["analysis"]
        sources = "; ".join(sorted({r.get("source", "") for r in out["vehicles"]}))
        s.last_report = json.dumps({"seconds": round(a["duration"], 2), "peak": round(a["peak"], 3),
                                    "rms": round(a["rms"], 3), "clipped": a["clipped_samples"],
                                    "source": sources, "warnings": out["warnings"],
                                    "perspective": out["vehicles"][0]["perspective"]})
        for line in out["warnings"]:
            self.report({"WARNING"}, line)
        self.report({"INFO"}, f"Audio baked in {out['seconds_to_render']} s")


class APEX_OT_sound_check(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.sound_check"
    bl_label = "Check Audio"
    bl_description = "Report missing files, the bank mapping and whether the baked audio is out of date"
    needs = "RIG"

    def run(self, context):
        col = vehicle(context)
        profile = bake.get_profile(col, cars_dir())
        lines = ["Apex Studio - Sound diagnostics", "", profile.describe(), profile.notes]
        missing = profile.missing_files()
        lines.append("Missing files: " + (", ".join(missing) or "none"))
        if profile.kind == "ac" and not missing:
            found = ac.inspect(profile.bank)
            lines.append("Recognised engine loops (inferred from names):")
            lines += [f"  {rpm:5d} rpm {load:3s} {'interior ' if inside else ''}{sample.name}"
                      for sample, rpm, load, inside in found.layers]
            lines.append("Not used: " + ", ".join(s.name for s in found.unused))
        try:
            stale = bake.is_stale(context, output_folder(context.scene), ac_cars_dir=cars_dir())
            lines.append("Baked audio: " + ("out of date or absent" if stale else "up to date"))
        except ValueError as exc:
            lines.append(str(exc))
        report = context.scene.apex_sound.last_report
        if report:
            lines.append("Last bake: " + report)
        text = bpy.data.texts.get("Apex Audio Report") or bpy.data.texts.new("Apex Audio Report")
        text.clear()
        text.write("\n".join(lines))
        self.report({"INFO"}, "Written to the Text Editor: Apex Audio Report")


class APEX_OT_sound_remove(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.sound_remove"
    bl_label = "Remove Apex Audio Strips"
    bl_description = "Only strips added by Apex Studio; your own strips stay"

    def run(self, context):
        self.report({"INFO"}, f"Removed {bake.remove_strips(context.scene)} strips")


# ---- panels -----------------------------------------------------------------

class APEX_PT_interior(VehiclePanel, bpy.types.Panel):
    bl_idname = "APEX_PT_interior"
    bl_label = "Interior and Gearbox"

    def draw_vehicle(self, context, layout, col):
        if not _need_rig(layout, col):
            return
        rig, v = vscene.rig_of(col), col.apex
        if upgrade.needs_upgrade(col) or "gear_res" not in rig:
            layout.label(text="Made by an older version.", icon="INFO")
            layout.operator("apex.upgrade", icon="FILE_REFRESH")
            return
        parts = interior.capabilities(col)
        settings = interior.gear_settings(col)

        box = layout.box()
        box.label(text=f"Gearbox: {settings['type']}, {settings['gears']} gears")
        if "shifter" not in parts:
            box.label(text="No gear lever mesh detected.", icon="ERROR")
        row = box.row(align=True)
        for gear, label in [(-1, "R"), (0, "N")] + [(i, str(i)) for i in range(1, settings["gears"] + 1)]:
            row.operator("apex.select_gear", text=label, depress=round(rig.get("gear_res", 1)) == gear).gear = gear
        box.prop(rig, '["override_gear"]', text="Manual Gear Wins", slider=True)
        box.prop(v, "gear_type")
        row = box.row()
        row.prop(v, "gear_count")
        row.prop(v, "push_down")
        box.prop(v, "reverse_place")
        box.operator("apex.gearbox")

        box = layout.box()
        box.label(text="Shifting")
        box.prop(v, "shift_style")
        box.prop(v, "rev_match")
        box.operator("apex.generate_shifts", icon="PLAY")
        row = box.row(align=True)
        row.operator("apex.neutral_rev")
        row.operator("apex.clear_shifts", text="Clear")

        box = layout.box()
        box.label(text="Pedals and Engine (1 = override generated)")
        for name in ("throttle", "brake", "clutch", "rpm"):
            row = box.row(align=True)
            row.prop(rig, f'["{name}"]', text=name.title())
            row.prop(rig, f'["override_{name}"]', text="", slider=True)
        box.prop(rig, '["engine_running"]', text="Engine Running", slider=True)
        box.prop(rig, '["handbrake"]', text="Handbrake", slider=True)

        box = layout.box()
        box.label(text="Windows (1 = open)")
        found = [w for w in WINDOWS if w in parts]
        if not found:
            box.label(text="No movable window glass detected.", icon="INFO")
        for name in found:
            row = box.row(align=True)
            row.prop(rig, f'["{name}"]', text=name[-2:], slider=True)
            row.operator("apex.part_travel", text="", icon="DRIVER_DISTANCE").part = name
        if found:
            row = box.row(align=True)
            for label, amount in (("Close All", 0.0), ("Half", 0.5), ("Open All", 1.0)):
                row.operator("apex.windows", text=label).amount = amount
            box.prop(rig, '["frameless_drop"]', text="Frameless Drop", slider=True)
        if "popup_L" in parts or "popup_R" in parts:
            layout.prop(rig, '["headlights_up"]', text="Pop-up Headlights", slider=True)

        box = layout.box()
        box.label(text="Detected: " + (", ".join(sorted(k for k in parts if not k.startswith(
            ("door", "hood", "trunk", "steering")))) or "no interior parts"))
        box.prop(v, "assign_movable", text="Part")
        row = box.row(align=True)
        row.operator("apex.assign", text="Assign Meshes").what = "MOVABLE"
        row.operator("apex.pivot", text="Pivot to Cursor").target = v.assign_movable
        box.operator("apex.bind_vertices")
        box.operator("apex.driver_anchors", icon="OUTLINER_OB_ARMATURE")


class APEX_PT_sound(VehiclePanel, bpy.types.Panel):
    bl_idname = "APEX_PT_sound"
    bl_label = "Sound Lab"

    def draw_vehicle(self, context, layout, col):
        s = context.scene.apex_sound
        text = col.get("apx_sound")
        box = layout.box()
        box.label(text="Vehicle Audio")
        if text:
            try:
                profile = profiles.Profile.from_json(text)
                box.label(text=profile.name, icon="SPEAKER")
                box.label(text=profiles.KINDS[profile.kind])
                if profile.turbo:
                    box.label(text=f"Turbo, spool from {profile.spool_rpm:.0f} rpm")
            except ValueError:
                box.label(text="Stored profile is unreadable.", icon="ERROR")
        else:
            box.label(text="Best available (chosen at bake time)")
        box.prop(s, "source")
        if s.source == "PRESET":
            box.prop(s, "preset")
        elif s.source == "CUSTOM":
            box.prop(s, "folder")
            box.operator("apex.sound_demo_loops")
        elif s.source == "SAVED":
            box.prop(s, "saved")
        row = box.row(align=True)
        row.operator("apex.sound_assign")
        row.operator("apex.sound_edit", text="Edit")
        row = box.row(align=True)
        row.prop(s, "saved", text="")
        row.operator("apex.sound_save")

        box = layout.box()
        box.label(text="Listener")
        box.prop(s, "perspective")
        row = box.row()
        row.prop(s, "doppler")
        row.prop(s, "muffle")
        box.prop(s, "surface")

        box = layout.box()
        box.label(text="Mix")
        grid = box.grid_flow(columns=2, even_columns=True, align=True)
        for name in render.spatial.STEMS:
            grid.prop(s, f"volume_{name.lower()}")
        row = box.row()
        row.prop(s, "normalise")
        row.prop(s, "limiter")
        row = box.row(align=True)
        row.prop(s, "fade_in")
        row.prop(s, "fade_out")
        row = box.row()
        row.prop(s, "engine_start")
        row.prop(s, "engine_stop")

        box = layout.box()
        box.label(text="Bake")
        row = box.row(align=True)
        row.prop(context.scene.apex, "start")
        row.prop(context.scene.apex, "end")
        row = box.row(align=True)
        row.prop(s, "rate", text="")
        row.prop(s, "bits", text="")
        box.prop(s, "output")
        row = box.row()
        row.prop(s, "stems")
        row.prop(s, "all_vehicles")
        if vscene.rig_of(col) is None:
            box.label(text="Create the rig first (Rig panel).", icon="INFO")
        row = box.row(align=True)
        row.operator("apex.sound_bake", text="Preview 4 s", icon="PLAY").preview = True
        row.operator("apex.sound_bake", icon="FILE_SOUND").preview = False
        row = box.row(align=True)
        row.operator("apex.sound_check", icon="INFO")
        row.operator("apex.sound_remove", text="", icon="TRASH")
        if s.last_report:
            try:
                last = json.loads(s.last_report)
            except ValueError:
                return
            box.label(text=f"{last['seconds']} s, peak {last['peak']}, rms {last['rms']}")
            for line in last["warnings"]:
                box.label(text=line, icon="ERROR")


CLASSES = (APEX_OT_upgrade, APEX_OT_gearbox, APEX_OT_select_gear, APEX_OT_shifts, APEX_OT_neutral_rev,
           APEX_OT_clear_shifts, APEX_OT_windows, APEX_OT_travel, APEX_OT_bind, APEX_OT_anchors,
           APEX_OT_sound_assign, APEX_OT_sound_save, APEX_OT_sound_edit, APEX_OT_sound_demo, APEX_OT_sound_bake,
           APEX_OT_sound_check, APEX_OT_sound_remove, APEX_PT_interior, APEX_PT_sound)
