"""Run: blender -b --factory-startup --python-exit-code 1 --python tests/blender/driver.py
Driver Studio with original fixtures; no game or third-party files needed."""
import math
import sys
import tempfile
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import bpy  # noqa: E402

import apex_studio  # noqa: E402
from apex_studio.animation import keys, sync  # noqa: E402
from apex_studio.driver_studio import animate, binding, character, diagnostics  # noqa: E402
from apex_studio.importers import builder  # noqa: E402
from apex_studio.rigging import rig as rigging  # noqa: E402
from tests import driver_fixtures as fixtures  # noqa: E402

results = []


def check(name):
    def wrap(func):
        try:
            func()
            results.append((name, "PASS", ""))
        except Exception:
            results.append((name, "FAIL", traceback.format_exc()))
        return func

    return wrap


def fresh(rhd=False):
    """A new scene with the rigged synthetic car."""
    bpy.ops.wm.read_homefile(use_empty=True, use_factory_startup=True)
    scene = bpy.context.scene
    scene.render.fps = 24
    col = builder.build(fixtures.cabin_asset(rhd), bpy.context)
    rig, _ = rigging.build(col, bpy.context)
    return scene, col, rig


def at(frame=None):
    scene = bpy.context.scene
    scene.frame_set(scene.frame_current if frame is None else frame)
    bpy.context.view_layer.update()


def bone(arm, name):
    ev = arm.evaluated_get(bpy.context.evaluated_depsgraph_get())
    return ev.matrix_world @ ev.pose.bones[name].matrix


def target(root, name):
    obj = binding.helpers_of(root)[name]
    return obj.evaluated_get(bpy.context.evaluated_depsgraph_get()).matrix_world


def error(arm, root, end, bones=None):
    names = bones or {"hand_L": "mixamorig:LeftHand", "hand_R": "mixamorig:RightHand",
                      "foot_L": "mixamorig:LeftFoot", "foot_R": "mixamorig:RightFoot"}
    return (bone(arm, names[end]).translation - target(root, end).translation).length


ENDS = ("hand_L", "hand_R", "foot_L", "foot_R")
apex_studio.register()


def seated(rhd=False, seat="DRIVER", **options):
    scene, col, rig = fresh(rhd)
    arm = fixtures.humanoid()
    root = binding.assign(bpy.context, col, arm, seat, options or None)
    rig.update_tag()
    at(1)
    return scene, col, rig, arm, root


def drive(col, rig, end=72):
    keys.write(rig, keys.channel_path("gear"), [1, 30, 55], [1, 2, 3], interpolation="CONSTANT")
    keys.write(rig, keys.channel_path("brake"), [1, 56, 60, 72], [0, 0, 1, 1])
    keys.write(rig, keys.channel_path("steering"), [1, 40, 52, 72], [0, 0, 0.12, 0.12])
    sync.generate(bpy.context, col, 1, end, "SPORT")


@check("generic rig: hands and feet reach the controls")
def _():
    scene, col, rig, arm, root = seated()
    errors = {e: error(arm, root, e) for e in ENDS}
    assert max(errors.values()) < 0.01, errors
    assert binding.info(root)["family"] == "MIXAMO"
    assert not binding.info(root)["report"]["unreachable"], binding.info(root)["report"]
    knee = bone(arm, "mixamorig:LeftLeg").translation
    hip, ankle = bone(arm, "mixamorig:LeftUpLeg").translation, bone(arm, "mixamorig:LeftFoot").translation
    assert knee.z > (hip.z + ankle.z) / 2, "knee bends down"


@check("contacts follow a moved, turned car")
def _():
    scene, col, rig, arm, root = seated()
    rig.location, rig.rotation_euler = (5, -3, 0.4), (0, 0, 1.9)
    at()
    errors = {e: error(arm, root, e) for e in ENDS}
    assert max(errors.values()) < 0.01, errors
    assert (bone(arm, "mixamorig:Hips").translation - rig.matrix_world.translation).length < 1.5


@check("right hand drive uses the left hand to shift")
def _():
    for rhd, hand in ((False, "R"), (True, "L")):
        scene, col, rig, arm, root = seated(rhd)
        assert binding.info(root)["shift_hand"] == hand
        assert bone(arm, "mixamorig:Hips").translation.x * (-1 if rhd else 1) > 0.2


@check("shifts, braking and steering move the right limbs")
def _():
    scene, col, rig, arm, root = seated()
    drive(col, rig)
    counts = animate.generate(bpy.context, root, 1, 72)
    assert counts["shifts"] == 2 and counts["brake"] == 1, counts
    weights = {}
    for frame in range(1, 73):
        at(frame)
        for name in binding.WEIGHTS:
            weights.setdefault(name, []).append(root[name])
        assert error(arm, root, "foot_R") < 0.015 and error(arm, root, "hand_L") < 0.02, frame
    assert max(weights["w_knob"]) > 0.99 and weights["w_knob"][0] == 0
    assert max(weights["w_brake"]) > 0.99 and weights["w_brake"][20] == 0
    assert max(weights["w_clutch"]) > 0.99
    peak = weights["w_knob"].index(max(weights["w_knob"])) + 1
    at(peak)
    knob = target(root, "knob_R").translation
    assert (bone(arm, "mixamorig:RightHand").translation - knob).length < 0.03, "hand not on the knob"
    at(1)
    straight = target(root, "hand_L").translation.copy()
    at(70)
    assert (target(root, "hand_L").translation - straight).length > 0.05, "hand does not follow the wheel"


@check("same pose whatever order frames are visited")
def _():
    scene, col, rig, arm, root = seated()
    drive(col, rig)
    animate.generate(bpy.context, root, 1, 72)

    def pose(frame):
        at(frame)
        return [bone(arm, n).translation.copy() for n in ("mixamorig:RightHand", "mixamorig:Head",
                                                           "mixamorig:RightFoot")]

    forward = {f: pose(f) for f in (10, 31, 55, 70)}
    for frame in (70, 10, 55, 31):
        assert all((a - b).length < 1e-4 for a, b in zip(pose(frame), forward[frame])), frame


@check("influence 0 hands a limb back to the artist")
def _():
    scene, col, rig, arm, root = seated()
    root["inf_hand_L"] = 0.0
    root.update_tag()
    at()
    assert error(arm, root, "hand_L") > 0.1
    assert error(arm, root, "hand_R") < 0.01


@check("bake matches live, keeps the character's action, and can be undone")
def _():
    scene, col, rig = fresh()
    arm = fixtures.humanoid()
    neck = arm.pose.bones["mixamorig:Neck"]
    neck.rotation_mode = "XYZ"
    keys.write(arm, keys.bone_path("mixamorig:Neck", "rotation_euler"), [1, 72], [0.0, 0.3], index=0)
    original = arm.animation_data.action
    root = binding.assign(bpy.context, col, arm)
    drive(col, rig)
    animate.generate(bpy.context, root, 1, 72)
    probe = (1, 31, 55, 70)
    names = ("mixamorig:RightHand", "mixamorig:LeftHand", "mixamorig:RightFoot", "mixamorig:LeftLeg")

    def pose():
        out = []
        for frame in probe:
            at(frame)
            out += [bone(arm, n).translation.copy() for n in names]
        return out

    live = pose()
    animate.bake(bpy.context, root, 1, 72)
    assert arm.animation_data.action != original and original.users > 0
    worst = max((a - b).length for a, b in zip(live, pose()))
    assert worst < 0.01, worst
    curves = [c.data_path for _h, cs in keys.all_fcurves(arm.animation_data.action) for c in cs]
    assert any("Neck" in p for p in curves), "the character's own keys are gone"
    animate.unbake(bpy.context, root)
    assert arm.animation_data.action == original
    assert max((a - b).length for a, b in zip(live, pose())) < 1e-4


@check("save, reopen, release leaves the character as it was")
def _():
    scene, col, rig = fresh()
    arm = fixtures.humanoid()
    arm.location = (4, 1, 0)
    at()
    rest = [bone(arm, n).translation.copy() for n in ("mixamorig:Head", "mixamorig:LeftHand")]
    root = binding.assign(bpy.context, col, arm)
    drive(col, rig)
    animate.generate(bpy.context, root, 1, 72)
    at(31)
    live = bone(arm, "mixamorig:RightHand").translation.copy()
    path = str(Path(tempfile.mkdtemp()) / "driver.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path)
    bpy.ops.wm.open_mainfile(filepath=path, use_scripts=False)
    arm = bpy.data.objects["Dummy"]
    at(31)
    assert (bone(arm, "mixamorig:RightHand").translation - live).length < 1e-4
    binding.release(bpy.context, binding.binding_of(arm, bpy.context.scene))
    assert not arm.constraints and not [c for b in arm.pose.bones for c in b.constraints]
    assert not [o for o in bpy.data.objects if o.name.startswith(binding.PREFIX)]
    assert not (arm.animation_data and len(arm.animation_data.drivers))
    at()
    for a, n in zip(rest, ("mixamorig:Head", "mixamorig:LeftHand")):
        assert (bone(arm, n).translation - a).length < 1e-4


@check("driver and passenger are independent; seats cannot be shared")
def _():
    scene, col, rig = fresh()
    one, two, three = fixtures.humanoid("One"), fixtures.humanoid("Two", scale=0.88), fixtures.humanoid("Three")
    first = binding.assign(bpy.context, col, one, "DRIVER")
    second = binding.assign(bpy.context, col, two, "PASSENGER")
    for arm, seat in ((three, "DRIVER"), (one, "PASSENGER")):
        try:
            binding.assign(bpy.context, col, arm, seat)
        except ValueError:
            pass
        else:
            raise AssertionError("double occupancy accepted")
    drive(col, rig)
    animate.generate(bpy.context, first, 1, 72)
    animate.generate(bpy.context, second, 1, 72)
    assert second["w_knob"] == 0
    at(1)
    assert bone(one, "mixamorig:Hips").translation.x > 0.2 > -0.2 > bone(two, "mixamorig:Hips").translation.x
    assert error(two, second, "foot_L") < 0.02
    binding.release(bpy.context, second)
    assert one.constraints and error(one, first, "hand_L") < 0.02


@check("rebuilding the car rig keeps the occupant")
def _():
    scene, col, rig, arm, root = seated()
    rig, _ = rigging.build(col, bpy.context)
    rig.update_tag()
    at(1)
    assert max(error(arm, root, e) for e in ENDS) < 0.01
    rig.location.x = 2.0
    at()
    assert max(error(arm, root, e) for e in ENDS) < 0.01


@check("stale animation and clipping are reported")
def _():
    scene, col, rig, arm, root = seated()
    drive(col, rig)
    animate.generate(bpy.context, root, 1, 72)
    assert not animate.is_stale(bpy.context, root)
    keys.write(rig, keys.channel_path("steering"), [5], [0.5])
    assert animate.is_stale(bpy.context, root)
    assert any("changed" in w for w in diagnostics.warnings(bpy.context, root))
    shares = diagnostics.clipping(bpy.context, root)
    assert shares and all(0 <= v <= 1 for v in shares.values()), shares


@check("a character with its own IK is refused, not overridden")
def _():
    scene, col, rig = fresh()
    arm = fixtures.humanoid()
    arm.pose.bones["mixamorig:LeftForeArm"].constraints.new("IK")
    try:
        binding.assign(bpy.context, col, arm)
    except ValueError as exc:
        assert "IK" in str(exc)
    else:
        raise AssertionError("accepted")
    assert not arm.constraints and not binding.bindings(scene)


@check("character files are listed and imported without running them")
def _():
    bpy.ops.wm.read_homefile(use_empty=True, use_factory_startup=True)
    arm = fixtures.humanoid("Packed")
    bpy.data.texts.new("evil.py").from_string("raise SystemExit('ran')")
    bpy.data.texts["evil.py"].use_module = True
    folder = Path(tempfile.mkdtemp())
    (folder / "Game").mkdir()
    bpy.ops.wm.save_as_mainfile(filepath=str(folder / "Game/model.blend"))
    found = character.catalogue(folder)
    assert [(f["name"], f["group"], f["format"]) for f in found] == [("model", "Game", "Blender")]
    bpy.ops.wm.read_homefile(use_empty=True, use_factory_startup=True)
    arm, notes = character.import_character(bpy.context, found[0]["path"])
    assert arm.type == "ARMATURE" and not character.mapping_of(arm).missing, notes
    assert not bpy.data.texts


@check("manual mapping and rig profiles")
def _():
    bpy.ops.wm.read_homefile(use_empty=True, use_factory_startup=True)
    arm = fixtures.humanoid()
    character.assign_role(arm, "head", "mixamorig:Neck")
    assert character.mapping_of(arm).roles["head"] == "mixamorig:Neck"
    path = Path(tempfile.mkdtemp()) / "rig.json"
    character.save_profile(arm, path)
    character.reset_mapping(arm)
    assert character.mapping_of(arm).roles["head"] == "mixamorig:Head"
    character.load_profile(arm, path)
    assert character.mapping_of(arm).roles["head"] == "mixamorig:Neck"
    character.assign_role(arm, "hand_L", "")
    assert "hand_L" in character.mapping_of(arm).missing


@check("Rigify: controls are driven and given back")
def _():
    scene, col, rig = fresh()
    arm = fixtures.rigify()
    before = {b: dict(arm.pose.bones[b].items()) for b in ("upper_arm_parent.L", "thigh_parent.R")}
    mapping = character.mapping_of(arm)
    assert mapping.family == "RIGIFY" and not mapping.missing, mapping.missing
    root = binding.assign(bpy.context, col, arm)
    rig.update_tag()
    at(1)
    bones = {e: mapping.roles[e] for e in ENDS}
    errors = {e: error(arm, root, e, bones) for e in ENDS}
    assert max(errors.values()) < 0.02, (errors, binding.info(root)["report"])
    drive(col, rig)
    animate.generate(bpy.context, root, 1, 72)
    live = []
    for frame in (1, 31, 70):
        at(frame)
        live.append([bone(arm, n).translation.copy() for n in bones.values()])
    animate.bake(bpy.context, root, 1, 72)
    for frame, expected in zip((1, 31, 70), live):
        at(frame)
        assert all((bone(arm, n).translation - p).length < 0.005 for n, p in zip(bones.values(), expected)), frame
    binding.release(bpy.context, root)
    for name, values in before.items():
        now = dict(arm.pose.bones[name].items())
        assert all(now[k] == v for k, v in values.items() if isinstance(v, (int, float))), (name, values, now)


@check("hand over hand: continuous, in contact, reproducible out of order")
def _():
    scene, col, rig, arm, root = seated()
    frames = list(range(1, 97))
    keys.write(rig, keys.channel_path("steering"), frames,
               [max(-1.0, min(1.0, 1.4 * math.sin(f / 15.0))) for f in frames])
    counts = animate.generate(bpy.context, root, 1, 96)
    assert counts["regrips"] >= 4, counts
    found = diagnostics.contacts(bpy.context, root, 1, 96)
    for side in ("hand_L", "hand_R"):
        assert found[side]["max_cm"] < 2.0 and found[side]["max_step_cm"] < 28.0, found[side]
    order = (80, 5, 41, 96, 2)
    first = {}
    for f in order:
        at(f)
        first[f] = bone(arm, "mixamorig:LeftHand").translation.copy()
    for f in reversed(order):
        at(f)
        assert (bone(arm, "mixamorig:LeftHand").translation - first[f]).length < 1e-5, f


@check("moved and turned car keeps the hands on the wheel")
def _():
    scene, col, rig, arm, root = seated()
    rig.location, rig.rotation_euler = (12.0, -7.0, 0.5), (0.0, 0.05, 1.9)
    at(1)
    assert max(error(arm, root, e) for e in ("hand_L", "hand_R")) < 0.02


@check("corrections are saved, reapplied and reset")
def _():
    scene, col, rig, arm, root = seated()
    grip = binding.helpers_of(root)["grip_L"]
    base = grip.location.copy()
    grip.location.x += 0.03
    assert binding.save_corrections(bpy.context, root) == 1
    binding.release(bpy.context, root)
    root = binding.assign(bpy.context, col, arm)
    assert abs(binding.helpers_of(root)["grip_L"].location.x - base.x - 0.03) < 1e-4
    binding.forget_corrections(bpy.context, root)
    assert (binding.helpers_of(root)["grip_L"].location - base).length < 1e-5
    assert arm.data["apx_corrections"] == "{}"


@check("reach target and release restore the fingers")
def _():
    scene, col, rig = fresh()
    arm = fixtures.rigify()
    before = {b.name: tuple(b.rotation_quaternion) for b in arm.pose.bones if b.name.startswith("f_")}
    root = binding.assign(bpy.context, col, arm)
    assert any(tuple(arm.pose.bones[n].rotation_quaternion) != v for n, v in before.items())
    assert bpy.context.scene.apex_driver
    bpy.context.scene.apex_driver.character = arm
    scene.frame_set(30)
    assert bpy.ops.apex.driver_reach(side="R") == {"FINISHED"}
    assert "reach_R" in binding.helpers_of(root)
    binding.release(bpy.context, root)
    assert all(tuple(arm.pose.bones[n].rotation_quaternion) == v for n, v in before.items())


class _Layout:
    """Stands in for a UILayout so panel draw() code can run headless."""

    def __getattr__(self, _name):
        return lambda *a, **k: _Layout()


@check("operators and panels")
def _():
    from apex_studio.ui import ops_driver

    scene, col, rig = fresh()
    arm = fixtures.humanoid()
    d = scene.apex_driver
    d.character = arm
    d.preset = "SPORT"
    assert abs(d.recline - 15.0) < 1e-6
    scene.apex.start, scene.apex.end = 1, 48

    def draw():
        for cls in ops_driver.CLASSES:
            if cls.__name__.startswith("APEX_PT"):
                holder = type("Holder", (), {"layout": _Layout()})()
                cls.draw(holder, bpy.context)

    draw()
    assert bpy.ops.apex.driver_assign() == {"FINISHED"}
    draw()
    assert bpy.ops.apex.driver_animate() == {"FINISHED"}
    assert bpy.ops.apex.driver_bake() == {"FINISHED"}
    assert bpy.ops.apex.driver_bake(remove=True) == {"FINISHED"}
    d.recline = 25.0
    assert bpy.ops.apex.driver_assign() == {"FINISHED"}
    assert binding.binding_of(arm, scene).get("apx_signature"), "animation lost on re-seating"
    for kind in ("FACE", "HANDS", "SHIFTER", "FEET"):
        assert bpy.ops.apex.driver_camera(kind=kind) == {"FINISHED"}
    assert bpy.ops.apex.driver_check() == {"FINISHED"}
    assert bpy.ops.apex.driver_release() == {"FINISHED"}
    d.seat, d.preset = "PASSENGER", "LOOK_OUT"
    assert bpy.ops.apex.driver_assign() == {"FINISHED"}
    root = binding.binding_of(arm, scene)
    assert root["gaze"] < -0.5, "passenger should look out of the right window"
    d.seat, d.preset = "REAR_LEFT", "RELAXED"
    try:
        result = bpy.ops.apex.driver_assign()
    except RuntimeError as exc:
        result = str(exc)
    assert "rear seat" in str(result), result
    draw()


@check("enable, disable, enable")
def _():
    apex_studio.unregister()
    assert not hasattr(bpy.types.Scene, "apex_driver")
    apex_studio.register()


for name, state_, detail in results:
    print(f"{state_}  {name}")
    if detail:
        print(detail)
failed = sum(s != "PASS" for _, s, _ in results)
print(f"DRIVER STUDIO: {len(results) - failed}/{len(results)} passed")
sys.exit(1 if failed else 0)
