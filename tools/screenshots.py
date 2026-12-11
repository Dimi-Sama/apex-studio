"""Real screenshots of the installed extension for the tutorial.

    BLENDER_USER_RESOURCES=<test profile with the extension installed> \
    env -u WAYLAND_DISPLAY gamescope --backend headless -W 1920 -H 1080 -- \
        blender --enable-event-simulate -p 0 0 1920 1080 FILE.blend --python tools/screenshots.py -- OUT GROUP

GROUP: start, car, world, driver, motion. The headless gamescope display keeps the
windows off your desktop. The pictures show game assets: do not distribute them.
"""
import os
import sys
import traceback
from pathlib import Path

import bpy
from mathutils import Vector

ADDON = "bl_ext.user_default.apex_studio"
OUT, GROUP = sys.argv[sys.argv.index("--") + 1:][:2]
OUT = Path(OUT)
OUT.mkdir(parents=True, exist_ok=True)
apx = sys.modules[ADDON]


def mod(name):
    return sys.modules[f"{ADDON}.{name}"]


vscene = mod("core.scene")


def window():
    return bpy.context.window_manager.windows[0]


def area(kind="VIEW_3D"):
    return max((a for a in window().screen.areas if a.type == kind), key=lambda a: a.width * a.height)


def region(kind="WINDOW", of="VIEW_3D"):
    return next(r for r in area(of).regions if r.type == kind)


def run(op, *args, **kwargs):
    with bpy.context.temp_override(window=window(), area=area(), region=region()):
        return op(*args, **kwargs)


# ---- panels ----------------------------------------------------------------

def panel_classes():
    found = {}
    for name, module in list(sys.modules.items()):
        if not name.startswith(ADDON + ".ui"):
            continue
        for value in vars(module).values():
            if isinstance(value, type) and issubclass(value, bpy.types.Panel) and value.__module__ == name:
                found[value.__name__] = value
    return found


CLASSES = panel_classes()
OPTIONS = {n: set(c.bl_options) for n, c in CLASSES.items()}


def select_car(index):
    """Select as a click in the gallery would: the list and the thumbnail grid."""
    look = bpy.context.scene.apex_look
    look.page = index // mod("ui.ops_look").PAGE
    look.car_grid = str(index)


def only(*names, closed=()):
    """Show just these Apex panels (opened), so each picture stays readable."""
    for cls in CLASSES.values():
        if cls.is_registered:
            bpy.utils.unregister_class(cls)
    # parents first
    for name in sorted(names, key=lambda n: bool(getattr(CLASSES[n], "bl_parent_id", ""))):
        cls = CLASSES[name]
        cls.bl_options = ({"DEFAULT_CLOSED"} if name in closed else set(OPTIONS[name]) - {"DEFAULT_CLOSED"})
        bpy.utils.register_class(cls)


def sidebar():
    space = area().spaces.active
    space.show_region_ui = True
    bpy.app.timers.register(click_tab, first_interval=0.4)


def click_tab(tries={"count": 0}):  # noqa: B006 - remembers between timers
    """Blender has no API to pick a sidebar tab: click it (needs --enable-event-simulate)."""
    side = region("UI")
    if side.width > 60 and getattr(side, "active_panel_category", "") == "Apex Studio":
        return None  # clicking the open tab again would fold the sidebar
    # distance of the Apex tab under the top of the sidebar, with and without the Item tab
    offset = (250, 204)[tries["count"] % 2]
    tries["count"] += 1
    x, y = side.x + side.width - 14, side.y + side.height - int(offset * bpy.context.preferences.view.ui_scale)
    win = window()
    win.event_simulate("MOUSEMOVE", "NOTHING", x=x, y=y)
    win.event_simulate("LEFTMOUSE", "PRESS", x=x, y=y)
    win.event_simulate("LEFTMOUSE", "RELEASE", x=x, y=y)
    win.event_simulate("MOUSEMOVE", "NOTHING", x=300, y=300)
    return 0.4 if tries["count"] % 6 else None


def scroll(clicks):
    """Roll the wheel over the sidebar to reach the lower buttons."""
    side = region("UI")
    x, y = side.x + side.width // 2, side.y + side.height // 2
    win = window()
    win.event_simulate("MOUSEMOVE", "NOTHING", x=x, y=y)
    for _ in range(clicks):
        win.event_simulate("WHEELDOWNMOUSE", "PRESS", x=x, y=y)
    win.event_simulate("MOUSEMOVE", "NOTHING", x=300, y=300)


def viewport(shading="MATERIAL", overlays=False, camera=False):
    space = area().spaces.active
    space.shading.type = shading
    space.overlay.show_overlays = overlays
    space.show_gizmo = overlays
    space.clip_end = 30000
    space.region_3d.view_perspective = "CAMERA" if camera else "PERSP"


def look(target, distance, direction=(0.8, -1.0, 0.45)):
    r3d = area().spaces.active.region_3d
    r3d.view_perspective = "PERSP"
    r3d.view_location = Vector(target)
    r3d.view_distance = distance
    r3d.view_rotation = Vector(direction).normalized().to_track_quat("Z", "Y")


def car():
    return vscene.vehicle_collections(bpy.context.scene)[0]


def car_point():
    rig = vscene.rig_of(car())
    ev = rig.evaluated_get(bpy.context.evaluated_depsgraph_get())
    return (ev.matrix_world @ ev.pose.bones["CTRL_Master"].matrix).translation


def look_car(distance=7.0, direction=(0.9, -1.0, 0.35)):
    look(car_point() + Vector((0, 0, 0.6)), distance, direction)


# ---- shots -------------------------------------------------------------------

def shot(name):
    def save():
        with bpy.context.temp_override(window=window()):
            bpy.ops.screen.screenshot(filepath=str(OUT / f"{name}.png"))
        if any(a.type == "VIEW_3D" for a in window().screen.areas):
            side = region("UI")
            print(f"SHOT {name} sidebar x={side.x} w={side.width} {getattr(side, 'active_panel_category', '')}")
        else:
            print(f"SHOT {name}")

    return save


def start():
    def preferences():
        a = area()
        a.type = "PREFERENCES"
        bpy.context.preferences.active_section = "ADDONS"

    def expand():
        import addon_utils

        bpy.context.window_manager.addon_search = "Apex"
        addon_utils.modules(refresh=False)
        addon_utils.module_bl_info(addon_utils.addons_fake_modules[ADDON])["show_expanded"] = True
        area("PREFERENCES").tag_redraw()

    def back():
        area("PREFERENCES").type = "VIEW_3D"

    def overview():
        sidebar()
        viewport("SOLID", overlays=True)

    def garage(game, pick):
        def go():
            only("APEX_PT_garage")
            s = bpy.context.scene.apex
            s.game = game
            print("SHOT refresh", game, run(bpy.ops.apex.refresh))
            index = next((i for i, c in enumerate(s.cars) if c.car_id == pick or pick in c.label), 0)
            select_car(index)
            sidebar()

        return go

    return [(preferences, 1), (expand, 1.5), (shot("01_preferences"), 1), (back, 1),
            (overview, 2), (shot("02_overview"), 1),
            (garage("AC", "bmw_m3_e30"), 6), (shot("03_garage_ac"), 1),
            (garage("FH6", "GR Supra"), 8), (shot("04_garage_fh6"), 1)]


def car_group():
    def load():
        s = bpy.context.scene.apex
        for obj in list(bpy.data.objects):
            bpy.data.objects.remove(obj)
        s.game = "AC"
        run(bpy.ops.apex.refresh)
        select_car(next(i for i, c in enumerate(s.cars) if c.car_id == "bmw_m3_e30"))
        run(bpy.ops.apex.import_car)
        only()  # no panel may be drawn before its own picture, or it stays folded
        viewport()
        look_car()

    def panels(*names, setup=None, distance=7.5, direction=(0.9, -1.0, 0.35)):
        def go():
            only(*names)
            if setup:
                setup()
            sidebar()
            look_car(distance, direction)

        return go

    def preset():
        run(bpy.ops.apex.paint_preset, preset="PEARL") if hasattr(bpy.ops.apex, "paint_preset") else None

    def lamps():
        run(bpy.ops.apex.lights_build)
        vscene.rig_of(car())["lights_head"] = 1.0

    def camera():
        bpy.context.scene.apex.camera_preset = "FRONT_ROLLING"
        run(bpy.ops.apex.add_camera)
        viewport(camera=True)

    steps = [(load, 5)]
    for name, go in (("05_paint_shop", panels("APEX_PT_paint")),
                     ("06_style_lab", panels("APEX_PT_style")),
                     ("07_rig", panels("APEX_PT_rig")),
                     ("08_gearbox", panels("APEX_PT_interior", distance=5.0, direction=(1.0, -0.1, 0.8))),
                     ("20_lights", panels("APEX_PT_lights", "APEX_PT_lights_fix", setup=lamps)),
                     ("21_vfx", panels("APEX_PT_vfx")),
                     ("22_sound_lab", panels("APEX_PT_sound", "APEX_PT_audition")),
                     ("27_diagnostics", panels("APEX_PT_diagnostics", setup=lambda: setattr(
                         bpy.context.scene.apex_look, "advanced", True))),
                     ("23_cameras", panels("APEX_PT_cinematic", setup=camera))):
        steps += [(go, 2.5), (shot(name), 1)]
    return steps


def world():
    def browser():
        only("APEX_PT_world", "APEX_PT_world_options")
        run(bpy.ops.apex.world_refresh)
        w = bpy.context.scene.apex_world
        w.track, w.layout = "ks_barcelona", "layout_gp"
        run(bpy.ops.apex.world_models)
        run(bpy.ops.apex.world_estimate)
        sidebar()
        viewport("SOLID", overlays=True)

    def options():
        only("APEX_PT_world", "APEX_PT_world_options")
        sidebar()

    def load():
        w = bpy.context.scene.apex_world
        w.texture_limit = "1024"
        run(bpy.ops.apex.world_import)
        only("APEX_PT_world", "APEX_PT_world_scene")
        sidebar()
        viewport("MATERIAL")
        roads = mod("world_studio.roads")
        grid = roads.spawns(bpy.context)["Grid 1"].matrix_world.translation
        look(grid, 160, (0.5, -0.8, 0.55))

    def road():
        only("APEX_PT_world", "APEX_PT_world_road")
        sidebar()

    def style():
        only("APEX_PT_world", "APEX_PT_world_light")
        w = bpy.context.scene.apex_world
        w.preset = "SUNSET"
        run(bpy.ops.apex.world_light)
        sidebar()
        viewport("RENDERED")

    return [(browser, 5), (shot("12_world_browser"), 1), (options, 2), (lambda: scroll(9), 1),
            (shot("14_import_options"), 1), (lambda: scroll(-0), 0.5),
            (load, 20), (shot("13_imported_track"), 1), (road, 3), (shot("18_ai_line"), 1),
            (style, 10), (shot("15_sky_and_style"), 1),
            (lambda: scroll(9), 3), (shot("15b_lamps_and_style"), 1)]


def driver():
    def scene():
        bpy.context.scene.frame_set(60)
        binding = mod("driver_studio.binding")
        root = next(r for r in binding.bindings(bpy.context.scene) if binding.info(r)["seat"] == "DRIVER")
        bpy.context.scene.apex_driver.character = root["apx_char"]
        only("APEX_PT_driver")  # open before it is ever drawn
        sidebar()
        viewport("MATERIAL")

    def show(*names, distance=4.2, direction=(0.9, -1.0, 0.5), setup=None):
        def go():
            only(*names)
            if setup:
                setup()
            sidebar()
            look_car(distance, direction)

        return go

    def scan():
        run(bpy.ops.apex.char_refresh)

    def cutaway():
        for obj in vscene.objects(car()):
            if obj.type == "MESH" and (obj.get("apx_role") in ("door", "hood") or any(
                    s.material and s.material.get("apx_category") == "glass" for s in obj.material_slots)):
                obj.hide_set(True)

    return [(scene, 4), (show("APEX_PT_driver", setup=scan), 3), (shot("09_driver_studio"), 1),
            (show("APEX_PT_seating", "APEX_PT_driver", setup=cutaway, distance=3.2), 3), (shot("10_seating"), 1),
            (show("APEX_PT_corrections", "APEX_PT_driver", distance=3.0, direction=(1.0, -0.15, 0.32)), 3),
            (shot("11_corrections"), 1),
            (show("APEX_PT_driving", "APEX_PT_driver", distance=3.0), 3), (shot("11b_driving_animation"), 1)]


def motion():
    def scene():
        bpy.context.scene.frame_set(150)
        bpy.context.scene.apex.path.select_set(True)
        only("APEX_PT_path", "APEX_PT_path_options")
        sidebar()
        viewport("MATERIAL", overlays=True)
        look_car(30, (0.2, 0.7, 0.7))

    def road():
        only("APEX_PT_world", "APEX_PT_world_road")
        sidebar()

    def bake():
        only("APEX_PT_path")
        sidebar()
        look_car(14, (0.8, -1.0, 0.5))

    def graph():
        rig = vscene.rig_of(car())
        for obj in bpy.context.view_layer.objects:
            obj.select_set(False)
        rig.select_set(True)
        bpy.context.view_layer.objects.active = rig
        for bone in rig.pose.bones:
            bone.select = bone.name == "CTRL_Master"
        area().spaces.active.show_region_ui = False
        # give the curves room: split the 3D view
        with bpy.context.temp_override(window=window(), area=area(), region=region()):
            bpy.ops.screen.area_split(direction="HORIZONTAL", factor=0.55)
        lower = min((a for a in window().screen.areas if a.type == "VIEW_3D"), key=lambda a: a.y)
        lower.type = "GRAPH_EDITOR"

    def frame_curves():
        graph_area = area("GRAPH_EDITOR")
        inner = next(r for r in graph_area.regions if r.type == "WINDOW")
        with bpy.context.temp_override(window=window(), area=graph_area, region=inner):
            bpy.ops.graph.view_all()

    def dope():
        graph_area = area("GRAPH_EDITOR")
        graph_area.type = "DOPESHEET_EDITOR"
        graph_area.spaces.active.mode = "DOPESHEET"

    def render_settings():
        props = area("PROPERTIES")
        props.spaces.active.context = "RENDER"
        bpy.context.scene.render.engine = "BLENDER_EEVEE"
        viewport("RENDERED", camera=True)

    return [(scene, 6), (shot("16_path_and_events"), 1), (road, 3), (shot("17_road_snap"), 1),
            (bake, 3), (shot("24_bake"), 1), (graph, 3), (frame_curves, 2), (shot("25_manual_edit"), 1),
            (dope, 2), (shot("25b_dope_sheet"), 1), (render_settings, 10), (shot("26_render"), 1)]


STEPS = {"start": start, "car": car_group, "world": world, "driver": driver, "motion": motion}[GROUP]()


def next_step():
    if not STEPS:
        print("SHOT done", flush=True)
        os._exit(0)
    action, delay = STEPS.pop(0)
    try:
        action()
    except Exception:
        traceback.print_exc()
    sys.stdout.flush()
    return delay


bpy.app.timers.register(next_step, first_interval=3.0)
