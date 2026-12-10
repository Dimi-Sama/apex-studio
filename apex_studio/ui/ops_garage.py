# SPDX-License-Identifier: GPL-3.0-or-later
"""Browser, import, diagnostics operators and the shared operator base."""
import platform
import time
import traceback
from pathlib import Path

import bpy
from bpy.props import StringProperty

from ..core import catalogue, steam
from ..core import scene as vscene
from ..importers import builder, generic
from ..importers.assetto_corsa import importer as ac_importer
from ..importers.assetto_corsa.kn5 import Kn5Error
from ..importers.forza_horizon_6 import importer as fh_importer
from ..importers.forza_horizon_6.bundle import FormatError
from ..rigging import rig as rigging
from . import properties, state

EXPECTED = (ValueError, OSError, KeyError, rigging.RigError, Kn5Error, FormatError)
last_error = {"text": ""}


class ApexOperator:
    """Reports expected failures in the UI; `needs` gates the button."""

    needs = ""  # "", "VEHICLE" or "RIG"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        if cls.needs:
            col = vscene.active_vehicle(context)
            if col is None:
                cls.poll_message_set("Import a car first.")
                return False
            if cls.needs == "RIG" and vscene.rig_of(col) is None:
                cls.poll_message_set("Create the rig first (Rig panel).")
                return False
        return True

    def execute(self, context):
        try:
            return self.run(context) or {"FINISHED"}
        except EXPECTED as exc:
            last_error["text"] = traceback.format_exc()
            self.report({"ERROR"}, str(exc) or type(exc).__name__)
            return {"CANCELLED"}


class APEX_OT_refresh(bpy.types.Operator):
    bl_idname = "apex.refresh"
    bl_label = "Refresh Library"
    bl_description = "Detect the games and update the car list (Esc cancels)"

    force: bpy.props.BoolProperty(name="Rescan Everything", default=False)
    _timer = None

    def _start(self, context):
        settings = context.scene.apex
        status = state.status(settings.game, refresh=True)
        if not status.cars_dir:
            self.report({"WARNING"}, f"{steam.GAMES[settings.game]['name']}: {status.state.replace('_', ' ').lower()}. "
                        + " ".join(status.notes))
            return None
        return catalogue.scan(state.cache(), settings.game, status.cars_dir, self.force)

    def _finish(self, context):
        context.scene.apex.scan_progress = ""
        state.save_cache()
        properties.refill(context.scene.apex)

    def execute(self, context):
        scan = self._start(context)
        if scan is None:
            return {"CANCELLED"}
        for _ in scan:
            pass
        self._finish(context)
        return {"FINISHED"}

    def invoke(self, context, event):
        self._scan = self._start(context)
        if self._scan is None:
            return {"CANCELLED"}
        wm = context.window_manager
        self._timer = wm.event_timer_add(0.01, window=context.window)
        wm.modal_handler_add(self)
        return {"RUNNING_MODAL"}

    def modal(self, context, event):
        if event.type == "ESC":
            self._cancel(context)
            self.report({"INFO"}, "Scan cancelled; the previous list is kept.")
            return {"CANCELLED"}
        if event.type != "TIMER":
            return {"PASS_THROUGH"}
        until = time.monotonic() + 0.05
        for done, total in self._scan:
            context.scene.apex.scan_progress = f"{done}/{total}"
            if time.monotonic() > until:
                break
        else:
            self._cancel(context)
            self._finish(context)
            return {"FINISHED"}
        if context.area:
            context.area.tag_redraw()
        return {"RUNNING_MODAL"}

    def _cancel(self, context):
        if self._timer:
            context.window_manager.event_timer_remove(self._timer)
            self._timer = None
        context.scene.apex.scan_progress = ""


class APEX_OT_favorite(bpy.types.Operator):
    bl_idname = "apex.favorite"
    bl_label = "Toggle Favorite"
    bl_description = "Add or remove the selected car from your favorites"

    def execute(self, context):
        settings = context.scene.apex
        entry = properties.selected_entry(settings)
        if entry is None:
            return {"CANCELLED"}
        catalogue.toggle_favorite(state.cache(), settings.game, entry["id"])
        state.save_cache()
        properties.refill(settings)
        return {"FINISHED"}


def import_car(context, game, car_id, skin="", lod=0, collision=False, paint=0, radii=(0.0, 0.0)):
    """Shared by the browser button and scripts. Returns the new collection."""
    status = state.status(game)
    if not status.cars_dir:
        raise ValueError(f"{steam.GAMES[game]['name']} was not found. Set its folder in the add-on preferences.")
    prefs = state.preferences()
    limit = int(prefs.max_texture) if prefs else 2048
    if game == "AC":
        asset = ac_importer.load(Path(status.cars_dir) / car_id, skin=skin, lod=lod, include_collision=collision)
    else:
        override = {}
        for axle, radius in zip("FR", radii):
            if radius > 0:
                override[axle] = (radius, 0.0, 0.0)
        asset = fh_importer.load(Path(status.cars_dir).parent, car_id, lod=lod, paint=paint,
                                 wheel_override=override or None, max_texture=limit)
    col = builder.build(asset, context)
    context.scene.apex.active_vehicle = col["apx_id"]
    # show the imported paint in the material controls without rewriting materials
    for spec in asset.materials.values():
        if spec.category == "paint":
            col.apex["paint_color"] = tuple(spec.base_color[:3])
            break
    catalogue.add_recent(state.cache(), game, car_id)
    state.mark_validated(game)
    state.save_cache()
    return col


class APEX_OT_import(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.import_car"
    bl_label = "Import Car"
    bl_description = "Import the selected car from the game's own files (read-only)"

    def run(self, context):
        settings = context.scene.apex
        entry = properties.selected_entry(settings)
        if entry is None:
            raise ValueError("Select a car in the list first.")
        if not entry["supported"]:
            raise ValueError(" ".join(entry["warnings"]) or "This car cannot be imported.")
        started = time.time()
        wm = context.window_manager
        wm.progress_begin(0, 1)
        try:
            skin = settings.skin if settings.skin != "NONE" else ""
            col = import_car(context, settings.game, entry["id"], skin if settings.game == "AC" else "",
                             settings.lod, settings.include_collision, settings.paint_index,
                             (settings.tyre_radius_front, settings.tyre_radius_rear))
        finally:
            wm.progress_end()
        message = f"Imported {entry['name']} in {time.time() - started:.1f} s"
        if settings.auto_rig:
            try:
                rigging.build(col, context)
                message += ", rigged"
            except rigging.RigError as exc:
                self.report({"WARNING"}, f"Imported, but not rigged: {exc}")
                return None
        self.report({"INFO"}, message)
        return None


class APEX_OT_adopt(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.adopt"
    bl_label = "Adopt Selected Meshes"
    bl_description = "Turn a car imported with Blender's FBX/OBJ/glTF importers into an Apex vehicle"

    forward: bpy.props.EnumProperty(name="Car Faces", items=[(a, a, "") for a in ("-Y", "+Y", "+X", "-X")])
    scale: bpy.props.FloatProperty(name="Scale", min=0.0, description="0 guesses from the car's length")
    name: StringProperty(name="Name", default="Imported Car")

    def run(self, context):
        col, report = generic.adopt(context, list(context.selected_objects), self.name, self.forward, self.scale)
        context.scene.apex.active_vehicle = col["apx_id"]
        errors, warnings = rigging.check(col)
        for line in errors + warnings:
            self.report({"WARNING"}, line)
        if not errors:
            self.report({"INFO"}, "Wheels detected. Check the report, then create the rig.")

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self)


class APEX_OT_select_vehicle(bpy.types.Operator):
    bl_idname = "apex.select_vehicle"
    bl_label = "Make Active"

    vehicle: StringProperty()

    def execute(self, context):
        col = vscene.collection_of(self.vehicle, context.scene)
        if col is None:
            return {"CANCELLED"}
        context.scene.apex.active_vehicle = self.vehicle
        for obj in context.selected_objects:
            obj.select_set(False)
        rig = vscene.rig_of(col)
        target = rig or next(iter(vscene.objects(col)), None)
        if target:
            context.view_layer.objects.active = target
            target.select_set(True)
        return {"FINISHED"}


def environment_report(context):
    lines = [f"Apex Studio 0.1.0 | Blender {bpy.app.version_string} | Python {platform.python_version()}",
             f"System: {platform.system()} {platform.release()}"]
    try:
        import gpu

        lines.append(f"GPU: {gpu.platform.renderer_get()} ({gpu.platform.backend_type_get()})")
    except (ImportError, SystemError, RuntimeError):
        lines.append("GPU: not available (background mode)")
    lines.append(f"Cache: {state.cache_path().parent}")
    for game in ("AC", "FH6"):
        s = state.status(game, refresh=True)
        lines.append(f"{steam.GAMES[game]['name']}: {s.state}, {s.car_count} cars, build {s.build or '?'}, {s.root}")
        lines += [f"  {note}" for note in s.notes]
    for col in vscene.vehicle_collections(context.scene):
        data = vscene.get_data(col)
        lines.append("")
        lines.append(f"Vehicle {data.get('display_name')} ({data.get('source_game')} {data.get('vehicle_id')})")
        lines += [f"  {line}" for line in data.get("report", [])]
        errors, warnings = rigging.check(col)
        lines += [f"  rig error: {e}" for e in errors] + [f"  rig warning: {w}" for w in warnings]
        for name, wheel in data.get("wheels", {}).items():
            lines.append(f"  wheel {name}: r={wheel['radius']:.3f} m, w={wheel['width']:.3f} m, "
                         f"confidence {wheel.get('confidence', 0):.0%} ({wheel.get('source', '')})")
    missing = [i.name for i in bpy.data.images if i.source == "FILE" and not i.packed_file
               and not Path(bpy.path.abspath(i.filepath)).is_file()]
    if missing:
        lines.append("")
        lines.append(f"Missing images: {', '.join(missing[:20])}")
    if last_error["text"]:
        lines += ["", "Last error:", last_error["text"]]
    return "\n".join(lines)


class APEX_OT_report(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.report"
    bl_label = "Environment Report"
    bl_description = "Write detection, import and rig information to a text block or a file"

    filepath: StringProperty(subtype="FILE_PATH")

    def run(self, context):
        report = environment_report(context)
        if self.filepath:
            Path(bpy.path.abspath(self.filepath)).write_text(report, "utf-8")
            self.report({"INFO"}, f"Report saved to {self.filepath}")
        else:
            text = bpy.data.texts.get("Apex Report") or bpy.data.texts.new("Apex Report")
            text.clear()
            text.write(report)
            self.report({"INFO"}, "Report written to the text block 'Apex Report'")


CLASSES = (APEX_OT_refresh, APEX_OT_favorite, APEX_OT_import, APEX_OT_adopt, APEX_OT_select_vehicle, APEX_OT_report)
