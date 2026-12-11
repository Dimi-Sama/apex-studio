# SPDX-License-Identifier: GPL-3.0-or-later
"""World Studio: track browser, import, roads, spawn points, lights and styles."""
import json
import time
import traceback
from pathlib import Path

import bpy
from bpy.props import (
    BoolProperty,
    CollectionProperty,
    EnumProperty,
    FloatProperty,
    IntProperty,
    StringProperty,
)

from ..core import scene as vscene
from ..style_lab import apply as style_apply
from ..style_lab import outlines, styles, toon
from ..world_studio import build, classify, index, lighting, roadline, roads, thumbnails, tracks
from . import state
from .ops_garage import ApexOperator, last_error
from .ops_vehicle import vehicle
from .panels import Panel

LIMITS = [("512", "512 px", "Smallest memory use"), ("1024", "1024 px", "Light"), ("2048", "2048 px", "Balanced"),
          ("4096", "4096 px", "Large"), ("0", "Original", "As shipped with the track")]
MODES = [("FULL", "Full Map", "Everything except collision meshes"),
         ("ROAD", "Road Only", "The road and its drivable surfaces"),
         ("NO_VEGETATION", "No Vegetation", "Everything but trees and grass"),
         ("CUSTOM", "Custom", "Choose the categories")]
AREAS = [("OFF", "Whole Map", ""), ("START", "Around the Grid", ""), ("PIT", "Around the Pits", ""),
         ("LINE", "Along the Racing Line", "Around one point of the AI line"), ("CURSOR", "Around 3D Cursor", "")]
PICKABLE = [c for c in classify.CATEGORIES if c != "Collision"]

_library = {"root": "", "tracks": []}
_indexes = {}
_items = {"tracks": [], "layouts": [], "spawns": []}  # Blender needs the strings kept alive


def ac_root():
    status = state.status("AC")
    return status.root if status.cars_dir else ""


def library(force=False):
    root = ac_root()
    if force or root != _library["root"]:
        _library.update(root=root, tracks=tracks.scan(root) if root else [])
        _indexes.clear()
    return _library["tracks"]


def favorites():
    return state.cache().setdefault("track_favorites", [])


def selected_track(context):
    w = context.scene.apex_world
    return next((t for t in library() if t.id == w.track), None)


def selected_layout(context):
    track = selected_track(context)
    if track is None:
        raise ValueError("Choose a track (Refresh the list first).")
    wanted = context.scene.apex_world.layout
    return track, track.layout("" if wanted == "_" else wanted)


def preview_of(track, layout):
    made = thumbnails.generated(track.id, layout.id)
    return layout.preview or made or layout.map


def _track_items(self, context):
    wanted = self.search.lower()
    chosen = []
    favs = set(favorites())
    for track in _library["tracks"]:
        text = " ".join([track.id, track.name] + [str(t) for la in track.layouts[:1]
                                                    for t in (la.ui.get("country", ""), *la.ui.get("tags", []))])
        if wanted and wanted not in text.lower():
            continue
        if self.favorites_only and track.id not in favs:
            continue
        chosen.append(track)
    chosen.sort(key=lambda t: (t.id not in favs, t.name.lower()))
    items = []
    for number, track in enumerate(chosen):
        icon = state.thumbnail(preview_of(track, track.layouts[0])) or "WORLD"
        items.append((track.id, track.name, track.id, icon, number))
    _items["tracks"] = items or [("NONE", "No track found", "", "ERROR", 0)]
    return _items["tracks"]


def _layout_items(self, context):
    track = next((t for t in _library["tracks"] if t.id == self.track), None)
    items = [(la.id or "_", la.name, la.id) for la in track.layouts] if track else []
    _items["layouts"] = items or [("_", "-", "")]
    return _items["layouts"]


def _spawn_items(self, context):
    names = sorted(roads.spawns(context), key=lambda n: (not n.startswith(("Grid", "Hotlap")), len(n), n))
    _items["spawns"] = [(n, n, "") for n in names] or [("NONE", "No spawn points", "")]
    return _items["spawns"]


def _track_changed(self, context):
    self.models.clear()
    self.status = ""


class ApexWorldModel(bpy.types.PropertyGroup):
    use: BoolProperty(name="", default=True)
    size: FloatProperty()


class ApexWorld(bpy.types.PropertyGroup):
    search: StringProperty(name="Search", description="Name, folder, country or tag",
                           options={"TEXTEDIT_UPDATE"})
    favorites_only: BoolProperty(name="Favorites")
    track: EnumProperty(name="Track", items=_track_items, update=_track_changed)
    layout: EnumProperty(name="Layout", items=_layout_items, update=_track_changed)
    mode: EnumProperty(name="Import", items=MODES, default="FULL")
    categories: EnumProperty(name="Categories", options={"ENUM_FLAG"}, items=[(c, c, "") for c in PICKABLE],
                             default=set(PICKABLE))
    road_physics: BoolProperty(name="Drivable Surfaces", default=True,
                               description="The invisible road meshes the game drives on, used by Road Snap")
    collision: BoolProperty(name="Collision Meshes", description="Walls and other collision, hidden from renders")
    texture_limit: EnumProperty(name="Textures", items=LIMITS, default="2048")
    area: EnumProperty(name="Area", items=AREAS, default="OFF")
    area_radius: FloatProperty(name="Radius", default=300.0, min=20.0, max=20000.0, subtype="DISTANCE")
    line_at: FloatProperty(name="Line At %", default=0.0, min=0.0, max=100.0, subtype="PERCENTAGE")
    models: CollectionProperty(type=ApexWorldModel)
    status: StringProperty(options={"SKIP_SAVE"})
    progress: FloatProperty(options={"SKIP_SAVE"}, min=0.0, max=1.0)
    spawn: EnumProperty(name="Spawn", items=_spawn_items)
    road_offset: FloatProperty(name="Height Offset", default=0.0, min=-1.0, max=2.0, subtype="DISTANCE")
    road_spacing: FloatProperty(name="Point Spacing", default=8.0, min=2.0, max=40.0, subtype="DISTANCE",
                                description="Longest distance between the points of the snapped path")
    road_bank: BoolProperty(name="Follow Banking", default=True)
    road_smoothing: FloatProperty(name="Smoothing", default=6.0, min=0.0, max=40.0, subtype="DISTANCE")
    ai_start: FloatProperty(name="From %", default=0.0, min=0.0, max=100.0, subtype="PERCENTAGE")
    ai_end: FloatProperty(name="To %", default=100.0, min=0.0, max=100.0, subtype="PERCENTAGE")
    ai_reverse: BoolProperty(name="Reverse Direction")
    ai_tolerance: FloatProperty(name="Simplify", default=0.3, min=0.02, max=5.0, subtype="DISTANCE",
                                description="How far the editable curve may stray from the recorded line")
    preset: EnumProperty(name="Sky", default="DAYLIGHT",
                         items=[(k, v["label"], "") for k, v in lighting.PRESETS.items()])
    hdri: StringProperty(name="HDRI", subtype="FILE_PATH", description="Optional: replaces the preset sky")
    ambient: FloatProperty(name="Ambient", default=1.0, min=0.0, max=10.0)
    wet_road: BoolProperty(name="Wet Road")
    lamp_radius: FloatProperty(name="Within", default=60.0, min=5.0, max=1000.0, subtype="DISTANCE")
    lamp_limit: IntProperty(name="At Most", default=32, min=1, max=256)
    lamp_power: FloatProperty(name="Power", default=600.0, min=1.0, max=20000.0)
    lamp_spacing: FloatProperty(name="Every", default=12.0, min=3.0, max=100.0, subtype="DISTANCE")
    lamp_height: FloatProperty(name="Height", default=4.5, min=1.0, max=20.0, subtype="DISTANCE")
    style_target: EnumProperty(name="Apply To", default="ENVIRONMENT", items=[
        ("VEHICLES", "Vehicles", ""), ("ENVIRONMENT", "Environment", ""), ("BOTH", "Both", "")])
    style: EnumProperty(name="Style", default="ANIME", items=[
        ("REALISTIC", "Realistic", "Restore the original materials"),
        ("ANIME", "Anime", ""), ("MANGA", "Manga", ""), ("RETRO", "Retro Cel-Shading", ""),
        ("NIGHT_CINEMATIC", "Night Cinematic", "Realistic materials under the night preset")])
    style_outline: BoolProperty(name="Environment Outlines",
                                description="Heavy on large maps: every environment mesh gets an outline")


def _options(context, ix):
    """Index options from the panel's choices."""
    w = context.scene.apex_world
    categories = {"FULL": frozenset(PICKABLE), "ROAD": frozenset({"Road"}),
                  "NO_VEGETATION": frozenset(c for c in PICKABLE if c != "Vegetation"),
                  "CUSTOM": frozenset(w.categories)}[w.mode]
    files = frozenset(m.name for m in w.models if m.use) if len(w.models) else None
    center, radius = None, 0.0
    if w.area != "OFF":
        radius = w.area_radius
        if w.area == "CURSOR":
            root = build.root_object(context.scene)
            point = context.scene.cursor.location
            point = root.matrix_world.inverted() @ point if root else point
            center = (point.x, point.y)
        elif w.area == "LINE":
            _track, layout = selected_layout(context)
            path = layout.ai_file()
            if path is None:
                raise ValueError("This layout has no AI line; choose another area.")
            from ..world_studio import ai_line

            line = ai_line.parse(path.read_bytes())
            point = line.points[min(len(line.points) - 1, int(w.line_at / 100 * len(line.points)))]
            center = (point[0], point[1])
        else:
            kinds = ("START", "HOTLAP_START") if w.area == "START" else ("PIT",)
            found = [s for s in ix.spawns if s[0] in kinds]
            if not found:
                raise ValueError("This layout declares no such point; choose another area.")
            center = tuple(sum(s[3][i] for s in found) / len(found) for i in range(2))
    return index.Options(categories=categories, road_physics=w.road_physics, collision=w.collision, files=files,
                         center=center, radius=radius, texture_limit=int(w.texture_limit))


def _index(context, progress=None):
    track, layout = selected_layout(context)
    key = (track.id, layout.id)
    if key not in _indexes:
        _indexes[key] = index.build(layout, progress)
    return track, layout, _indexes[key]


class APEX_OT_world_refresh(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.world_refresh"
    bl_label = "Refresh Tracks"
    bl_description = "Detect Assetto Corsa and list its tracks. Geometry is not loaded"

    def run(self, context):
        state.status("AC", refresh=True)
        found = library(force=True)
        if not found:
            self.report({"WARNING"}, "No Assetto Corsa tracks found. Set the game folder in the preferences.")
        else:
            self.report({"INFO"}, f"{len(found)} tracks, {sum(len(t.layouts) for t in found)} layouts")


class APEX_OT_world_favorite(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.world_favorite"
    bl_label = "Favorite Track"
    bl_description = "Keep this track at the top of the list"

    def run(self, context):
        ident = context.scene.apex_world.track
        favs = favorites()
        favs.remove(ident) if ident in favs else favs.append(ident)
        state.save_cache()


class APEX_OT_world_thumbnail(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.world_thumbnail"
    bl_label = "Make Thumbnail"
    bl_description = "Draw a plan of this layout from its racing line (or road meshes)"

    def run(self, context):
        track, layout = selected_layout(context)
        path = thumbnails.generate(track.id, layout)
        state.thumbnail(path)
        self.report({"INFO"}, "Thumbnail made")


class APEX_OT_world_models(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.world_models"
    bl_label = "Choose Models"
    bl_description = "List the layout's KN5 files so that only some can be imported"

    clear: BoolProperty()

    def run(self, context):
        w = context.scene.apex_world
        w.models.clear()
        if self.clear:
            return
        _track, layout = selected_layout(context)
        for model in layout.models:
            item = w.models.add()
            item.name, item.size = model.path.name, model.path.stat().st_size / 2 ** 20


class APEX_OT_world_estimate(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.world_estimate"
    bl_label = "Estimate"
    bl_description = "Read the track's index and say what this import would cost. Nothing is added to the scene"

    def run(self, context):
        _track, _layout, ix = _index(context)
        options = _options(context, ix)
        chosen, skipped = index.select(ix, options)
        e = index.estimate(ix, chosen, options.texture_limit)
        lines = [f"{e['objects']} objects, {e['triangles'] / 1e6:.2f} M triangles",
                 f"{e['materials']} materials, {e['textures']} textures",
                 f"about {(e['texture_bytes'] + e['geometry_bytes']) / 2 ** 30:.1f} GB (textures "
                 f"{e['texture_bytes'] / 2 ** 20:.0f} MB)"]
        if e["triangles"] > 15e6 or e["texture_bytes"] > 4 * 2 ** 30:
            lines.append("! Very heavy: use an area, fewer categories or smaller textures.")
        lines += [f"left out: {n} ({why})" for why, n in sorted(skipped.items())]
        lines += [f"! {note}" for note in ix.notes[:3]]
        context.scene.apex_world.status = "\n".join(lines)


def _report_lines(r):
    lines = [f"{r['objects']} objects ({r['instances']} shared meshes)",
             f"{r['triangles'] / 1e6:.2f} M triangles",
             f"{r['materials']} materials, {r['textures']} textures",
             f"textures: {r['texture_mb']:.0f} MB on the GPU",
             f"imported in {r['seconds']} s",
             f"{r['spawns']} spawn points"]
    if r["missing_textures"]:
        lines.append(f"! {len(r['missing_textures'])} texture(s) missing: {', '.join(r['missing_textures'][:3])}")
    lines += [f"! {w}" for w in r["warnings"][:4]]
    return lines


class APEX_OT_world_import(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.world_import"
    bl_label = "Import Track"
    bl_description = ("Build the chosen layout in the Apex World collection, replacing a track imported "
                      "before. Esc cancels")
    _timer = None

    def _prepare(self, context):
        w = context.scene.apex_world
        w.status, w.progress = "Reading the track...", 0.0
        track, layout, ix = _index(context)
        options = _options(context, ix)
        chosen, skipped = index.select(ix, options)
        if not chosen:
            raise ValueError("Nothing to import with these choices.")
        return build.build(context, track, layout, ix, chosen, options, skipped)

    def _done(self, context, report):
        context.scene.apex_world.status = "\n".join(_report_lines(report))
        context.scene.apex_world.progress = 0.0
        self.report({"INFO"}, f"Imported {report['objects']} objects in {report['seconds']} s")

    def run(self, context):
        steps = self._prepare(context)
        while True:
            try:
                next(steps)
            except StopIteration as done:
                self._done(context, done.value)
                return None

    def invoke(self, context, event):
        try:
            self._steps = self._prepare(context)
        except Exception as exc:
            last_error["text"] = traceback.format_exc()
            context.scene.apex_world.status = f"! {exc}"
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        wm = context.window_manager
        wm.progress_begin(0, 100)
        self._timer = wm.event_timer_add(0.01, window=context.window)
        wm.modal_handler_add(self)
        return {"RUNNING_MODAL"}

    def modal(self, context, event):
        w = context.scene.apex_world
        if event.type == "ESC":
            self._stop(context)
            self._steps.close()
            build.remove(context.scene)
            w.status = "Import cancelled; nothing was kept."
            return {"CANCELLED"}
        if event.type != "TIMER":
            return {"RUNNING_MODAL"}
        until = time.monotonic() + 0.15
        try:
            while time.monotonic() < until:
                w.progress, text = next(self._steps)
        except StopIteration as done:
            self._stop(context)
            self._done(context, done.value)
            self._redraw(context)
            return {"FINISHED"}
        except Exception as exc:
            self._stop(context)
            last_error["text"] = traceback.format_exc()
            build.remove(context.scene)
            w.status = f"! Import failed: {exc}"
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        w.status = f"{w.progress * 100:.0f} %  {text[:48]}   (Esc cancels)"
        context.window_manager.progress_update(w.progress * 100)
        self._redraw(context)
        return {"RUNNING_MODAL"}

    def _redraw(self, context):
        if context.screen:
            for area in context.screen.areas:
                if area.type == "VIEW_3D":
                    area.tag_redraw()

    def _stop(self, context):
        if self._timer:
            context.window_manager.event_timer_remove(self._timer)
            self._timer = None
        context.window_manager.progress_end()
        context.scene.apex_world.progress = 0.0


class _HasWorld(ApexOperator):
    @classmethod
    def poll(cls, context):
        if build.root_collection(context.scene) is None:
            cls.poll_message_set("Import a track first.")
            return False
        return super().poll(context)


class APEX_OT_world_remove(_HasWorld, bpy.types.Operator):
    bl_idname = "apex.world_remove"
    bl_label = "Remove Track"
    bl_description = "Delete everything the import created. Your own objects are kept"

    def invoke(self, context, event):
        return context.window_manager.invoke_confirm(self, event)

    def run(self, context):
        count = build.remove(context.scene)
        context.scene.apex_world.status = ""
        self.report({"INFO"}, f"Removed {count} track objects")


class APEX_OT_world_category(_HasWorld, bpy.types.Operator):
    bl_idname = "apex.world_category"
    bl_label = "Show or Hide Category"
    bl_description = "Hide or show this category in the viewport and in renders"

    name: StringProperty()

    def run(self, context):
        for col in build.root_collection(context.scene).children:
            if col.get("apx_name") == self.name:
                hidden = not col.hide_viewport
                col.hide_viewport = col.hide_render = hidden


def _road_settings(w):
    return roadline.Settings(offset=w.road_offset, bank=w.road_bank, smoothing=w.road_smoothing)


def _path(context):
    curve = context.scene.apex.path
    if curve is None or curve.type != "CURVE":
        raise ValueError("Draw or import a driving path first (Driving Studio).")
    return curve


def _hits(context):
    selected = [o for o in context.selected_objects if o.type == "MESH" and o.get("apx_id") is None]
    chosen = selected if context.scene.apex_road_selected else ()
    if context.scene.apex_road_selected and not chosen:
        raise ValueError("'Selected Meshes Only' is on but no mesh is selected.")
    hits = roads.road_hits(context, chosen)
    if hits is None:
        raise ValueError("No road surface: import a track, or set Driving Studio's ground object.")
    return hits


class APEX_OT_road_snap(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.road_snap"
    bl_label = "Snap Path to Road"
    bl_description = ("Lay the driving path on the road, following climbs and banking. The curve stays "
                      "editable and Undo Snap brings the old points back")

    def run(self, context):
        w = context.scene.apex_world
        curve = _path(context)
        col = vscene.active_vehicle(context)
        start_z = None
        if col and vscene.rig_of(col):  # begin on the level the car stands on
            rig = vscene.rig_of(col)
            car = (rig.matrix_world @ rig.pose.bones["CTRL_Master"].matrix).translation
            first = curve.matrix_world @ curve.data.splines[0].bezier_points[0].co
            if (car.xy - first.xy).length < 8.0:
                start_z = car.z
        report = roads.snap(context, curve, _hits(context), _road_settings(w), w.road_spacing, start_z)
        text = f"Snapped: {report['points']} points"
        if report["missed"]:
            text += f"; no road under {100 * report['missed'] / report['samples']:.0f} % (bridged)"
            self.report({"WARNING"}, text)
        else:
            self.report({"INFO"}, text)


class APEX_OT_road_unsnap(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.road_unsnap"
    bl_label = "Undo Snap"
    bl_description = "Put back the points the path had before it was snapped"

    def run(self, context):
        roads.unsnap(context, _path(context))


class APEX_OT_world_ai(_HasWorld, bpy.types.Operator):
    bl_idname = "apex.world_import_ai"
    bl_label = "Import AI Line"
    bl_description = "Turn the track's AI spline into an editable driving path"

    line: StringProperty(default="fast_lane.ai")

    def run(self, context):
        w = context.scene.apex_world
        path = build.data_of(context.scene).get("ai", {}).get(self.line)
        if not path or not Path(path).is_file():
            raise ValueError(f"This layout has no {self.line}.")
        col = vscene.active_vehicle(context)
        name = "APX_RacingLine" if self.line.startswith("fast") else "APX_PitLane"
        curve, info = roads.import_ai(context, path, col, w.ai_start / 100, w.ai_end / 100, w.ai_reverse,
                                      w.ai_tolerance, offset=w.road_offset, bank=w.road_bank, name=name)
        context.scene.apex.path = curve
        if col and vscene.rig_of(col):
            line = roads.path_tools.polyline(curve, 8)
            if len(line) > 1:
                roads.place_car(context, col, line[0], (line[1] - line[0]))
        self.report({"INFO"}, f"{info['length']:.0f} m, {info['points']} editable points")


class APEX_OT_place_car(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.world_place_car"
    bl_label = "Place Car"
    bl_description = "Stand the active car on the road, at the chosen spawn point or under the 3D cursor"
    needs = "RIG"

    at_cursor: BoolProperty()

    def run(self, context):
        col = vehicle(context)
        if self.at_cursor:
            rig = vscene.rig_of(col)
            master = rig.matrix_world @ rig.pose.bones["CTRL_Master"].matrix
            local = master.to_3x3() @ rig.data.bones["CTRL_Master"].matrix_local.to_3x3().inverted()
            position, forward = context.scene.cursor.location, local @ roads.Vector((0, -1, 0))
        else:
            marker = roads.spawns(context).get(context.scene.apex_world.spawn)
            if marker is None:
                raise ValueError("This world has no spawn point; use the 3D cursor.")
            context.view_layer.update()
            position = marker.matrix_world.translation
            root = build.root_object(context.scene)
            forward = roads.Vector(marker["apx_forward"])
            if root:
                forward = root.matrix_world.to_3x3() @ forward
        roads.place_on_road(context, col, position, forward)


class APEX_OT_world_light(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.world_light"
    bl_label = "Apply Lighting"
    bl_description = "A sun and a sky as an editable starting point; the old world is remembered"

    def run(self, context):
        w = context.scene.apex_world
        hdri = bpy.path.abspath(w.hdri) if w.hdri else ""
        if hdri and not Path(hdri).is_file():
            raise ValueError("The HDRI file was not found.")
        lighting.apply(context.scene, w.preset, hdri, w.ambient, 1.0 if w.wet_road else None)


class APEX_OT_world_light_remove(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.world_light_remove"
    bl_label = "Remove Lighting"
    bl_description = "Delete the preset's sun, sky and lamps and restore the previous world"

    def run(self, context):
        lighting.remove(context.scene)


def _focus(context):
    col = vscene.active_vehicle(context)
    rig = vscene.rig_of(col) if col else None
    if rig:
        context.view_layer.update()
        return (rig.matrix_world @ rig.pose.bones["CTRL_Master"].matrix).translation.copy()
    return context.scene.cursor.location.copy()


class APEX_OT_world_lamps(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.world_lamps"
    bl_label = "Add Lamps"
    bl_description = "Place real lights: at lamp meshes near the car, or along the driving path (tunnels)"

    where: EnumProperty(items=[("MESHES", "At Lamp Meshes", ""), ("PATH", "Along Path", ""),
                               ("CLEAR", "Clear", "")])

    def run(self, context):
        w = context.scene.apex_world
        if self.where == "CLEAR":
            self.report({"INFO"}, f"{lighting.clear_lamps(context.scene)} lamps removed")
            return
        if self.where == "MESHES":
            places = lighting.lamp_candidates(context.scene, _focus(context), w.lamp_radius)
            if not places:
                raise ValueError("No mesh named like a lamp nearby. Try Along Path, or add lights by hand.")
        else:
            from ..animation import path_tools

            curve = _path(context)
            line = path_tools.polyline(curve)
            length = path_tools.length_of(curve)
            focus = _focus(context)
            places = []
            for i in range(int(length / w.lamp_spacing) + 1):
                point, _direction = path_tools.point_at(line, i * w.lamp_spacing / length)
                places.append(point + roads.Vector((0, 0, w.lamp_height)))
            places.sort(key=lambda p: (p - focus).length)
        count = lighting.add_lamps(context.scene, places, w.lamp_power, limit=w.lamp_limit)
        self.report({"INFO"}, f"{count} lamps" + (f" ({len(places) - count} left out by the limit)"
                                                  if len(places) > count else ""))


def _style_world(context, style, outline):
    objects = [o for o in build.world_objects(context.scene) if o.type == "MESH" and o["apx_category"] != "Collision"]
    if not objects:
        raise ValueError("Import a track first.")
    ident = build.data_of(context.scene) and build.root_collection(context.scene)["apx_world"]
    if style == "REALISTIC":
        count = toon.restore(objects)
        outlines.apply(ident, objects, "OFF")
    else:
        count = toon.convert(objects, style, "UNIVERSAL", context.scene)
        outlines.apply(ident, objects, styles.STYLES[style]["outline"] if outline else "OFF")
    build.root_collection(context.scene)["apx_style"] = style
    style_apply._view_transform(context.scene)
    return count


class APEX_OT_world_style(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.world_style"
    bl_label = "Apply Style"
    bl_description = "Style the vehicles, the environment or both. Characters are never changed"

    def run(self, context):
        w = context.scene.apex_world
        night = w.style == "NIGHT_CINEMATIC"
        style = "REALISTIC" if night else w.style
        cars = vscene.vehicle_collections(context.scene)
        if w.style_target in ("VEHICLES", "BOTH"):
            if not cars and w.style_target == "VEHICLES":
                raise ValueError("Import a car first.")
            for col in cars:
                style_apply.apply(context, col, style)
        if w.style_target in ("ENVIRONMENT", "BOTH"):
            _style_world(context, style, w.style_outline)
        if night:
            lighting.apply(context.scene, "NIGHT")


class WorldPanel(Panel):
    pass


class APEX_PT_world(WorldPanel, bpy.types.Panel):
    bl_idname = "APEX_PT_world"
    bl_label = "World Studio"

    def draw(self, context):
        layout, w = self.layout, context.scene.apex_world
        row = layout.row(align=True)
        row.operator("apex.world_refresh", icon="FILE_REFRESH")
        if not _library["tracks"]:
            layout.label(text="Assetto Corsa tracks. Refresh to list them.", icon="INFO")
            return
        row = layout.row(align=True)
        row.prop(w, "search", text="", icon="VIEWZOOM")
        row.prop(w, "favorites_only", text="", icon="SOLO_ON")
        row = layout.row(align=True)
        row.prop(w, "track", text="")
        starred = w.track in favorites()
        row.operator("apex.world_favorite", text="", icon="SOLO_ON" if starred else "SOLO_OFF")
        track = selected_track(context)
        if track is None:
            return
        if len(track.layouts) > 1:
            layout.prop(w, "layout")
        chosen = track.layout("" if w.layout == "_" else w.layout)
        picture = state.thumbnail(preview_of(track, chosen))
        if picture:
            layout.template_icon(icon_value=picture, scale=7.0)
        else:
            layout.operator("apex.world_thumbnail", icon="IMAGE_DATA")
        ui = chosen.ui
        facts = [str(ui[k]) for k in ("country", "city") if ui.get(k)]
        if ui.get("length"):
            facts.append(f"length {ui['length']}")
        if ui.get("pitboxes"):
            facts.append(f"{ui['pitboxes']} pit boxes")
        if facts:
            layout.label(text=", ".join(facts)[:60])
        layout.prop(w, "mode")
        layout.prop(w, "texture_limit")
        row = layout.row(align=True)
        row.operator("apex.world_estimate", icon="INFO")
        row.operator("apex.world_import", icon="IMPORT")
        if w.progress:
            layout.progress(factor=w.progress, text="Importing")
        if w.status:
            box = layout.box()
            for line in w.status.split("\n"):
                box.label(text=line.lstrip("! "), icon="ERROR" if line.startswith("!") else "NONE")


class APEX_PT_world_options(WorldPanel, bpy.types.Panel):
    bl_idname = "APEX_PT_world_options"
    bl_parent_id = "APEX_PT_world"
    bl_label = "Import Options"

    def draw(self, context):
        layout, w = self.layout, context.scene.apex_world
        if w.mode == "CUSTOM":
            layout.column().prop(w, "categories")
        layout.prop(w, "road_physics")
        layout.prop(w, "collision")
        layout.prop(w, "area")
        if w.area != "OFF":
            layout.prop(w, "area_radius")
        if w.area == "LINE":
            layout.prop(w, "line_at")
        if len(w.models):
            box = layout.box()
            for item in w.models:
                row = box.row()
                row.prop(item, "use", text=f"{item.name[:34]}  {item.size:.0f} MB")
            layout.operator("apex.world_models", text="Use All Models").clear = True
        else:
            layout.operator("apex.world_models", icon="FILE_3D")
        if _library["tracks"] and selected_track(context):
            layout.operator("apex.world_thumbnail", icon="IMAGE_DATA")


class APEX_PT_world_scene(WorldPanel, bpy.types.Panel):
    bl_idname = "APEX_PT_world_scene"
    bl_parent_id = "APEX_PT_world"
    bl_label = "Imported Track"

    def draw(self, context):
        layout, w = self.layout, context.scene.apex_world
        col = build.root_collection(context.scene)
        if col is None:
            layout.label(text="No track in this scene.", icon="INFO")
            return
        data = json.loads(col["apx_data"])
        layout.label(text=data.get("name", ""), icon="WORLD")
        flow = layout.grid_flow(row_major=True, columns=2, even_columns=True, align=True)
        for child in col.children:
            name = child.get("apx_name", child.name)
            flow.operator("apex.world_category", text=name, depress=not child.hide_viewport,
                          icon="HIDE_ON" if child.hide_viewport else "HIDE_OFF").name = name
        box = layout.box()
        box.prop(w, "spawn")
        box.operator("apex.world_place_car", text="Place Car on Spawn", icon="AUTO").at_cursor = False
        box.operator("apex.world_place_car", text="Place Car at 3D Cursor", icon="CURSOR").at_cursor = True
        layout.operator("apex.world_remove", icon="TRASH")


class APEX_PT_world_road(WorldPanel, bpy.types.Panel):
    bl_idname = "APEX_PT_world_road"
    bl_parent_id = "APEX_PT_world"
    bl_label = "Road and Racing Line"

    def draw(self, context):
        layout, w = self.layout, context.scene.apex_world
        layout.operator("apex.road_snap", icon="SNAP_ON")
        layout.operator("apex.road_unsnap", icon="LOOP_BACK")
        layout.prop(w, "road_offset")
        layout.prop(w, "road_bank")
        if context.scene.apex_look.advanced:
            layout.prop(w, "road_spacing")
            layout.prop(w, "road_smoothing")
            layout.prop(context.scene, "apex_road_selected")
        ai = build.data_of(context.scene).get("ai", {})
        box = layout.box()
        if not ai:
            box.label(text="No AI line in this track.", icon="INFO")
            return
        row = box.row(align=True)
        row.prop(w, "ai_start")
        row.prop(w, "ai_end")
        box.prop(w, "ai_reverse")
        box.prop(w, "ai_tolerance")
        if "fast_lane.ai" in ai:
            box.operator("apex.world_import_ai", text="Import Racing Line", icon="CURVE_PATH").line = "fast_lane.ai"
        if "pit_lane.ai" in ai:
            box.operator("apex.world_import_ai", text="Import Pit Lane", icon="CURVE_PATH").line = "pit_lane.ai"


class APEX_PT_world_light(WorldPanel, bpy.types.Panel):
    bl_idname = "APEX_PT_world_light"
    bl_parent_id = "APEX_PT_world"
    bl_label = "Sky, Lamps and Style"

    def draw(self, context):
        layout, w = self.layout, context.scene.apex_world
        box = layout.box()
        box.prop(w, "preset")
        box.prop(w, "ambient")
        box.prop(w, "hdri")
        box.prop(w, "wet_road")
        row = box.row(align=True)
        row.operator("apex.world_light", icon="LIGHT_SUN")
        row.operator("apex.world_light_remove", text="", icon="TRASH")
        box = layout.box()
        box.label(text="Lamps (real lights, near the car)")
        box.prop(w, "lamp_power")
        box.prop(w, "lamp_limit")
        box.prop(w, "lamp_radius")
        box.operator("apex.world_lamps", text="At Lamp Meshes", icon="LIGHT_POINT").where = "MESHES"
        row = box.row(align=True)
        row.prop(w, "lamp_spacing")
        row.prop(w, "lamp_height")
        row = box.row(align=True)
        row.operator("apex.world_lamps", text="Along Path", icon="CURVE_PATH").where = "PATH"
        row.operator("apex.world_lamps", text="", icon="TRASH").where = "CLEAR"
        box = layout.box()
        box.prop(w, "style_target")
        box.prop(w, "style")
        box.prop(w, "style_outline")
        box.operator("apex.world_style", icon="SHADING_RENDERED")


CLASSES = (ApexWorldModel, ApexWorld, APEX_OT_world_refresh, APEX_OT_world_favorite, APEX_OT_world_thumbnail,
           APEX_OT_world_models, APEX_OT_world_estimate, APEX_OT_world_import, APEX_OT_world_remove,
           APEX_OT_world_category, APEX_OT_road_snap, APEX_OT_road_unsnap, APEX_OT_world_ai, APEX_OT_place_car,
           APEX_OT_world_light, APEX_OT_world_light_remove, APEX_OT_world_lamps, APEX_OT_world_style,
           APEX_PT_world, APEX_PT_world_options, APEX_PT_world_scene, APEX_PT_world_road, APEX_PT_world_light)
