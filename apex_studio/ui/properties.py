# SPDX-License-Identifier: GPL-3.0-or-later
"""Scene (browser and tool settings) and per-vehicle collection properties."""
import bpy
from bpy.props import (BoolProperty, CollectionProperty, EnumProperty, FloatProperty, FloatVectorProperty,
                       IntProperty, PointerProperty, StringProperty)

from ..core import catalogue
from ..core import scene as vscene
from ..core.vehicle import LIGHT_GROUPS
from ..materials import pbr
from ..sound_lab import effects as sound_effects
from ..sound_lab import profiles as sound_profiles
from ..sound_lab import spatial
from ..style_lab import apply as style_apply
from ..style_lab import outlines, styles, toon
from . import state

_enum_refs = {}  # Blender requires Python to keep dynamic enum strings alive


def _keep(key, items):
    _enum_refs[key] = items
    return items


# ---- browser -------------------------------------------------------------

def refill(settings, context=None):
    """Rebuild the visible car list from the catalogue and the filters."""
    selected = settings.cars[settings.car_index].car_id if 0 <= settings.car_index < len(settings.cars) else ""
    settings.cars.clear()
    entries = catalogue.query(state.cache(), settings.game, settings.search,
                              "" if settings.brand == "ALL" else settings.brand,
                              settings.year_from, settings.year_to, settings.kind)
    favorites = set(state.cache().get("favorites", []))
    for entry in entries:
        item = settings.cars.add()
        item.car_id = item.name = entry["id"]
        item.label = entry["name"]
        item.brand = entry["brand"]
        item.year = entry["year"]
        item.supported = entry["supported"]
        item.favorite = f"{settings.game}:{entry['id']}" in favorites
    index = next((i for i, item in enumerate(settings.cars) if item.car_id == selected), 0)
    settings.car_index = index


def selected_entry(settings):
    if 0 <= settings.car_index < len(settings.cars):
        car_id = settings.cars[settings.car_index].car_id
        return state.cache()["games"].get(settings.game, {}).get("entries", {}).get(car_id)
    return None


def _brand_items(settings, context):
    return _keep("brand", [("ALL", "All makes", "")]
                 + [(b, b, "") for b in catalogue.brands(state.cache(), settings.game)])


def _game_changed(settings, context):
    settings.brand = "ALL"
    refill(settings, context)


def _skin_items(settings, context):
    entry = selected_entry(settings)
    skins = entry["skins"] if entry and settings.game == "AC" else []
    return _keep("skin", [(s, s.replace("_", " "), "") for s in skins] or [("NONE", "Default", "")])


class ApexCar(bpy.types.PropertyGroup):
    car_id: StringProperty()
    label: StringProperty()
    brand: StringProperty()
    year: IntProperty()
    supported: BoolProperty()
    favorite: BoolProperty()


class ApexScene(bpy.types.PropertyGroup):
    game: EnumProperty(name="Game", items=[("AC", "Assetto Corsa", ""), ("FH6", "Forza Horizon 6", "")],
                       update=_game_changed)
    search: StringProperty(name="Search", options={"TEXTEDIT_UPDATE"}, update=refill)
    brand: EnumProperty(name="Make", items=_brand_items, update=refill)
    year_from: IntProperty(name="From Year", min=0, max=2100, update=refill)
    year_to: IntProperty(name="To Year", min=0, max=2100, update=refill)
    kind: EnumProperty(name="Show", update=refill, items=[
        ("ALL", "All", ""), ("ORIGINAL", "Originals", "Content shipped with the game"),
        ("MOD", "Mods", "Community content"), ("FAVORITE", "Favorites", ""), ("RECENT", "Recent", "")])
    cars: CollectionProperty(type=ApexCar)
    car_index: IntProperty()
    skin: EnumProperty(name="Skin", items=_skin_items)
    lod: IntProperty(name="LOD", min=0, max=5, description="0 is the most detailed model")
    include_collision: BoolProperty(name="Collision Mesh", description="Also import the collider (hidden)")
    auto_rig: BoolProperty(name="Rig After Import", default=True)
    paint_index: IntProperty(name="Factory Paint", min=0, description="FH6 factory colour number")
    tyre_radius_front: FloatProperty(name="Front Tyre Radius", min=0.0, max=1.0, unit="LENGTH",
                                     description="FH6 only. 0 estimates it from the wheel arches")
    tyre_radius_rear: FloatProperty(name="Rear Tyre Radius", min=0.0, max=1.0, unit="LENGTH",
                                    description="FH6 only. 0 estimates it from the wheel arches")
    active_vehicle: StringProperty()
    scan_progress: StringProperty()

    # drive
    start: IntProperty(name="Start", default=1)
    end: IntProperty(name="End", default=120)
    path: PointerProperty(name="Path", type=bpy.types.Object, poll=lambda self, o: o.type == "CURVE")
    ground: PointerProperty(name="Ground", type=bpy.types.Object, poll=lambda self, o: o.type == "MESH",
                            description="Optional mesh the wheels follow")
    reverse: BoolProperty(name="Reverse")
    easing: EnumProperty(name="Easing", items=[("LINEAR", "Constant speed", ""), ("EASE_IN", "Accelerate", ""),
                                                ("EASE_OUT", "Brake", ""), ("EASE_BOTH", "Accelerate and brake", "")])
    distance: FloatProperty(name="Distance", min=0.0, unit="LENGTH", description="0 drives the whole path")
    auto_steer: BoolProperty(name="Automatic Steering", default=True)
    suspension_stiffness: FloatProperty(name="Stiffness (Hz)", default=3.0, min=0.5, max=10.0)
    suspension_damping: FloatProperty(name="Damping", default=0.55, min=0.05, max=1.5)
    preset: EnumProperty(name="Preset", items=lambda s, c: _preset_items())
    preset_speed: FloatProperty(name="Speed", default=1.0, min=0.1, max=3.0)
    preset_intensity: FloatProperty(name="Intensity", default=1.0, min=0.0, max=2.0)
    preset_direction: EnumProperty(name="Direction", items=[("1", "Left", ""), ("-1", "Right", "")])

    # recording
    capture_game: EnumProperty(name="Source", items=[("AC", "Assetto Corsa", ""), ("FH6", "Forza Horizon 6", "")])
    capture_host: StringProperty(name="Listen Address", default="127.0.0.1",
                                 description="Keep 127.0.0.1 unless the game runs on another machine")
    capture_port: IntProperty(name="FH6 Port", default=5606, min=1024, max=65535)
    capture_status: StringProperty()
    recording_file: StringProperty(name="Recording", subtype="FILE_PATH")
    trim_start: FloatProperty(name="Trim Start (s)", min=0.0)
    trim_end: FloatProperty(name="Trim End (s)", min=0.0)
    play_speed: FloatProperty(name="Playback Speed", default=1.0, min=0.1, max=4.0)
    smoothing: IntProperty(name="Smoothing", default=2, min=0, max=20)
    reduce_keys: BoolProperty(name="Reduce Keyframes", default=True)
    influence: FloatProperty(name="Influence", default=1.0, min=0.0, max=1.0)
    rotate_recording: FloatProperty(name="Rotate", subtype="ANGLE")

    # cinematic
    camera_preset: EnumProperty(name="Camera", items=lambda s, c: _camera_items())
    shake: FloatProperty(name="Shake", min=0.0, max=5.0)
    follow_lag: IntProperty(name="Follow Smoothing", min=0, max=48)
    hdri: StringProperty(name="HDRI", subtype="FILE_PATH", description="Your own environment image (optional)")
    wet_floor: BoolProperty(name="Wet Floor")
    studio_brightness: FloatProperty(name="Brightness", default=1.0, min=0.1, max=4.0)


def _preset_items():
    from ..animation.presets import PRESETS

    return _keep("preset", [(k, v[0], "") for k, v in PRESETS.items()])


def _camera_items():
    from ..cinematics.cameras import PRESETS

    return _keep("camera", [(k, v[0], "") for k, v in PRESETS.items()])


# ---- per vehicle -----------------------------------------------------------

def _material_update(name):
    def update(self, context):
        col = self.id_data
        value = getattr(self, name)
        if name == "finish":
            if value == "ORIGINAL":
                for material in pbr.vehicle_materials(col["apx_id"]):
                    if material.get("apx_category") == "paint" and not material.get("apx_original"):
                        pbr.restore(material)
                _restyle(self, context)
                return
            controls = {"finish": value}
        else:
            controls = {name: value if isinstance(value, (float, str, bool)) else tuple(value)}
        if name in ("paint_color", "secondary_color", "paint_cover"):
            key = "secondary_color" if name == "secondary_color" else "paint_color"
            controls = {key: tuple(getattr(self, key)), "paint_cover": self.paint_cover}
        pbr.apply_controls(col["apx_id"], controls)

    return update


def _colour(name, label, default, description=""):
    return FloatVectorProperty(name=label, subtype="COLOR", size=3, min=0.0, max=1.0, default=default,
                               description=description, update=_material_update(name))


def _restyle(self, context):
    col = self.id_data
    if col.get("apx_style", "REALISTIC") != "REALISTIC" or self.style != "REALISTIC" or self.outline != "STYLE":
        style_apply.apply(context, col, self.style, self.light_mode, self.outline)


def _toon_all(name):
    def update(self, context):
        value = getattr(self, name)
        socket_name = name.replace("toon_", "").replace("_", " ").title()
        seen = set()
        for obj in vscene.objects(self.id_data):
            material = obj.active_material
            if material is None or material.name in seen or not material.get("apx_original"):
                continue
            seen.add(material.name)
            category = toon.category_of(material["apx_original"])
            base = styles.values_for(self.style, category).get(socket_name)
            node = material.node_tree.nodes.get("APX_Toon")
            if node is None or base is None:
                continue
            if isinstance(base, tuple):
                node.inputs[socket_name].default_value = (*value, 1.0)
            else:  # sliders scale the per-class value
                node.inputs[socket_name].default_value = base * value

    return update


def _outline_width(self, context):
    outlines.set_width(self.id_data["apx_id"], self.outline_width)


def _outline_color(self, context):
    outlines.set_color(self.id_data["apx_id"], tuple(self.outline_color))


class ApexVehicle(bpy.types.PropertyGroup):
    paint_color: _colour("paint_color", "Primary Paint", (0.5, 0.02, 0.02))
    paint_cover: BoolProperty(
        name="Cover Skin", update=_material_update("paint_cover"),
        description="Replace the skin's colour (hides painted decals) instead of tinting it")
    secondary_color: _colour("secondary_color", "Secondary Paint", (0.8, 0.8, 0.8))
    wheel_color: _colour("wheel_color", "Wheels", (0.35, 0.35, 0.37))
    caliper_color: _colour("caliper_color", "Calipers", (0.6, 0.02, 0.02))
    interior_color: _colour("interior_color", "Interior Tint", (1.0, 1.0, 1.0))
    glass_tint: _colour("glass_tint", "Glass Tint", (0.8, 0.85, 0.85))
    glass_opacity: FloatProperty(name="Glass Opacity", default=0.22, min=0.02, max=1.0,
                                 update=_material_update("glass_opacity"))
    finish: EnumProperty(name="Paint Finish", update=_material_update("finish"), items=[
        ("ORIGINAL", "As Imported", ""), ("GLOSS", "Gloss", ""), ("METALLIC", "Metallic", ""),
        ("PEARL", "Pearlescent", ""), ("MATTE", "Matte", ""), ("SATIN", "Satin", "")])
    metallic: FloatProperty(name="Metallic", default=0.5, min=0.0, max=1.0, update=_material_update("metallic"))
    roughness: FloatProperty(name="Roughness", default=0.3, min=0.0, max=1.0, update=_material_update("roughness"))
    coat: FloatProperty(name="Clear Coat", default=1.0, min=0.0, max=1.0, update=_material_update("coat"))
    flake: FloatProperty(name="Flake", default=0.2, min=0.0, max=1.0, update=_material_update("flake"))
    carbon_gloss: FloatProperty(name="Carbon Clear Coat", default=0.8, min=0.0, max=1.0,
                                update=_material_update("carbon_gloss"))
    dirt: FloatProperty(name="Dirt", min=0.0, max=1.0, update=_material_update("dirt"))

    style: EnumProperty(name="Style", default="REALISTIC",
                        items=[("REALISTIC", "Realistic", "Physically based materials")]
                        + [(k, v["label"], "") for k, v in styles.STYLES.items()])
    light_mode: EnumProperty(name="Toon Lighting", default="AUTO", items=[
        ("AUTO", "Automatic", "Scene lights with Eevee, the arrow with Cycles"),
        ("UNIVERSAL", "Arrow (Eevee + Cycles)", "Ignores scene lights; only the sky preset tints it"),
        ("EEVEE", "Scene Lights (Eevee only)", "Follows sky, lamps, headlights and shadows, with glints")])
    outline: EnumProperty(name="Outlines", default="STYLE", items=[
        ("STYLE", "Style Default", ""), ("OFF", "Off", ""), ("CLEAN", "Clean", ""), ("ARCADE", "Arcade", ""),
        ("MANGA", "Manga", ""), ("HEAVY", "Heavy Ink", "")])
    outline_width: FloatProperty(name="Line Width", default=0.0075, min=0.001, max=0.04, unit="LENGTH",
                                 update=_outline_width)
    outline_color: FloatVectorProperty(name="Ink", subtype="COLOR", size=3, min=0.0, max=1.0,
                                       default=(0.0, 0.0, 0.0), update=_outline_color)
    toon_reflection: FloatProperty(name="Reflections", default=1.0, min=0.0, max=2.0,
                                   update=_toon_all("toon_reflection"))
    toon_band_width: FloatProperty(name="Band Width", default=1.0, min=0.2, max=3.0,
                                   update=_toon_all("toon_band_width"))
    toon_band_sharpness: FloatProperty(name="Band Sharpness", default=1.0, min=0.0, max=1.1,
                                       update=_toon_all("toon_band_sharpness"))
    toon_secondary_band: FloatProperty(name="Secondary Highlights", default=1.0, min=0.0, max=2.0,
                                       update=_toon_all("toon_secondary_band"))
    toon_horizon_contrast: FloatProperty(name="Reflection Contrast", default=1.0, min=0.0, max=2.0,
                                         update=_toon_all("toon_horizon_contrast"))
    toon_metal_gradient: FloatProperty(name="Metallic Stylization", default=1.0, min=0.0, max=2.0,
                                       update=_toon_all("toon_metal_gradient"))
    toon_saturation: FloatProperty(name="Saturation", default=1.0, min=0.0, max=2.0,
                                   update=_toon_all("toon_saturation"))
    toon_light_threshold: FloatProperty(name="Shadow Threshold", default=1.0, min=0.0, max=1.8,
                                        update=_toon_all("toon_light_threshold"))
    toon_hardness: FloatProperty(name="Hardness", default=1.0, min=0.0, max=1.1, update=_toon_all("toon_hardness"))
    toon_rim: FloatProperty(name="Rim Light", default=1.0, min=0.0, max=3.0, update=_toon_all("toon_rim"))
    toon_shadow_tint: FloatVectorProperty(name="Shadow Colour", subtype="COLOR", size=3, min=0.0, max=1.0,
                                          default=(0.5, 0.48, 0.66), update=_toon_all("toon_shadow_tint"))
    toon_highlight_color: FloatVectorProperty(name="Highlight Colour", subtype="COLOR", size=3, min=0.0, max=1.0,
                                              default=(1.0, 0.98, 0.94), update=_toon_all("toon_highlight_color"))

    # vfx
    vfx_kind: EnumProperty(name="Tyre Effect", items=[
        ("SMOKE", "Smoke", ""), ("DUST", "Dust / Dirt", ""), ("SPRAY", "Water Spray", ""),
        ("DEBRIS", "Gravel / Debris", ""), ("SPARKS", "Sparks", "")])
    vfx_style: EnumProperty(name="Effect Look", items=[("REALISTIC", "Realistic", ""), ("TOON", "Stylized", "")])
    vfx_quality: EnumProperty(name="Quality", items=[("PREVIEW", "Preview", ""), ("RENDER", "Render", "")])
    vfx_volumetric: BoolProperty(name="Volumetric (slow)", description="Volume shading for realistic smoke")
    vfx_intensity: FloatProperty(name="Density", default=1.0, min=0.0, max=4.0)
    vfx_size: FloatProperty(name="Size", default=1.0, min=0.2, max=4.0)
    vfx_lifetime: FloatProperty(name="Lifetime", default=1.0, min=0.2, max=4.0)
    vfx_expansion: FloatProperty(name="Expansion", default=1.0, min=0.2, max=3.0)
    vfx_turbulence: FloatProperty(name="Turbulence", default=1.0, min=0.0, max=4.0)
    vfx_use_color: BoolProperty(name="Custom Colour")
    vfx_color: FloatVectorProperty(name="Colour", subtype="COLOR", size=3, min=0.0, max=1.0, default=(0.8, 0.8, 0.8))
    vfx_wind: FloatVectorProperty(name="Wind", size=3, default=(0.4, 0.3, 0.0), unit="VELOCITY")
    vfx_ground: FloatProperty(name="Ground Height", default=0.0, unit="LENGTH")
    vfx_seed: IntProperty(name="Seed", default=7, min=0)
    vfx_auto_burnout: BoolProperty(name="Burnouts", default=True)
    vfx_auto_drift: BoolProperty(name="Drifts", default=True)
    vfx_auto_brake: BoolProperty(name="Hard Braking", default=True)
    vfx_auto_driving: BoolProperty(name="While Driving", description="For dust, spray or gravel")
    vfx_skid_marks: BoolProperty(name="Skid Marks", default=True)
    flame_auto: BoolProperty(name="Automatic Backfires", default=True,
                             description="From throttle lift-off and gear changes")
    flame_length: FloatProperty(name="Length", default=0.55, min=0.1, max=2.0, unit="LENGTH")
    flame_radius: FloatProperty(name="Width", default=0.05, min=0.01, max=0.3, unit="LENGTH")
    flame_core: FloatVectorProperty(name="Core", subtype="COLOR", size=3, min=0.0, max=1.0, default=(0.12, 0.3, 1.0))
    flame_tip: FloatVectorProperty(name="Outer", subtype="COLOR", size=3, min=0.0, max=1.0, default=(1.0, 0.24, 0.02))
    flame_light: BoolProperty(name="Light Emission", default=True)
    heat_gain: FloatProperty(name="Heating Rate", default=1.0, min=0.1, max=5.0)

    shift_style: EnumProperty(name="Shift Style", default="SPORT", items=[
        ("CASUAL", "Casual", ""), ("SPORT", "Sport", ""), ("RACE", "Race", ""),
        ("MISSED", "Missed Shift", "The first change hesitates at the gate")])
    rev_match: BoolProperty(name="Rev Match", default=True, description="Blip the throttle on downshifts")
    gear_type: EnumProperty(name="Transmission", default="manual", items=[
        ("manual", "Manual (H Pattern)", ""), ("sequential", "Sequential / Paddles", ""),
        ("automatic", "Automatic (P R N D)", "")])
    gear_count: IntProperty(name="Gears", default=6, min=4, max=7)
    reverse_place: EnumProperty(name="Reverse", default="DEFAULT", items=[
        ("DEFAULT", "Usual for This Count", ""), ("LEFT_UP", "Left of 1st", ""), ("LEFT_DOWN", "Left of 2nd", ""),
        ("RIGHT_DOWN", "Below 5th / Right of Last", ""), ("BEYOND_UP", "Beyond Top Gear", "")])
    push_down: BoolProperty(name="Push Down for Reverse")

    # rig tools
    assign_role: EnumProperty(name="Part", items=[
        (r, r.replace("_", " ").title(), "") for r in
        ("body", "interior", "glass", "light", "tyre", "rim", "disc", "caliper", "hub", "door", "hood", "trunk",
         "spoiler", "steering_wheel", "suspension", "exhaust", "other")])
    assign_wheel: EnumProperty(name="Wheel", items=[("FL", "Front Left", ""), ("FR", "Front Right", ""),
                                                    ("RL", "Rear Left", ""), ("RR", "Rear Right", "")])
    assign_movable: EnumProperty(name="Hinged Part", items=[
        ("door_L", "Left Door", ""), ("door_R", "Right Door", ""), ("door_RL", "Rear Left Door", ""),
        ("door_RR", "Rear Right Door", ""), ("hood", "Hood", ""), ("trunk", "Trunk", ""),
        ("spoiler", "Spoiler", ""), ("steering_wheel", "Steering Wheel", ""),
        ("window_FL", "Front Left Window", ""), ("window_FR", "Front Right Window", ""),
        ("window_RL", "Rear Left Window", ""), ("window_RR", "Rear Right Window", ""),
        ("shifter", "Gear Lever", ""), ("pedal_throttle", "Accelerator Pedal", ""),
        ("pedal_brake", "Brake Pedal", ""), ("pedal_clutch", "Clutch Pedal", ""),
        ("handbrake", "Handbrake", ""), ("popup_L", "Left Pop-up Lamp", ""), ("popup_R", "Right Pop-up Lamp", "")])
    assign_light: EnumProperty(name="Lamp", items=[(g, g.replace("_", " ").title(), "") for g in LIGHT_GROUPS])
    category: EnumProperty(name="Material Type", items=[
        (c, c.replace("_", " ").title(), "") for c in
        ("paint", "paint_secondary", "livery", "carbon", "chrome", "metal", "plastic", "rubber", "tyre", "leather",
         "fabric", "glass", "glass_tint", "lens", "emissive", "disc", "caliper", "rim", "interior", "mirror",
         "black", "generic")])


class ApexSound(bpy.types.PropertyGroup):
    """Sound Lab bake settings of the scene."""

    source: EnumProperty(name="Sound Source", default="AUTO", items=[
        ("AUTO", "Best Available", "The car's own AC sample bank, otherwise a procedural voice"),
        ("PRESET", "Procedural Preset", "Original synthesis"),
        ("CUSTOM", "My Recordings", "A folder of RPM-named WAV, OGG or FLAC loops"),
        ("SAVED", "Saved Profile", "A profile saved earlier")])
    preset: EnumProperty(name="Preset", items=[(k, v.name, "") for k, v in sound_profiles.PRESETS.items()])
    folder: StringProperty(name="Folder", subtype="DIR_PATH")
    saved: StringProperty(name="Profile Name")
    perspective: EnumProperty(name="Listener", default="EXTERIOR", items=[
        (p, p.replace("_", " ").title(), "") for p in spatial.PERSPECTIVES])
    surface: EnumProperty(name="Surface", default="ASPHALT",
                          items=[(k, k.title(), "") for k in sound_effects.SURFACES])
    rate: EnumProperty(name="Sample Rate", default="48000", items=[
        ("44100", "44.1 kHz", ""), ("48000", "48 kHz", ""), ("96000", "96 kHz", "")])
    bits: EnumProperty(name="Bit Depth", default="24", items=[("16", "16 bit", ""), ("24", "24 bit", "")])
    output: StringProperty(name="Output", subtype="DIR_PATH", default="//audio/")
    stems: BoolProperty(name="Write Stems", default=True)
    all_vehicles: BoolProperty(name="All Vehicles", description="Mix every rigged car in the scene")
    doppler: BoolProperty(name="Doppler", default=True)
    muffle: FloatProperty(name="Cabin Muffling", default=1.0, min=0.25, max=4.0)
    normalise: BoolProperty(name="Normalise", default=True)
    limiter: BoolProperty(name="Limiter", default=True)
    fade_in: FloatProperty(name="Fade In", default=0.05, min=0.0, max=10.0, subtype="TIME_ABSOLUTE")
    fade_out: FloatProperty(name="Fade Out", default=0.25, min=0.0, max=10.0, subtype="TIME_ABSOLUTE")
    engine_start: BoolProperty(name="Engine Start")
    engine_stop: BoolProperty(name="Engine Stop")
    seed: IntProperty(name="Seed", default=11, min=0)
    volume_engine: FloatProperty(name="Engine", default=1.0, min=0.0, max=4.0)
    volume_exhaust: FloatProperty(name="Exhaust", default=1.0, min=0.0, max=4.0)
    volume_tyres: FloatProperty(name="Tyres", default=1.0, min=0.0, max=4.0)
    volume_turbo: FloatProperty(name="Turbo", default=1.0, min=0.0, max=4.0)
    volume_transmission: FloatProperty(name="Transmission", default=1.0, min=0.0, max=4.0)
    volume_mechanical: FloatProperty(name="Mechanical", default=1.0, min=0.0, max=4.0)
    last_report: StringProperty()


CLASSES = (ApexCar, ApexScene, ApexVehicle, ApexSound)


def register():
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    bpy.types.Scene.apex = PointerProperty(type=ApexScene)
    bpy.types.Scene.apex_sound = PointerProperty(type=ApexSound)
    bpy.types.Collection.apex = PointerProperty(type=ApexVehicle)


def unregister():
    del bpy.types.Collection.apex
    del bpy.types.Scene.apex_sound
    del bpy.types.Scene.apex
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
