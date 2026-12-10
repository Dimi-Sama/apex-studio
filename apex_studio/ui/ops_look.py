# SPDX-License-Identifier: GPL-3.0-or-later
"""Visual choices: car thumbnails, paint swatches, previews and engine audition."""
import dataclasses
import hashlib
import json
import os
import subprocess
import tempfile
from pathlib import Path

import bpy
import numpy as np
from bpy.props import BoolProperty, EnumProperty, FloatProperty, IntProperty, StringProperty

from ..animation import state as vstate
from ..cinematics import preview
from ..core import scene as vscene
from ..core.vehicle import WHEEL_KEYS
from ..sound_lab import bake, dsp, render
from . import properties, state
from .ops_garage import ApexOperator
from .ops_sound import bake_settings, cars_dir
from .ops_vehicle import vehicle
from .panels import Panel, VehiclePanel

PAGE = 24
_icons = None
_enum = []  # Blender needs the strings of dynamic enums to stay referenced
_audio = {"handle": None}

PAINTS = (  # name, colour (linear), finish
    ("Racing Red", (0.55, 0.012, 0.01), "GLOSS"), ("Sunset Orange", (0.8, 0.17, 0.0), "METALLIC"),
    ("Signal Yellow", (0.85, 0.55, 0.0), "GLOSS"), ("Lime", (0.22, 0.6, 0.02), "GLOSS"),
    ("British Green", (0.006, 0.07, 0.025), "METALLIC"), ("Teal", (0.0, 0.2, 0.22), "PEARL"),
    ("Bayside Blue", (0.0, 0.085, 0.45), "METALLIC"), ("Midnight Blue", (0.004, 0.012, 0.07), "PEARL"),
    ("Midnight Purple", (0.07, 0.008, 0.16), "PEARL"), ("Sakura Pink", (0.75, 0.18, 0.3), "GLOSS"),
    ("Pearl White", (0.82, 0.82, 0.8), "PEARL"), ("Silver", (0.45, 0.47, 0.5), "METALLIC"),
    ("Gunmetal", (0.07, 0.075, 0.085), "METALLIC"), ("Solid Black", (0.004, 0.004, 0.004), "GLOSS"),
    ("Matte Black", (0.012, 0.012, 0.012), "MATTE"), ("Matte Grey", (0.13, 0.135, 0.14), "MATTE"),
)


def _user_folder(name):
    package = __package__.rsplit(".", 1)[0]
    try:
        return Path(bpy.utils.extension_path_user(package, path=name, create=True))
    except ValueError:  # run from source, not installed as an extension
        folder = Path(tempfile.gettempdir()) / "apex_studio" / name
        folder.mkdir(parents=True, exist_ok=True)
        return folder


def swatch(color, finish):
    """Icon of a shaded ball in this paint. An illustration, not a render."""
    key = f"{finish}:" + ",".join(f"{c:.3f}" for c in color[:3])
    if _icons is None:
        return 0
    if key not in _icons:
        size = 64
        y, x = (np.mgrid[0:size, 0:size] + 0.5) / size * 2 - 1
        inside = x * x + y * y <= 0.92
        normal = np.dstack((x, y, np.sqrt(np.clip(0.92 - x * x - y * y, 0, 1))))
        normal /= np.maximum(np.linalg.norm(normal, axis=2, keepdims=True), 1e-6)
        light = np.array((-0.45, 0.6, 0.65))
        light /= np.linalg.norm(light)
        facing = np.clip(normal @ light, 0, 1)
        gloss, power, body = {"MATTE": (0.05, 4, 0.8), "METALLIC": (0.5, 14, 0.6), "PEARL": (0.55, 24, 0.7)}.get(
            finish, (0.8, 60, 0.75))
        shade = np.array(color[:3]) * (0.25 + body * facing[..., None]) + gloss * (facing**power)[..., None]
        pixels = np.zeros((size, size, 4), np.float32)
        pixels[..., :3] = np.clip(shade, 0, 1) ** (1 / 2.2)  # icons are shown as sRGB
        pixels[..., 3] = inside
        item = _icons.new(key)
        item.icon_size = (size, size)
        item.icon_pixels_float = pixels.ravel().tolist()
    return _icons[key].icon_id


def user_paints():
    try:
        return json.loads((_user_folder("presets") / "paints.json").read_text())
    except (OSError, ValueError):
        return []


# ---- car pictures -----------------------------------------------------------

def preview_key(game, entry, skin="", paint=0):
    """Changes with the car's files and the chosen skin or paint."""
    status = state.status(game)
    folder = Path(status.cars_dir) / entry["id"] if status.cars_dir else None
    revision = folder.stat().st_mtime_ns if folder and folder.exists() else 0
    text = f"{game}:{entry['id']}:{skin}:{paint}:{revision}"
    return hashlib.sha1(text.encode()).hexdigest()[:20]


def picture(settings, entry):
    """The game's own thumbnail, else a preview we rendered earlier, else ''."""
    if entry.get("thumbnail") and Path(entry["thumbnail"]).is_file():
        return entry["thumbnail"]
    skin = settings.skin if settings.game == "AC" and settings.skin != "NONE" else ""
    made = _user_folder("previews") / f"{preview_key(settings.game, entry, skin, settings.paint_index)}.png"
    return str(made) if made.is_file() else ""


def _grid_items(self, context):
    settings = context.scene.apex
    entries = state.cache()["games"].get(settings.game, {}).get("entries", {})
    _enum.clear()
    placeholder = bpy.types.UILayout.bl_rna.functions["prop"].parameters["icon"].enum_items["MESH_DATA"].value
    start = self.page * PAGE
    for i, item in enumerate(settings.cars[start:start + PAGE], start):
        entry = entries.get(item.car_id, {})
        path = entry.get("thumbnail", "")
        icon = state.thumbnail(path) if path else 0
        name = item.label if icon else f"{item.label} (no picture)"
        _enum.append((str(i), name[:60], item.car_id, icon or placeholder, i))
    return _enum or [("0", "No cars", "", 0, 0)]


def _grid_picked(self, context):
    context.scene.apex.car_index = int(self.car_grid)


class ApexLook(bpy.types.PropertyGroup):
    advanced: BoolProperty(name="Advanced", description="Show every setting and the technical panels")
    page: IntProperty(name="Page", min=0)
    car_grid: EnumProperty(name="Car", items=_grid_items, update=_grid_picked)
    status: StringProperty(options={"SKIP_SAVE"})
    last_preview: StringProperty(subtype="FILE_PATH")
    rpm: FloatProperty(name="RPM", default=3500.0, min=500.0, max=12000.0)
    throttle: FloatProperty(name="Throttle", default=0.7, min=0.0, max=1.0, subtype="FACTOR")
    gear: IntProperty(name="Gear", default=3, min=0, max=7)
    inside: BoolProperty(name="Heard from Inside")
    volume: FloatProperty(name="Volume", default=0.5, min=0.0, max=1.0, subtype="FACTOR")


class APEX_OT_car_page(bpy.types.Operator):
    bl_idname = "apex.car_page"
    bl_label = "Other Page"

    step: IntProperty(default=1)

    def execute(self, context):
        look, settings = context.scene.apex_look, context.scene.apex
        last = max(0, (len(settings.cars) - 1) // PAGE)
        look.page = min(last, max(0, look.page + self.step))
        return {"FINISHED"}


class APEX_OT_car_preview(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.car_preview"
    bl_label = "Render Preview"
    bl_description = ("Import the selected car in a separate Blender and render it. Your scene is not touched. "
                      "Esc cancels")

    def _command(self, context):
        settings = context.scene.apex
        entry = properties.selected_entry(settings)
        if entry is None or not entry["supported"]:
            raise ValueError("Pick a car that can be imported.")
        status = state.status(settings.game)
        if not status.cars_dir:
            raise ValueError("The game was not found.")
        skin = settings.skin if settings.game == "AC" and settings.skin != "NONE" else ""
        self.out = _user_folder("previews") / f"{preview_key(settings.game, entry, skin, settings.paint_index)}.png"
        worker = Path(preview.__file__).with_name("preview_worker.py")
        return [bpy.app.binary_path, "-b", "--factory-startup", "--disable-autoexec", "--python-exit-code", "1",
                "--python", str(worker), "--", settings.game, str(status.cars_dir), entry["id"], skin,
                str(settings.paint_index), str(self.out)]

    def _spawn(self, context):
        command = self._command(context)
        profile = tempfile.mkdtemp(prefix="apex_preview_")
        env = {**os.environ, "BLENDER_USER_RESOURCES": profile}
        self.log = open(Path(profile) / "log.txt", "w+b")  # noqa: SIM115 - lives as long as the child
        return subprocess.Popen(command, stdout=self.log, stderr=subprocess.STDOUT, env=env)

    def _result(self, context, code):
        self.log.close()
        look = context.scene.apex_look
        if code != 0 or not self.out.is_file():
            look.status = "Preview failed: this car could not be imported."
            self.report({"ERROR"}, look.status)
            return {"CANCELLED"}
        preview.trim(self.out.parent)
        look.status, look.last_preview = "", str(self.out)
        return {"FINISHED"}

    def run(self, context):
        return self._result(context, self._spawn(context).wait(timeout=600))

    def invoke(self, context, event):
        try:
            self.process = self._spawn(context)
        except ValueError as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        context.scene.apex_look.status = "Rendering preview... (Esc cancels)"
        wm = context.window_manager
        self.timer = wm.event_timer_add(0.25, window=context.window)
        wm.modal_handler_add(self)
        return {"RUNNING_MODAL"}

    def modal(self, context, event):
        if event.type == "ESC":
            self.process.kill()
            self.process.wait()
            self.log.close()
            context.window_manager.event_timer_remove(self.timer)
            context.scene.apex_look.status = "Preview cancelled."
            return {"CANCELLED"}
        if event.type != "TIMER" or self.process.poll() is None:
            return {"PASS_THROUGH"}
        context.window_manager.event_timer_remove(self.timer)
        for area in context.screen.areas:
            area.tag_redraw()
        return self._result(context, self.process.returncode)


class APEX_OT_preview_clear(bpy.types.Operator):
    bl_idname = "apex.preview_clear"
    bl_label = "Clear Preview Cache"

    def execute(self, context):
        preview.trim(_user_folder("previews"), limit=0)
        context.scene.apex_look.last_preview = ""
        return {"FINISHED"}


class APEX_OT_vehicle_preview(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.vehicle_preview"
    bl_label = "Render This Car"
    bl_description = "Render the active car with its current paint and style, without touching your cameras"
    needs = "VEHICLE"

    def run(self, context):
        col = vehicle(context)
        out = Path(bpy.app.tempdir) / f"apex_car_{col['apx_id']}.png"
        preview.render(context, col, out)
        context.scene.apex_look.last_preview = str(out)
        if state.previews is not None and str(out) in state.previews:
            state.previews[str(out)].reload()


# ---- paint ------------------------------------------------------------------

class APEX_OT_paint_preset(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.paint_preset"
    bl_label = "Apply Paint"
    bl_description = "Paint the active car (other cars keep theirs)"
    needs = "VEHICLE"

    index: IntProperty()
    user: BoolProperty()

    def run(self, context):
        col = vehicle(context)
        if self.user:
            name, color, finish = user_paints()[self.index]
        else:
            name, color, finish = PAINTS[self.index]
        col.apex.finish = finish
        col.apex.paint_cover = True
        col.apex.paint_color = color
        self.report({"INFO"}, name)


class APEX_OT_paint_save(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.paint_save"
    bl_label = "Save as My Paint"
    needs = "VEHICLE"

    remove_last: BoolProperty()

    def run(self, context):
        paints = user_paints()
        if self.remove_last:
            paints = paints[:-1]
        else:
            v = vehicle(context).apex
            finish = v.finish if v.finish != "ORIGINAL" else "GLOSS"
            paints.append([f"My Paint {len(paints) + 1}", [round(c, 4) for c in v.paint_color], finish])
        (_user_folder("presets") / "paints.json").write_text(json.dumps(paints[-24:]))


# ---- engine audition --------------------------------------------------------

def engine_state(rpm, throttle, gear, idle, redline, seconds=3.0, fps=48):
    """A steady engine, long enough to judge a profile."""
    n = int(seconds * fps)
    rpm = min(max(rpm, idle * 0.8), redline)
    speed = 0.0 if gear == 0 else rpm / redline * (14.0 * gear)
    times = [i / fps for i in range(n)]
    blank = [0.0] * n
    return vstate.VehicleState(
        fps=fps, frames=list(range(1, n + 1)), time=times, position=[(0.0, -speed * t, 0.0) for t in times],
        forward=[(0.0, -1.0, 0.0)] * n, speed=[speed] * n, accel=blank, gear=[gear] * n, rpm=[rpm] * n,
        throttle=[throttle] * n, brake=blank, clutch=blank, handbrake=blank, steering=blank,
        wheel_speed={k: [speed] * n for k in WHEEL_KEYS}, wheel_slip={k: blank for k in WHEEL_KEYS},
        engine_running=[True] * n, engine_load=[throttle] * n, flame=blank, extra={}, shifts=[], backfires=[])


def audition(context, col, folder):
    """Render the steady engine of `col` to a WAV file; returns (path, source)."""
    look = context.scene.apex_look
    profile = bake.get_profile(col, cars_dir())
    settings = dataclasses.replace(bake_settings(context.scene), perspective="INTERIOR" if look.inside
                                   else "EXTERIOR")
    steady = engine_state(look.rpm, look.throttle, look.gear, profile.idle, profile.redline)
    samples = render.load_samples(profile, settings, bake.decode)
    result = render.render(steady, profile, settings, samples=samples)
    final = result.stems["Master"]
    peak = float(np.abs(final).max())
    if peak > 0:  # a fixed, moderate level whatever the profile
        final = final * (0.5 / peak) * look.volume
    fade = min(len(final) // 4, int(settings.rate * 0.05))
    ramp = np.linspace(0, 1, fade).reshape((-1,) + (1,) * (final.ndim - 1))
    final = final.copy()
    final[:fade] *= ramp
    final[-fade:] *= ramp[::-1]
    path = dsp.write_wav(Path(folder) / "apex_audition.wav", final, settings.rate, 16)
    return path, result.report.get("source", "")


def stop_audio():
    handle = _audio["handle"]
    _audio["handle"] = None
    if handle is not None:
        handle.stop()


class APEX_OT_engine_play(ApexOperator, bpy.types.Operator):
    bl_idname = "apex.engine_play"
    bl_label = "Preview Engine"
    bl_description = "Play three seconds of this car's engine at the chosen RPM and throttle"
    needs = "VEHICLE"

    def run(self, context):
        import aud

        stop_audio()
        path, source = audition(context, vehicle(context), bpy.app.tempdir)
        context.scene.apex_look.status = source[:120]
        if not bpy.app.background:
            _audio["handle"] = aud.Device().play(aud.Sound(str(path)))
        self.report({"INFO"}, source or "Playing")


class APEX_OT_engine_stop(bpy.types.Operator):
    bl_idname = "apex.engine_stop"
    bl_label = "Stop Preview"

    def execute(self, context):
        stop_audio()
        return {"FINISHED"}


# ---- panels -----------------------------------------------------------------

def _image(layout, path, scale=9.0):
    icon = state.thumbnail(path) if path else 0
    if icon:
        layout.template_icon(icon_value=icon, scale=scale)
    return bool(icon)


def draw_gallery(context, layout):
    """Thumbnail picker with the selected car's picture."""
    settings, look = context.scene.apex, context.scene.apex_look
    if not settings.cars:
        layout.label(text="Press Refresh to list your cars.", icon="INFO")
        return
    layout.template_icon_view(look, "car_grid", show_labels=True, scale=7.0, scale_popup=6.0)
    row = layout.row(align=True)
    row.operator("apex.car_page", text="", icon="TRIA_LEFT").step = -1
    pages = max(0, (len(settings.cars) - 1) // PAGE) + 1
    row.label(text=f"{len(settings.cars)} cars - page {look.page + 1} of {pages}")
    row.operator("apex.car_page", text="", icon="TRIA_RIGHT").step = 1
    entry = properties.selected_entry(settings)
    if entry is None:
        return
    layout.label(text=entry["name"])
    path = picture(settings, entry)
    if not path:
        layout.label(text="No picture for this car yet.", icon="IMAGE_DATA")
    elif path != entry.get("thumbnail"):
        _image(layout, path)
    layout.operator("apex.car_preview", icon="RENDER_STILL")
    if look.status:
        layout.label(text=look.status)


class APEX_PT_gallery(Panel, bpy.types.Panel):
    bl_idname = "APEX_PT_gallery"
    bl_label = "Car Gallery"
    bl_parent_id = "APEX_PT_garage"

    @classmethod
    def poll(cls, context):
        return context.scene.apex_look.advanced  # the basic Garage already shows it

    def draw(self, context):
        draw_gallery(context, self.layout)
        self.layout.operator("apex.preview_clear", icon="TRASH")


class APEX_PT_paint(VehiclePanel, bpy.types.Panel):
    bl_idname = "APEX_PT_paint"
    bl_label = "Paint Shop"

    def draw_vehicle(self, context, layout, col):
        v, look = col.apex, context.scene.apex_look
        _image(layout, look.last_preview)
        layout.operator("apex.vehicle_preview", icon="RENDER_STILL")
        layout.prop(v, "paint_color", text="Colour")
        layout.prop(v, "paint_cover")
        layout.prop(v, "finish", text="Finish")
        grid = layout.grid_flow(columns=4, even_columns=True, align=True)
        for i, (_name, color, finish) in enumerate(PAINTS):
            grid.operator("apex.paint_preset", text="", icon_value=swatch(color, finish)).index = i
        mine = user_paints()
        if mine:
            layout.label(text="My paints")
            grid = layout.grid_flow(columns=4, even_columns=True, align=True)
            for i, (_name, color, finish) in enumerate(mine):
                op = grid.operator("apex.paint_preset", text="", icon_value=swatch(color, finish))
                op.index, op.user = i, True
        row = layout.row(align=True)
        row.operator("apex.paint_save", icon="ADD")
        if mine:
            row.operator("apex.paint_save", text="", icon="REMOVE").remove_last = True
        factory = vscene.get_data(col).get("paint_options", [])
        if factory:
            box = layout.box()
            box.label(text=f"Factory paints ({len(factory)})")
            grid = box.grid_flow(columns=4, even_columns=True, align=True)
            for i, (_name, color) in enumerate(factory[:32]):
                grid.operator("apex.factory_paint", text="", icon_value=swatch(color, "METALLIC")).index = i
        for name in ("secondary_color", "wheel_color", "caliper_color", "glass_tint"):
            layout.prop(v, name)
        layout.prop(v, "glass_opacity", slider=True)
        layout.operator("apex.restore_materials", text="Restore Original", icon="LOOP_BACK")


class APEX_PT_audition(VehiclePanel, bpy.types.Panel):
    bl_idname = "APEX_PT_audition"
    bl_label = "Listen to the Engine"
    bl_parent_id = "APEX_PT_sound"
    bl_options = set()

    def draw_vehicle(self, context, layout, col):
        look = context.scene.apex_look
        for name in ("rpm", "throttle", "gear", "inside", "volume"):
            layout.prop(look, name)
        row = layout.row(align=True)
        row.operator("apex.engine_play", icon="PLAY")
        row.operator("apex.engine_stop", text="", icon="SNAP_FACE")
        if look.status:
            layout.label(text=look.status[:90])


CLASSES = (ApexLook, APEX_OT_car_page, APEX_OT_car_preview, APEX_OT_preview_clear, APEX_OT_vehicle_preview,
           APEX_OT_paint_preset, APEX_OT_paint_save, APEX_OT_engine_play, APEX_OT_engine_stop, APEX_PT_gallery,
           APEX_PT_paint, APEX_PT_audition)


def register_icons():
    global _icons
    import bpy.utils.previews

    _icons = bpy.utils.previews.new()


def unregister_icons():
    global _icons
    stop_audio()
    if _icons is not None:
        bpy.utils.previews.remove(_icons)
        _icons = None
