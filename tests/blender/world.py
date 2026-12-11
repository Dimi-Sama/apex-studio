"""Run: blender -b --factory-startup --python-exit-code 1 --python tests/blender/world.py
World Studio, road driving and vehicle lights with original synthetic fixtures."""
import math
import sys
import tempfile
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import bpy  # noqa: E402
from mathutils import Vector  # noqa: E402

import apex_studio  # noqa: E402
from apex_studio.animation import drive, path_tools, pathplan  # noqa: E402
from apex_studio.core import scene as vscene  # noqa: E402
from apex_studio.importers import builder  # noqa: E402
from apex_studio.rigging import lights  # noqa: E402
from apex_studio.rigging import rig as rigging  # noqa: E402
from apex_studio.style_lab import toon  # noqa: E402
from apex_studio.ui import ops_world  # noqa: E402
from apex_studio.vfx import effects  # noqa: E402
from apex_studio.world_studio import build, lighting, materials, roadline, roads, tracks  # noqa: E402
from tests import driver_fixtures as fixtures  # noqa: E402
from tests import world_fixtures as world  # noqa: E402

results = []
TEMP = Path(tempfile.mkdtemp())
GAME = world.track(TEMP / "ac")


def check(name):
    def wrap(func):
        try:
            func()
            results.append((name, "PASS", ""))
        except Exception:
            results.append((name, "FAIL", traceback.format_exc()))
        return func

    return wrap


def fresh(layout="full", car=False):
    bpy.ops.wm.read_homefile(use_empty=True, use_factory_startup=True)
    scene = bpy.context.scene
    w = scene.apex_world
    ops_world._library.update(root=str(GAME), tracks=tracks.scan(GAME))
    ops_world._indexes.clear()
    ops_world.ac_root = lambda: str(GAME)
    w.track, w.layout = "apx_test_track", layout
    assert bpy.ops.apex.world_import() == {"FINISHED"}
    if not car:
        return scene, w
    col = builder.build(fixtures.cabin_asset(False), bpy.context)
    rig, _ = rigging.build(col, bpy.context)
    return scene, w, col, rig


def body(rig):
    """World matrix of the car (rest orientation: forward -Y, left +X)."""
    ev = rig.evaluated_get(bpy.context.evaluated_depsgraph_get())
    return (ev.matrix_world @ ev.pose.bones["CTRL_Master"].matrix
            @ rig.data.bones["CTRL_Master"].matrix_local.inverted())


def tilt(matrix):
    forward = (matrix.to_3x3() @ Vector((0, -1, 0))).normalized()
    left = (matrix.to_3x3() @ Vector((1, 0, 0))).normalized()
    return math.degrees(math.asin(forward.z)), math.degrees(math.asin(left.z))


def drive_road(scene, col, points=((0, -3, 0), (0, -80, 0), (0, -190, 0))):
    curve = path_tools.new_curve(bpy.context, col, list(points))
    scene.apex.path, scene.apex.start = curve, 1
    hits = roads.road_hits(bpy.context)
    report = roads.snap(bpy.context, curve, hits, roadline.Settings(), start_z=0.0)
    out = path_tools.drive_path(bpy.context, col, curve, 1, pathplan.Settings(cruise=50), ground=hits)
    return curve, report, out


apex_studio.register()


@check("import: categories, materials, spawns, collision hidden")
def _():
    scene, w = fresh()
    names = {o.name.rsplit(".", 1)[0] for o in build.world_objects(scene)}
    assert {"road_visual", "1ROAD_main", "1ROAD_bridge", "tree_01", "streetlamp_A"} <= names, names
    assert "3WALL_right" not in names and "tree_far_lod" not in names and "AC_START_1" not in names
    col = build.root_collection(scene)
    groups = {c["apx_name"]: c for c in col.children}
    assert {"Road", "Terrain", "Vegetation", "Lights", "Collision", "Spawn Points", "Buildings"} <= set(groups)
    assert groups["Collision"].hide_render
    assert {"Grid 1", "Grid 2", "Pit 1"} <= set(roads.spawns(bpy.context))
    road = next(o for o in build.world_objects(scene) if o.name.startswith("road_visual"))
    material = road.data.materials[0]
    assert material["apx_world_class"] == "asphalt" and material.node_tree.nodes["APX_BSDF"].inputs["Base Color"].links
    images = [i for i in bpy.data.images if i.get("apx_world")]
    assert len(images) == 3 and all(i.packed_file for i in images), [(i.name, tuple(i.size)) for i in images]


@check("remove keeps the artist's own objects; reimport replaces")
def _():
    scene, w = fresh()
    mine = bpy.data.objects.new("MyProp", bpy.data.meshes.new("MyProp"))
    folder = next(c for c in build.root_collection(scene).children if c["apx_name"] == "Road")
    folder.objects.link(mine)
    count = len(build.world_objects(scene))
    assert bpy.ops.apex.world_import() == {"FINISHED"}
    assert len(build.world_objects(scene)) == count and "MyProp" in bpy.data.objects
    assert len([c for c in bpy.data.collections if c.name.startswith("Apex World") and "apx_data" in c]) == 1
    assert bpy.ops.apex.world_remove("EXEC_DEFAULT") == {"FINISHED"}
    assert "MyProp" in scene.collection.all_objects and not build.root_collection(scene)
    assert not [m for m in bpy.data.materials if m.get("apx_world")]
    assert not [i for i in bpy.data.images if i.get("apx_world")]
    assert len(bpy.data.objects) == 1


@check("cancelled import leaves nothing")
def _():
    bpy.ops.wm.read_homefile(use_empty=True, use_factory_startup=True)
    ops_world._indexes.clear()
    track = tracks.scan(GAME)[0]
    from apex_studio.world_studio import index

    found = index.build(track.layout("full"))
    options = index.Options()
    chosen, skipped = index.select(found, options)
    steps = build.build(bpy.context, track, track.layout("full"), found, chosen, options, skipped)
    next(steps)
    steps.close()
    build.remove(bpy.context.scene)
    assert not bpy.data.objects and not bpy.data.meshes and not bpy.data.collections


@check("import modes and area really import less")
def _():
    scene, w = fresh()
    everything = len(build.world_objects(scene))
    w.mode = "ROAD"
    bpy.ops.apex.world_import()
    assert {o["apx_category"] for o in build.world_objects(scene) if o.type == "MESH"} == {"Road", "Collision"}
    w.mode, w.area, w.area_radius = "FULL", "START", 45.0
    bpy.ops.apex.world_import()
    assert len(build.world_objects(scene)) < everything
    assert not any(o.name.startswith("building_far") for o in build.world_objects(scene))
    w.area = "OFF"
    assert bpy.ops.apex.world_estimate() == {"FINISHED"} and "objects" in w.status


@check("road snap: climb, banking, bridge above, undo")
def _():
    scene, w, col, rig = fresh(car=True)
    curve, report, out = drive_road(scene, col)
    assert report["missed"] == 0, report
    seen = []
    for frame in range(1, out["end"] + 1, 3):
        scene.frame_set(frame)
        matrix = body(rig)
        at = -matrix.translation.y
        assert abs(matrix.translation.z - world.height(at)) < 0.15, (at, matrix.translation.z)
        pitch, roll = tilt(matrix)
        seen.append((at, pitch, roll))
    climb = [p for s, p, _r in seen if 48 < s < 72]
    assert climb and all(abs(p - math.degrees(math.atan(0.1))) < 1.0 for p in climb), climb
    banked = [r for s, _p, r in seen if 142 < s < 160]
    assert banked and all(abs(r - math.degrees(world.BANK)) < 1.0 for r in banked), banked
    assert max(abs(r) for s, _p, r in seen if s < 110) < 0.5  # no spurious roll
    steps = [abs(b[2] - a[2]) for a, b in zip(seen, seen[1:])]
    assert max(steps) < 4.0, max(steps)  # no jerks
    assert bpy.ops.apex.road_unsnap() == {"FINISHED"}
    assert all(abs(p.co.z) < 1e-5 for p in curve.data.splines[0].bezier_points)


@check("rebuilding the rig keeps the car on its path")
def _():
    scene, w, col, rig = fresh(car=True)
    drive_road(scene, col)
    scene.frame_set(90)
    before = body(rig).translation.copy()
    assert bpy.ops.apex.rig() == {"FINISHED"}
    rig = vscene.rig_of(col)
    scene.frame_set(90)
    assert before.length > 20 and (body(rig).translation - before).length < 0.01, (before, body(rig).translation)


@check("wheels: rolled distance follows the slope, flat is unchanged")
def _():
    flat = [0.0, 1.0, 2.0]
    samples = [(0, 0, 0), (0, -1, 0), (0, -2, 0)]
    assert drive._along_slope(flat, [0, 0, 0], samples) == flat
    assert abs(drive._along_slope(flat, [0, 0.5, 1.0], samples)[-1] - 2 * math.hypot(1, 0.5)) < 1e-9


@check("place car on a spawn point and on a banked road")
def _():
    scene, w, col, rig = fresh(car=True)
    w.spawn = "Pit 1"
    assert bpy.ops.apex.world_place_car(at_cursor=False) == {"FINISHED"}
    spot = body(rig).translation
    assert (spot - Vector((3.0, -12.0, 0.0))).length < 0.05, spot
    roads.place_on_road(bpy.context, col, (0, -150, 3.9), (0, -1, 0))
    matrix = body(rig)
    pitch, roll = tilt(matrix)
    assert abs(matrix.translation.z - 4.0) < 0.05 and abs(roll - 8.0) < 0.5 and abs(pitch) < 0.5, (pitch, roll)


@check("moving the world keeps spawns and road together")
def _():
    scene, w, col, rig = fresh(car=True)
    build.root_object(scene).location = (100.0, 0.0, 10.0)
    w.spawn = "Grid 1"
    bpy.ops.apex.world_place_car(at_cursor=False)
    assert (body(rig).translation - Vector((100.0, -6.0, 10.0))).length < 0.05, body(rig).translation


@check("AI line: portion, reverse, editable, follows the road")
def _():
    scene, w, col, rig = fresh(car=True)
    w.ai_start, w.ai_end = 20.0, 80.0
    assert bpy.ops.apex.world_import_ai(line="fast_lane.ai") == {"FINISHED"}
    curve = scene.apex.path
    points = [p.co for p in curve.data.splines[0].bezier_points]
    assert abs(path_tools.length_of(curve) - 120) < 4 and len(points) < 40
    assert -points[0].y < -points[-1].y and abs(-points[0].y - 40) < 3
    assert abs(body(rig).translation.y - points[0].y) < 0.1  # car moved to the start of the line
    w.ai_reverse = True
    bpy.ops.apex.world_import_ai(line="fast_lane.ai")
    points = [p.co for p in scene.apex.path.data.splines[0].bezier_points]
    assert -points[0].y > -points[-1].y


@check("smoke and skid marks stay on a climbing road")
def _():
    scene, w, col, rig = fresh(car=True)
    drive_road(scene, col, ((0, -30, 0), (0, -80, 0)))
    scene.apex.end = scene.frame_end = 60
    rig["smoke"] = 1.0
    assert effects.build_particles(bpy.context, col, 1, 60, kind="SMOKE", skid_marks=True) > 20
    skids = [o for o in col.all_objects if o.get("apx_vfx") == "skid"]
    assert skids
    for obj in skids:
        for vertex in obj.data.vertices:
            p = obj.matrix_world @ vertex.co
            assert -0.02 < p.z - world.height(-p.y) < 0.15, (p.y, p.z)
    smoke = next(o for o in col.all_objects if o.get("apx_vfx") == "particles")
    floors = [d.value for d in smoke.data.attributes["apx_floor"].data]
    assert max(floors) > 2.0 and min(floors) >= -0.1


@check("vehicle lights: follow brake and reverse, keys win, popups optional")
def _():
    scene, w, col, rig = fresh(car=True)
    report = lights.build(bpy.context, col)
    found = {o["apx_light_key"]: o for o in lights.objects(col)}
    assert {"head_L_front", "head_R_front", "rear_L_rear", "rear_R_rear"} <= set(found), set(found)

    def energy(key):
        rig.update_tag()
        scene.frame_set(scene.frame_current)
        ev = found[key].evaluated_get(bpy.context.evaluated_depsgraph_get())
        return ev.data.energy

    assert energy("head_L_front") == 0 and energy("rear_L_rear") == 0
    rig["lights_head"] = 1.0
    assert energy("head_L_front") > 500 and 1 < energy("rear_L_rear") < 8, report
    rig["brake"], rig["override_brake"] = 1.0, 1.0
    assert energy("rear_L_rear") > 15
    rig["lights_auto_brake"] = 0.0
    assert energy("rear_L_rear") < 8  # the artist turned the automation off
    rig["lights_brake"] = 1.0
    assert energy("rear_L_rear") > 15  # and can still key it by hand
    forward = -(found["head_L_front"].matrix_world.to_3x3() @ Vector((0, 0, 1)))
    assert forward.y < -0.95 and forward.z < 0, forward
    assert bpy.ops.apex.light_key(channel="lights_hazard") == {"FINISHED"} and rig["lights_hazard"] == 1.0
    assert all(f for f in (rig.animation_data.action,))


@check("light corrections are remembered per car and can be reset")
def _():
    scene, w, col, rig = fresh(car=True)
    lights.forget_corrections(col)
    lights.build(bpy.context, col)
    lamp = next(o for o in lights.objects(col) if o["apx_light_key"] == "head_L_front")
    base = lamp.location.copy()
    lamp.location.z += 0.2
    lamp["apx_power"] = 1234.0
    assert lights.save_corrections(col) == 1
    lights.build(bpy.context, col)
    lamp = next(o for o in lights.objects(col) if o["apx_light_key"] == "head_L_front")
    assert abs(lamp.location.z - base.z - 0.2) < 1e-4 and lamp["apx_power"] == 1234.0
    assert bpy.ops.apex.lights_reset() == {"FINISHED"}
    lamp = next(o for o in lights.objects(col) if o["apx_light_key"] == "head_L_front")
    assert (lamp.location - base).length < 1e-5 and lamp["apx_power"] == 3000.0
    assert bpy.ops.apex.lights_remove() == {"FINISHED"} and not lights.objects(col)


@check("sky presets, wet road, lamps; removal restores the scene")
def _():
    scene, w = fresh()
    before = bpy.data.worlds.new("Mine")
    scene.world = before
    for name in lighting.PRESETS:
        w.preset = name
        assert bpy.ops.apex.world_light() == {"FINISHED"}
    wet = [n.outputs[0].default_value for m in materials.world_materials() for n in materials._values(m, "APX_Wet")]
    assert wet and max(wet) == 1.0  # the last preset is Night Rain
    assert len([o for o in scene.collection.all_objects if o.get("apx_sun")]) == 1
    w.lamp_radius, w.lamp_limit = 500.0, 1
    assert bpy.ops.apex.world_lamps(where="MESHES") == {"FINISHED"}
    assert len([o for o in scene.collection.all_objects if o.get("apx_lamp")]) == 1
    assert bpy.ops.apex.world_light_remove() == {"FINISHED"}
    assert scene.world == before and not [o for o in scene.collection.all_objects if o.type == "LIGHT"]


@check("style the environment and restore it; characters untouched")
def _():
    scene, w, col, rig = fresh(car=True)
    skin = bpy.data.materials.new("Skin")
    person = bpy.data.objects.new("Person", bpy.data.meshes.new("Person"))
    person.data.materials.append(skin)
    scene.collection.objects.link(person)
    meshes = [o for o in build.world_objects(scene) if o.type == "MESH" and o["apx_category"] != "Collision"]
    originals = [o.material_slots[0].material for o in meshes]
    car_before = [s.material for o in vscene.objects(col) for s in o.material_slots]
    for style in ("ANIME", "MANGA", "RETRO"):
        w.style, w.style_target = style, "ENVIRONMENT"
        assert bpy.ops.apex.world_style() == {"FINISHED"}
        assert all(o.material_slots[0].material.get("apx_original") for o in meshes)
        assert [s.material for o in vscene.objects(col) for s in o.material_slots] == car_before
    w.style, w.style_target = "ANIME", "BOTH"
    bpy.ops.apex.world_style()
    assert person.material_slots[0].material == skin
    w.style = "REALISTIC"
    bpy.ops.apex.world_style()
    assert [o.material_slots[0].material for o in meshes] == originals
    w.style = "NIGHT_CINEMATIC"
    assert bpy.ops.apex.world_style() == {"FINISHED"}
    assert scene["apx_light_preset"] == "NIGHT"


@check("toon style follows the scene lights: sky preset and a lamp")
def _():
    bpy.ops.wm.read_homefile(use_empty=True, use_factory_startup=True)
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_EEVEE"
    bpy.ops.mesh.primitive_plane_add(size=40)
    plane = bpy.context.object
    material = bpy.data.materials.new("ground")
    material.use_nodes = True
    plane.data.materials.append(material)
    camera = bpy.data.objects.new("camera", bpy.data.cameras.new("camera"))
    scene.collection.objects.link(camera)
    camera.location, camera.data.type, camera.data.ortho_scale = (0, 0, 10), "ORTHO", 1.0
    scene.camera = camera
    scene.render.resolution_x = scene.render.resolution_y = 16
    scene.view_settings.view_transform = "Standard"

    def brightness():
        scene.render.filepath = str(TEMP / "toon.png")
        bpy.ops.render.render(write_still=True)
        image = bpy.data.images.load(scene.render.filepath, check_existing=False)
        pixels = image.pixels[:]
        bpy.data.images.remove(image)
        return sum(pixels[0::4]) / (len(pixels) / 4)

    toon.convert([plane], "ANIME", "AUTO", scene)
    assert plane.material_slots[0].material["apx_style"] == "ANIME:EEVEE"
    lighting.apply(scene, "DAYLIGHT")
    day = brightness()
    lighting.apply(scene, "NIGHT")
    night = brightness()
    lighting._add_lamp(scene, Vector((0, 0, 3)), 900.0, (1.0, 0.8, 0.5))
    lamp = brightness()
    assert night < day * 0.5, (day, night)
    assert lamp > night * 1.5, (night, lamp)
    toon.convert([plane], "ANIME", "UNIVERSAL", scene)
    lighting.apply(scene, "DAYLIGHT")
    day = brightness()
    lighting.apply(scene, "NIGHT")
    assert brightness() < day * 0.75, "the preset tints the light-independent mode"


@check("only real cut-outs pay for detailed shadows, and not at night")
def _():
    scene, w = fresh()
    found = materials.world_materials()
    cutouts = [m for m in found if m.get("apx_cutout")]
    assert cutouts and all(m.use_transparent_shadow for m in cutouts), [m.name for m in found]
    assert not any(m.use_transparent_shadow for m in found if not m.get("apx_cutout"))
    lighting.apply(scene, "NIGHT")
    assert not any(m.use_transparent_shadow for m in cutouts)
    lighting.apply(scene, "DAYLIGHT")
    assert all(m.use_transparent_shadow for m in cutouts)
    w.style, w.style_target = "ANIME", "ENVIRONMENT"
    assert bpy.ops.apex.world_style() == {"FINISHED"}
    styled = [s.material for o in build.world_objects(scene) if o.type == "MESH" for s in o.material_slots
              if s.material and s.material.get("apx_original")]
    assert styled and all(m.use_transparent_shadow == bool(m.get("apx_cutout")) for m in styled)


@check("bake everything on the road; save and reopen")
def _():
    scene, w, col, rig = fresh(car=True)
    curve, _report, _out = drive_road(scene, col)
    lights.build(bpy.context, col)
    p = scene.apex_path
    p.do_audio, p.do_driver = False, False
    assert bpy.ops.apex.bake_everything() == {"FINISHED"}, p.report
    scene.frame_set(scene.frame_end)
    end = body(rig).translation.copy()
    assert end.z > 3.5, end  # drove up the hill
    path = str(TEMP / "world.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path)
    bpy.ops.wm.open_mainfile(filepath=path)
    scene = bpy.context.scene
    col = vscene.vehicle_collections(scene)[0]
    scene.frame_set(scene.frame_end)
    assert (body(vscene.rig_of(col)).translation - end).length < 0.01
    assert build.root_collection(scene) and build.road_objects(scene) and lights.objects(col)
    assert roads.road_hits(bpy.context)(0.0, -100.0)


@check("track browser: search, favorites, thumbnail, models, protected")
def _():
    scene, w = fresh()
    w.search = "hill"
    assert ops_world._track_items(w, bpy.context)[0][0] == "apx_test_track"
    w.search = "zzz"
    assert ops_world._track_items(w, bpy.context)[0][0] == "NONE"
    w.search = ""
    w.track = "apx_test_track"
    assert bpy.ops.apex.world_favorite() == {"FINISHED"} and "apx_test_track" in ops_world.favorites()
    bpy.ops.apex.world_favorite()
    assert bpy.ops.apex.world_thumbnail() == {"FINISHED"}
    bpy.ops.apex.world_models()
    assert [m.name for m in w.models] == ["main.kn5", "overhead.kn5"]
    w.models[1].use = False
    bpy.ops.apex.world_import()
    assert not any(o.name.startswith("tunnel_roof") for o in build.world_objects(scene))
    locked = world.track(TEMP / "locked", "apx_locked", protected=True)
    ops_world._library.update(root=str(locked), tracks=tracks.scan(locked))
    ops_world.ac_root = lambda: str(locked)
    w.track, w.layout = "apx_locked", "short"
    try:
        result = bpy.ops.apex.world_import()
    except RuntimeError as exc:
        assert "protected" in str(exc)
    else:
        assert result == {"CANCELLED"}


@check("disable and enable again")
def _():
    apex_studio.unregister()
    assert not hasattr(bpy.types.Scene, "apex_world")
    apex_studio.register()
    assert hasattr(bpy.types.Scene, "apex_world")


for name, status, detail in results:
    print(f"{status} {name}")
    if detail:
        print(detail)
failed = [r for r in results if r[1] == "FAIL"]
print(f"WORLD STUDIO: {len(results) - len(failed)}/{len(results)} passed")
sys.exit(1 if failed else 0)
