"""Visual checks with real cars. Renders show game content: keep them out of git.

blender -b --factory-startup --python-exit-code 1 --python tests/blender/visual.py -- OUTDIR [names...]
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import bpy  # noqa: E402
from mathutils import Vector  # noqa: E402

import apex_studio  # noqa: E402
from apex_studio.animation import drive, presets  # noqa: E402
from apex_studio.cinematics import cameras  # noqa: E402
from apex_studio.core import scene as vscene  # noqa: E402
from apex_studio.core import steam  # noqa: E402
from apex_studio.importers import builder  # noqa: E402
from apex_studio.importers.assetto_corsa import importer as ac  # noqa: E402
from apex_studio.importers.forza_horizon_6 import importer as fh  # noqa: E402
from apex_studio.rigging import rig as rigging  # noqa: E402
from apex_studio.style_lab import apply as style  # noqa: E402
from apex_studio.vfx import effects  # noqa: E402

args = sys.argv[sys.argv.index("--") + 1:]
OUT, ONLY = Path(args[0]), set(args[1:])
OUT.mkdir(parents=True, exist_ok=True)
apex_studio.register()
bpy.ops.wm.read_homefile(use_empty=True, use_factory_startup=True)
scene = bpy.context.scene
scene.render.engine = "BLENDER_EEVEE"
scene.render.resolution_x, scene.render.resolution_y = 960, 540
scene.eevee.taa_render_samples = 32
LIBS = ["/mnt/games-ssd/SteamLibrary"]
miata = builder.build(ac.load(Path(steam.detect("AC", LIBS).cars_dir) / "ks_mazda_miata"), bpy.context)
supra = builder.build(fh.load(Path(steam.detect("FH6", LIBS).cars_dir).parent, "TOY_34_SupraMkIV_95"), bpy.context)
for col in (miata, supra):
    rigging.build(col, bpy.context)
cameras.studio(bpy.context)
camera = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
scene.collection.objects.link(camera)


def only(*cols):
    for col in (miata, supra):
        for obj in list(col.all_objects):
            if obj.type in ("MESH", "LIGHT") and not obj.get("apx_vfx") == "speedlines":
                obj.hide_render = col not in cols


def car_matrix(col):
    rig = vscene.rig_of(col)
    bone = "MCH_Drift"
    return rig.matrix_world @ rig.pose.bones[bone].matrix @ rig.data.bones[bone].matrix_local.inverted()


def shot(name, col, offset, target=(0, 0, 0.55), lens=55):
    bpy.context.view_layer.update()
    move = car_matrix(col)
    aim = move @ Vector(target)
    position = aim + move.to_3x3() @ (Vector(offset) - Vector((0, 0, 0)))
    camera.location = position
    camera.data.lens = lens
    camera.rotation_euler = (position - aim).to_track_quat("Z", "Y").to_euler()
    scene.camera = camera
    scene.render.filepath = str(OUT / f"{name}.png")
    bpy.ops.render.render(write_still=True)


def reset(*cols):
    for col in cols:
        effects.clear_all(col)
        presets.clear_animation(col)
        style.apply(bpy.context, col, "REALISTIC")
    scene.frame_set(1)


def want(name):
    return not ONLY or name in ONLY


def pose(col, **channels):
    rig = vscene.rig_of(col)
    for key, value in channels.items():
        rig[key] = value
    rig.update_tag()
    scene.frame_set(2)
    scene.frame_set(1)


only(supra)
if want("showroom"):
    shot("01_showroom_fh6", supra, (4.3, -5.0, 1.4))
    only(miata)
    shot("01_showroom_ac", miata, (4.3, -5.0, 1.4))
if want("retro"):
    only(supra)
    style.apply(bpy.context, supra, "RETRO", "EEVEE")
    shot("02_retro_cel", supra, (4.3, -5.0, 1.4))
    reset(supra)
if want("manga"):
    only(miata)
    style.apply(bpy.context, miata, "MANGA", "UNIVERSAL")
    shot("03_manga", miata, (4.3, -5.0, 1.4))
    reset(miata)
if want("wheels"):
    only(supra)
    pose(supra, steering=1.0)
    shot("04_wheels_turned", supra, (1.5, -5.5, 1.0))
    reset(supra)
if want("suspension"):
    only(miata)
    shot("05a_ride_normal", miata, (6.0, 0.0, 0.3), lens=70)
    pose(miata, ride_height=-0.07, pitch=-0.05, susp_FL=0.04, susp_FR=0.04)
    shot("05b_suspension_compressed", miata, (6.0, 0.0, 0.3), lens=70)
    reset(miata)
if want("brake"):
    only(supra)
    pose(supra, brake=1.0, lights_head=1.0)
    shot("06_brake_lights", supra, (-2.5, 5.5, 1.1))
    reset(supra)
if want("burnout"):
    only(miata)
    end = presets.apply(bpy.context, miata, "BURNOUT", 1)
    effects.build_particles(bpy.context, miata, 1, end)
    scene.frame_set(75)
    shot("07_burnout_smoke", miata, (5.0, 3.5, 1.5), lens=45)
    reset(miata)
if want("flames"):
    only(supra)
    pose(supra, exhaust_flame=1.0)
    effects.build_flames(bpy.context, supra, auto=False)
    anchor = next(o for o in supra.all_objects if o.get("apx_exhaust"))
    bpy.context.view_layer.update()
    tip = anchor.matrix_world.translation
    shot("08_exhaust_flame", supra, (-1.4, 1.9, 0.45), target=(tip.x, tip.y + 0.15, tip.z + 0.1))
    reset(supra)
if want("path"):
    only(supra)
    path = drive.make_demo_path(bpy.context, supra, "S")
    path.data.bevel_depth = 0.04  # draw the trajectory for the check
    ink = bpy.data.materials.new("trace")
    ink.use_nodes = True
    ink.node_tree.nodes["Principled BSDF"].inputs["Emission Color"].default_value = (1, 0.7, 0.1, 1)
    ink.node_tree.nodes["Principled BSDF"].inputs["Emission Strength"].default_value = 2.0
    path.data.materials.append(ink)
    drive.attach_path(bpy.context, supra, path, 1, 97)
    drive.solve(bpy.context, supra, 1, 97)
    # keyed motion trail: render three moments of the same run
    for label, f in (("a", 30), ("b", 48), ("c", 70)):
        scene.frame_set(f)
        camera.location = (34, -22, 34)
        camera.data.lens = 45
        camera.rotation_euler = (Vector(camera.location) - Vector((3, -22, 0))).to_track_quat("Z", "Y").to_euler()
        scene.camera = camera
        scene.render.filepath = str(OUT / f"09{label}_curved_path_f{f}.png")
        bpy.ops.render.render(write_still=True)
    bpy.data.objects.remove(path)
    reset(supra)
if want("two"):
    only(miata, supra)
    vscene.rig_of(miata).pose.bones["CTRL_Master"].location = (1.4, 0, 0)
    vscene.rig_of(supra).pose.bones["CTRL_Master"].location = (-1.4, 0.2, 0)
    style.apply(bpy.context, miata, "ANIME", "UNIVERSAL")
    style.apply(bpy.context, supra, "ANIME", "UNIVERSAL")
    scene.frame_set(1)
    shot("10_two_vehicles", miata, (3.2, -7.5, 2.3), target=(-1.4, 0, 0.5), lens=50)
print("VISUAL_DONE")
