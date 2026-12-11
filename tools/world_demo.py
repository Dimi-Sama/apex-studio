"""Local validation scenes of World Studio with your own games and characters.

    blender -b --factory-startup --disable-autoexec --python-exit-code 1 \
        --python tools/world_demo.py -- OUT CHARACTER_DIR TEXTURE_ROOT SCENE [...] [--still]

SCENE: A import, B mountain road, C AI line, D night, E brake and reverse,
F anime, H whole workflow. The results hold game assets: keep them to yourself.
"""
import json
import resource
import sys
import time
from pathlib import Path

import bpy
from mathutils import Vector

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import apex_studio  # noqa: E402
from apex_studio.animation import keys, path_tools  # noqa: E402
from apex_studio.cinematics import cameras  # noqa: E402
from apex_studio.core import scene as vscene  # noqa: E402
from apex_studio.driver_studio import binding, character  # noqa: E402
from apex_studio.importers import builder  # noqa: E402
from apex_studio.importers.assetto_corsa import importer as ac  # noqa: E402
from apex_studio.rigging import lights  # noqa: E402
from apex_studio.rigging import rig as rigging  # noqa: E402
from apex_studio.world_studio import build, roads  # noqa: E402
from tests.bl_common import AC_CARS  # noqa: E402

args = [a for a in sys.argv[sys.argv.index("--") + 1:] if a != "--still"]
STILL = "--still" in sys.argv
OUT, CHARS, TEX = (Path(a).resolve() for a in args[:3])
WANTED = args[3:]
OUT.mkdir(parents=True, exist_ok=True)
apex_studio.register()
REPORT = {}


def new_world(track, layout="", **options):
    bpy.ops.wm.read_homefile(use_empty=True, use_factory_startup=True)
    scene = bpy.context.scene
    scene.render.fps = 24
    bpy.ops.apex.world_refresh()
    w = scene.apex_world
    w.track = track
    w.layout = layout or "_"
    w.texture_limit = "1024"
    for name, value in options.items():
        setattr(w, name, value)
    started = time.perf_counter()
    assert bpy.ops.apex.world_import() == {"FINISHED"}, w.status
    report = build.data_of(scene)["report"]
    report["wall_seconds"] = round(time.perf_counter() - started, 1)
    return scene, w, report


def add_car(car):
    col = builder.build(ac.load(AC_CARS / car), bpy.context)
    rigging.build(col, bpy.context)
    bpy.context.scene.apex.active_vehicle = col["apx_id"]
    return col, vscene.rig_of(col)


def person(name):
    entry = next(e for e in character.catalogue(CHARS) if name.lower() in e["name"].lower())
    folder = next((f for f in TEX.iterdir() if any(w in f.name.lower() for w in name.lower().split())), TEX)
    arm, _ = character.import_character(bpy.context, entry["path"], str(folder))
    for mesh in character.meshes_of(arm):
        if "weapon" in mesh.name.lower():
            mesh.hide_render = True
            mesh.hide_set(True)
    return arm


def seat(col, name, where="DRIVER", **options):
    return binding.assign(bpy.context, col, person(name), where, options or None)


def line(percent_from, percent_to, **options):
    w = bpy.context.scene.apex_world
    w.ai_start, w.ai_end = percent_from, percent_to
    for name, value in options.items():
        setattr(w, name, value)
    assert bpy.ops.apex.world_import_ai(line="fast_lane.ai") == {"FINISHED"}
    return bpy.context.scene.apex.path


def bake(cruise, events=(), vfx=False, driver=False):
    scene = bpy.context.scene
    p = scene.apex_path
    p.cruise, p.do_vfx, p.do_driver, p.do_audio = cruise, vfx, driver, False
    for kind, at, values in events:
        bpy.ops.apex.path_event_add(kind=kind, at=at, **values)
    assert bpy.ops.apex.bake_everything() == {"FINISHED"}, p.report
    bpy.data.collections[path_tools.MARKERS].hide_viewport = True
    return p.report


def road_error(rig, end, step=8):
    """Largest distance between the car's reference point and the road under it."""
    scene = bpy.context.scene
    hits, worst, off = roads.road_hits(bpy.context), 0.0, 0
    for frame in range(1, end, step):
        scene.frame_set(frame)
        p = (rig.matrix_world @ rig.pose.bones["CTRL_Master"].matrix).translation
        found = [abs(z - p.z) for z, _u in hits(p.x, p.y) if abs(z - p.z) < 2.0]
        if found:
            worst = max(worst, min(found))
        else:
            off += 1
    return {"max_height_error_m": round(worst, 3), "frames_off_road": off}


def camera(col, preset, offset=None, lens=None):
    cam = cameras.create(bpy.context, col, preset)
    if offset:
        cam.location = offset
    if lens:
        cam.data.lens = lens
    cam.data.dof.use_dof = False
    cam.data.clip_end = 30000.0
    return cam


def sky(preset, **options):
    w = bpy.context.scene.apex_world
    w.preset = preset
    for name, value in options.items():
        setattr(w, name, value)
    assert bpy.ops.apex.world_light() == {"FINISHED"}


def render(name, start, end, size=(960, 540), samples=16, stills=()):
    scene = bpy.context.scene
    scene.frame_start, scene.frame_end = 1, max(end, 2)
    scene.render.resolution_x, scene.render.resolution_y = size
    scene.render.engine = "BLENDER_EEVEE"
    scene.eevee.taa_render_samples = samples
    scene.eevee.use_shadows = True
    bpy.ops.wm.save_as_mainfile(filepath=str(OUT / f"{name}.blend"), compress=True)
    image = scene.render.image_settings
    for index, frame in enumerate(stills or (start, (start + end) // 2, end)):
        scene.frame_set(frame)
        scene.render.filepath = str(OUT / f"{name}_{index}.png")
        bpy.ops.render.render(write_still=True)
    if STILL:
        return None
    image.media_type = "VIDEO"
    f = scene.render.ffmpeg
    f.format, f.codec, f.constant_rate_factor = "MPEG4", "H264", "MEDIUM"
    scene.frame_start, scene.frame_end = start, end
    scene.render.filepath = str(OUT / f"{name}.mp4")
    started = time.perf_counter()
    bpy.ops.render.render(animation=True)
    seconds = time.perf_counter() - started
    image.media_type = "IMAGE"
    scene.frame_start = 1
    return round(seconds / (end - start + 1), 3)


def scene_a():
    """Track import with its collections, seen from the air."""
    scene, _w, report = new_world("ks_barcelona", "layout_gp")
    sky("DAYLIGHT")
    grid = roads.spawns(bpy.context)["Grid 1"].matrix_world.translation.copy()
    aim = bpy.data.objects.new("aim", None)
    scene.collection.objects.link(aim)
    aim.location = grid
    data = bpy.data.cameras.new("air")
    data.clip_end, data.lens = 30000.0, 30
    cam = bpy.data.objects.new("air", data)
    scene.collection.objects.link(cam)
    scene.camera = cam
    for frame, offset in ((1, (160, -180, 120)), (120, (-60, -220, 70))):
        cam.location = grid + Vector(offset)
        cam.keyframe_insert("location", frame=frame)
    track = cam.constraints.new("TRACK_TO")
    track.target, track.track_axis, track.up_axis = aim, "TRACK_NEGATIVE_Z", "UP_Y"
    return {"import": report, "seconds_per_frame": render("A_track_import", 1, 120)}


def scene_b():
    """A mountain road: climbs and bends followed with the AI line."""
    _scene, _w, report = new_world("trento-bondone")
    col, rig = add_car("ks_toyota_gt86")
    sky("DAYLIGHT")
    curve = line(2.0, 5.0)
    bake(75)
    end = bpy.context.scene.apex.end
    camera(col, "CHASE", offset=(0.0, 8.5, 2.8))
    heights = [p.co.z for p in curve.data.splines[0].bezier_points]
    return {"import": report, "climb_m": round(max(heights) - min(heights), 1), "road": road_error(rig, end),
            "frames": end, "seconds_per_frame": render("B_road_following", 40, min(end, 220))}


def scene_c():
    """The AI racing line driven with Driving Studio events."""
    _scene, _w, report = new_world("imola")
    col, rig = add_car("ks_porsche_911_gt3_cup_2017")
    sky("SUNSET")
    line(0.0, 9.0)
    text = bake(130, events=(("BRAKE", 55, {"end": 68, "speed": 60}), ("SPEED", 80, {"speed": 140}),
                             ("DRIFT", 68, {"end": 82, "angle": 22, "smoke": True})), vfx=True)
    end = bpy.context.scene.apex.end
    camera(col, "FRONT_ROLLING", offset=(3.2, -7.5, 1.6), lens=45)
    return {"import": report, "bake": text, "road": road_error(rig, end), "frames": end,
            "seconds_per_frame": render("C_ai_racing_line", end // 2, min(end, end // 2 + 160))}


def scene_d():
    """Night driving with headlights that really light the road."""
    _scene, w, report = new_world("ks_black_cat_county", "layout_long")
    col, rig = add_car("ks_mazda_miata")
    lights.build(bpy.context, col)
    sky("NIGHT")
    line(2.0, 8.0)
    rig["lights_head"] = 1.0
    bake(65)
    end = bpy.context.scene.apex.end
    camera(col, "CHASE", offset=(0.9, 7.5, 2.4), lens=32)
    return {"import": report, "lights": len(lights.objects(col)), "road": road_error(rig, end),
            "seconds_per_frame": render("D_night_driving", 20, min(end, 190))}


def scene_e():
    """Braking to a stop, then reversing: stop and reverse lamps."""
    scene, _w, report = new_world("ks_vallelunga", "club_circuit")
    col, rig = add_car("bmw_m3_e30")
    lights.build(bpy.context, col)
    sky("SUNSET", ambient=0.5)
    line(0.0, 6.0)
    rig["lights_head"] = 1.0
    bake(55, events=(("BRAKE", 60, {"end": 90, "speed": 5}), ("STOP", 98, {"hold": 1.0, "resume": False})))
    end = scene.apex.end
    # reverse: hand keys on top of the finished path, as an animator would
    constraint = rig.pose.bones["CTRL_Master"].constraints["APX_Path"]
    path = keys.bone_path("CTRL_Master", 'constraints["APX_Path"].offset_factor')
    scene.frame_set(end)
    at = constraint.offset_factor
    last = end + 72
    for frame in range(end + 12, last + 1):
        t = (frame - end - 12) / 60
        constraint.offset_factor = at - 0.06 * t * t * (3 - 2 * t)
        rig.keyframe_insert(path, frame=frame)
    for frame, gear in ((1, 1), (end + 8, -1)):
        scene.frame_set(frame)
        bpy.ops.apex.select_gear(gear=gear)
    scene.apex.end = scene.frame_end = last
    camera(col, "REAR_ROLLING", offset=(-2.0, 6.0, 1.5), lens=45)
    found = {o["apx_light_key"]: o for o in lights.objects(col)}
    seen = {}
    hardest = max(range(1, end, 6), key=lambda f: (scene.frame_set(f), rig.evaluated_get(
        bpy.context.evaluated_depsgraph_get())["brake_res"])[1])
    for label, frame in (("braking", hardest), ("reversing", end + 40)):
        scene.frame_set(frame)
        graph = bpy.context.evaluated_depsgraph_get()
        seen[label] = {k: round(o.evaluated_get(graph).data.energy, 1) for k, o in found.items()
                       if k.startswith(("rear", "reverse"))}
    return {"import": report, "energies_w": seen,
            "seconds_per_frame": render("E_braking_reverse", max(1, end - 100), last,
                                        stills=(hardest, end + 40))}


def scene_f():
    """A stylised environment with a car and its driver."""
    scene, w, report = new_world("ks_barcelona", "layout_gp")
    col, rig = add_car("ks_toyota_ae86_drift")
    seat(col, "Kafka")
    sky("DAYLIGHT")
    line(1.0, 5.0)
    bake(45, driver=True)
    w.style, w.style_target, w.style_outline = "ANIME", "BOTH", False
    assert bpy.ops.apex.world_style() == {"FINISHED"}
    end = scene.apex.end
    camera(col, "FRONT_ROLLING", offset=(2.6, -5.0, 1.3), lens=50)
    return {"import": report, "road": road_error(rig, end),
            "seconds_per_frame": render("F_anime", 30, min(end, 150))}


def scene_h():
    """Map, car, driver and passenger, path, road snap, bake, camera, render."""
    scene, w, report = new_world("trento-bondone")
    col, rig = add_car("bmw_m3_e30")
    seat(col, "Lynae")
    seat(col, "Lucia", "PASSENGER", recline=18.0, hands="LAP", gaze_in=40.0)
    lights.build(bpy.context, col)
    # a hand-drawn path (flat, from above), then Road Snap
    source = line(8.0, 11.0)
    points = [p.co.copy() for p in source.data.splines[0].bezier_points]
    drawn = path_tools.new_curve(bpy.context, col, [(p.x, p.y, points[0].z) for p in points])
    bpy.data.objects.remove(source)
    scene.apex.path = drawn
    roads.place_on_road(bpy.context, col, points[0], points[1] - points[0])
    assert bpy.ops.apex.road_snap() == {"FINISHED"}
    sky("SUNSET", ambient=0.8)
    rig["lights_head"] = 1.0
    text = bake(60, events=(("BRAKE", 45, {"end": 55, "speed": 30}), ("SPEED", 70, {"speed": 70}),
                            ("DRIFT", 72, {"end": 85, "angle": 18, "smoke": True})), vfx=True, driver=True)
    end = scene.apex.end
    camera(col, "FRONT_ROLLING", offset=(2.2, -6.0, 1.7), lens=45)
    return {"import": report, "bake": text, "road": road_error(rig, end), "frames": end,
            "seconds_per_frame": render("H_complete_workflow", 30, min(end, 220))}


def estimate(track, layout="", **options):
    bpy.ops.wm.read_homefile(use_empty=True, use_factory_startup=True)
    bpy.ops.apex.world_refresh()
    w = bpy.context.scene.apex_world
    w.track, w.layout = track, layout or "_"
    for name, value in options.items():
        setattr(w, name, value)
    started = time.perf_counter()
    bpy.ops.apex.world_estimate()
    return {"estimate": w.status.split("\n"), "seconds": round(time.perf_counter() - started, 1)}


def large(track, **options):
    """One import of a large map; run each variant in its own process for its peak RAM."""
    def run():
        scene, w, report = new_world(track, **options)
        sky("DAYLIGHT")
        spawns = roads.spawns(bpy.context)
        if options.get("area") == "CURSOR":
            spot = Vector()
        elif spawns:
            spot = next(iter(spawns.values())).matrix_world.translation.copy()
        else:  # no marker in this layout: look at a piece of road
            pieces = build.road_objects(scene)
            piece = pieces[len(pieces) // 2]
            spot = sum((piece.matrix_world @ Vector(c) for c in piece.bound_box), Vector()) / 8
        data = bpy.data.cameras.new("air")
        data.clip_end, data.lens = 30000.0, 28
        cam = bpy.data.objects.new("air", data)
        scene.collection.objects.link(cam)
        cam.location = spot + Vector((120, -160, 110))
        cam.rotation_euler = Vector((120, -160, 110)).to_track_quat("Z", "Y").to_euler()
        scene.camera = cam
        scene.render.engine = "BLENDER_EEVEE"
        scene.eevee.taa_render_samples = 8
        scene.render.resolution_x, scene.render.resolution_y = 960, 540
        name = f"G_{track}_{key}".replace(" ", "_")
        scene.render.filepath = str(OUT / f"{name}.png")
        started = time.perf_counter()
        bpy.ops.render.render(write_still=True)
        report["first_render_seconds"] = round(time.perf_counter() - started, 1)
        path = OUT / f"{name}.blend"
        started = time.perf_counter()
        bpy.ops.wm.save_as_mainfile(filepath=str(path), compress=True)
        report["save_seconds"] = round(time.perf_counter() - started, 1)
        report["blend_mb"] = round(path.stat().st_size / 2 ** 20)
        path.unlink()
        return {"import": report, "summary": {k: report[k] for k in
                ("objects", "triangles", "textures", "texture_mb", "seconds", "wall_seconds",
                 "first_render_seconds", "save_seconds", "blend_mb")}}

    return run


def tunnels():
    """Stacked expressway with tunnels: does the car stay on its own level?"""
    scene, _w, report = new_world("c1-midnight_v13", "c1_in", texture_limit="1024")
    col, rig = add_car("ks_toyota_supra_mkiv")
    lights.build(bpy.context, col)
    sky("NIGHT")
    w = scene.apex_world
    lines = roads.spawns(bpy.context)
    curve = line(0.0, 100.0)
    rig["lights_head"] = 1.0
    bake(110)
    end = scene.apex.end
    heights = [p.co.z for p in curve.data.splines[0].bezier_points]
    error = road_error(rig, end, step=12)
    scene.frame_set(end // 3)
    w.lamp_radius, w.lamp_limit = 150.0, 24
    bpy.ops.apex.world_lamps(where="PATH")
    camera(col, "CHASE", offset=(0.6, 7.0, 2.0), lens=30)
    return {"import": report, "spawns": len(lines), "height_range_m": round(max(heights) - min(heights), 1),
            "road": error, "frames": end,
            "seconds_per_frame": render("T_tunnels", end // 3 - 40, end // 3 + 80, stills=(end // 3,))}


SCENES = {"T": tunnels,
          "G1": lambda: estimate("GTA V_ByGK"),
          "G2": large("GTA V_ByGK", area="CURSOR", area_radius=700.0, texture_limit="512"),
          "G3": large("la_canyons", layout="angeles_crest_east", texture_limit="0"),
          "G4": large("la_canyons", layout="angeles_crest_east", mode="ROAD", texture_limit="512"),
          "G7": large("GTA V_ByGK", area="CURSOR", area_radius=300.0, texture_limit="512"),
          "G5": large("ks_nordschleife", layout="nordschleife", texture_limit="1024"),
          "G6": large("ks_nordschleife", layout="nordschleife", area="START", area_radius=500.0,
                      texture_limit="512"),
          "A": scene_a, "B": scene_b, "C": scene_c, "D": scene_d, "E": scene_e, "F": scene_f, "H": scene_h}
for key in WANTED:
    began = time.perf_counter()
    try:
        REPORT[key] = SCENES[key]()
        REPORT[key]["total_seconds"] = round(time.perf_counter() - began, 1)
    except Exception as exc:
        import traceback

        traceback.print_exc()
        REPORT[key] = {"error": f"{type(exc).__name__}: {exc}"}
    REPORT[key]["peak_ram_mb"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024
    (OUT / f"report_{key}.json").write_text(json.dumps(REPORT[key], indent=1, default=str))
    brief = {k: v for k, v in REPORT[key].items() if k != "import"}
    print("DEMO", key, json.dumps(brief, default=str)[:900])
print("DEMO done")
assert not any("error" in r for r in REPORT.values())
