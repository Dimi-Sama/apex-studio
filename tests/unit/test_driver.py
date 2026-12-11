import unittest

import numpy as np

from apex_studio.driver_studio import events, mapping, presets, solver


def skeleton(names, side_names=("Left", "Right")):
    """A tiny humanoid; `names` maps role to a name template with {s}."""
    bones = [mapping.Bone(names["pelvis"], None, (0, 0, 0.95)),
             mapping.Bone(names["chest"], names["pelvis"], (0, 0, 1.25)),
             mapping.Bone(names["head"], names["chest"], (0, 0, 1.5))]
    for side, sign in zip(side_names, (1, -1)):
        previous = names["chest"]
        for role, x, z in (("upper_arm", 0.17, 1.4), ("forearm", 0.42, 1.3), ("hand", 0.64, 1.2)):
            name = names[role].format(s=side)
            bones.append(mapping.Bone(name, previous, (sign * x, 0, z)))
            previous = name
        previous = names["pelvis"]
        for role, z in (("thigh", 0.92), ("shin", 0.5), ("foot", 0.09)):
            name = names[role].format(s=side)
            bones.append(mapping.Bone(name, previous, (sign * 0.09, 0, z)))
            previous = name
    return bones


MIXAMO = {"pelvis": "mixamorig:Hips", "chest": "mixamorig:Spine2", "head": "mixamorig:Head",
          "upper_arm": "mixamorig:{s}Arm", "forearm": "mixamorig:{s}ForeArm", "hand": "mixamorig:{s}Hand",
          "thigh": "mixamorig:{s}UpLeg", "shin": "mixamorig:{s}Leg", "foot": "mixamorig:{s}Foot"}
MMD = {"pelvis": "下半身", "chest": "上半身2", "head": "頭", "upper_arm": "{s}腕", "forearm": "{s}ひじ",
       "hand": "{s}手首", "thigh": "{s}足", "shin": "{s}ひざ", "foot": "{s}足首"}


class MappingTest(unittest.TestCase):
    def test_mixamo(self):
        found = mapping.map_bones(skeleton(MIXAMO))
        self.assertEqual(found.family, "MIXAMO")
        self.assertEqual(found.missing, [])
        self.assertEqual(found.roles["forearm_L"], "mixamorig:LeftForeArm")
        self.assertEqual(found.roles["shin_R"], "mixamorig:RightLeg")
        self.assertEqual(found.roles["pelvis"], "mixamorig:Hips")

    def test_japanese_names(self):
        found = mapping.map_bones(skeleton(MMD, ("左", "右")))
        self.assertEqual(found.family, "MMD")
        self.assertEqual(found.missing, [])
        self.assertEqual(found.roles["hand_R"], "右手首")

    def test_suffix_sides_and_hierarchy_fallback(self):
        names = {"pelvis": "pelvis", "chest": "chest", "head": "head", "upper_arm": "upper_arm.{s}",
                 "forearm": "mystery.{s}", "hand": "hand.{s}", "thigh": "thigh.{s}", "shin": "calf.{s}",
                 "foot": "foot.{s}"}
        found = mapping.map_bones(skeleton(names, ("L", "R")))
        self.assertEqual(found.roles["forearm_L"], "mystery.L")  # parent of the hand
        self.assertEqual(found.missing, [])
        self.assertLess(found.confidence, 1.0)

    def test_missing_legs_are_reported(self):
        bones = [b for b in skeleton(MIXAMO) if "Leg" not in b.name and "Foot" not in b.name]
        found = mapping.map_bones(bones)
        self.assertIn("foot_L", found.missing)

    def test_profile_round_trip(self):
        found = mapping.map_bones(skeleton(MIXAMO))
        again = mapping.Mapping.from_dict(found.to_dict())
        self.assertEqual(again.roles, found.roles)
        with self.assertRaises(ValueError):
            mapping.Mapping.from_dict({**found.to_dict(), "schema": 99})


def body():
    points = {"pelvis_mid_local": np.zeros(3), "torso": np.array((0, 0, 0.05)), "head": np.array((0, 0, 0.5)),
              "chest_pivot": np.array((0, 0, 0.25)), "top": np.array((0, 0, 0.72))}
    for side, s in (("L", 1), ("R", -1)):
        points.update({f"shoulder_{side}": np.array((0.17 * s, 0, 0.45)),
                       f"elbow_{side}": np.array((0.33 * s, 0.02, 0.25)),
                       f"wrist_{side}": np.array((0.45 * s, 0, 0.04)),
                       f"knuckle_{side}": np.array((0.5 * s, 0, -0.03)),
                       f"thumb_{side}": np.array((0.46 * s, -0.03, 0.01)),
                       f"hip_{side}": np.array((0.09 * s, 0, 0.0)), f"knee_{side}": np.array((0.09 * s, -0.02, -0.42)),
                       f"ankle_{side}": np.array((0.09 * s, 0, -0.84)),
                       f"ball_{side}": np.array((0.09 * s, -0.13, -0.92))})
    return points


class SolverTest(unittest.TestCase):
    def test_two_bone_joint_keeps_lengths(self):
        middle, ratio = solver.joint((0, 0, 0), (0, -0.6, 0), 0.4, 0.4, (0, -0.3, 1))
        self.assertAlmostEqual(np.linalg.norm(middle), 0.4)
        self.assertAlmostEqual(np.linalg.norm(middle - (0, -0.6, 0)), 0.4)
        self.assertGreater(middle[2], 0)
        self.assertAlmostEqual(ratio, 0.75)
        middle, ratio = solver.joint((0, 0, 0), (0, -2.0, 0), 0.4, 0.4, (0, 0, 1))  # out of reach
        self.assertTrue(np.isfinite(middle).all())
        self.assertGreater(ratio, 1)

    def test_hand_points_where_asked_for_both_sides(self):
        points = body()
        for side in "LR":
            rest = {k: points[f"{k}_{side}"] for k in ("wrist", "knuckle", "thumb")}
            turn = solver.hand_rotation(rest, side, (0, -1, 0), (-1, 0, 0))
            self.assertAlmostEqual(np.linalg.det(turn), 1.0)
            fingers = turn @ solver.unit(rest["knuckle"] - rest["wrist"])
            np.testing.assert_allclose(fingers, (0, -1, 0), atol=1e-6)

    def test_seat_slides_until_reachable(self):
        hands = {"L": (0.15, -0.55, 0.9), "R": (-0.15, -0.55, 0.9)}
        feet = {"L": (0.1, -0.75, 0.3), "R": (-0.1, -0.75, 0.3)}
        out = solver.solve(body(), hands, feet, (0, 0.1, 0.5), np.radians(25))
        self.assertEqual(out["report"]["unreachable"], [])
        self.assertLess(out["pelvis"][1], 0.1)
        self.assertLessEqual(max(out["report"]["arm_reach"].values()), 0.95)
        far = solver.solve(body(), {"L": (0.15, -2.0, 0.9)}, feet, (0, 0.1, 0.5), 0.3, adjust_seat=False)
        self.assertIn("hand L", far["report"]["unreachable"])

    def test_tall_occupant_slouches_under_a_low_roof(self):
        high = solver.solve(body(), {}, {}, (0, 0, 0.5), np.radians(10), roof=1.6)
        low = solver.solve(body(), {}, {}, (0, 0, 0.5), np.radians(10), roof=1.18)
        self.assertGreater(low["recline"], high["recline"])

    def test_lean_toward_a_far_lever(self):
        roll, pitch, ratio = solver.lean_to_reach(body(), "R", np.array((0.35, 0, 0.5)), 0.2, 0.0,
                                                  (-0.1, -0.35, 0.65))
        self.assertLessEqual(roll, 0.0)  # toward -X
        self.assertGreater(abs(roll) + pitch, 0.0)
        self.assertLess(ratio, 1.05)


class ShakingStick(unittest.TestCase):
    def test_engine_shake_is_not_a_shift_but_a_throw_is(self):
        times = [i / 24 for i in range(48)]
        shake = [(0.0, 0.24 + 0.004 * (-1) ** i) for i in range(48)]
        self.assertEqual(events.shift_spans(times, shake, [3] * 48), [])
        throw = [(0.0, 0.24 if i < 24 else -0.24) for i in range(48)]
        self.assertEqual(len(events.shift_spans(times, throw, [3] * 48)), 1)


class EventsTest(unittest.TestCase):
    times = [i / 24 for i in range(96)]

    def test_envelope_leads_the_event_and_returns(self):
        out = events.envelope(self.times, [(2.0, 2.1)], 0.25, 0.1, 0.25)
        self.assertEqual(out[0], 0)
        self.assertGreater(out[45], 0)  # 1.875 s: already moving
        self.assertAlmostEqual(out[49], 1.0)
        self.assertEqual(out[-1], 0)
        self.assertLess(np.abs(np.diff(out)).max(), 0.35)

    def test_quick_successive_shifts_keep_the_hand_there(self):
        out = events.envelope(self.times, [(1.0, 1.1), (1.5, 1.6)], 0.25, 0.1, 0.3)
        self.assertGreater(out[int(1.3 * 24)], 0.99)

    def test_driving_weights(self):
        n = len(self.times)
        gears = [1] * 48 + [2] * 48
        clutch = [1.0 if 44 <= i < 52 else 0.0 for i in range(n)]
        brake = [1.0 if i >= 70 else 0.0 for i in range(n)]
        out = events.driving(self.times, [()] * n, gears, clutch, brake, [0.0] * n)
        self.assertGreater(out["knob"][48], 0.99)
        self.assertGreater(out["clutch"][46], 0.99)
        self.assertGreater(out["brake"][80], 0.99)
        self.assertEqual(out["knob"][0], 0)
        auto = events.driving(self.times, [()] * n, gears, clutch, brake, [0.0] * n, manual=False)
        self.assertEqual(auto["knob"].max(), 0)
        self.assertEqual(auto["clutch"].max(), 0)
        hand = events.driving(self.times, [()] * n, gears, clutch, brake, [1.0] * n)
        self.assertEqual(hand["knob"].max(), 0)  # handbrake has the hand

    def test_body_is_thrown_to_the_outside_and_bounded(self):
        times = self.times
        angle = [t * 0.8 for t in times]  # turning left
        positions = [(10 * (1 - np.cos(a)), -10 * np.sin(a), 0) for a in angle]
        headings = [(np.sin(a), -np.cos(a)) for a in angle]
        out = events.body_motion(times, positions, headings, [0.0] * len(times), [0.5] * len(times))
        self.assertLess(out["roll"][48], -0.01)  # toward the car's right
        self.assertLessEqual(np.abs(out["roll"]).max(), 0.09 + 1e-9)
        self.assertGreater(out["look_yaw"][48], 0)  # looking into the left turn
        braking = events.body_motion(times, positions, headings, [-8.0] * len(times), [0.0] * len(times))
        self.assertGreater(braking["pitch"][48], 0.01)  # forward


class PresetTest(unittest.TestCase):
    def test_presets_only_use_known_options(self):
        known = {"recline", "grip_angle", "steer_limit", "lean_gain", "hands", "gaze", "gaze_out", "gaze_in",
                 "head_tilt"}
        for table in (presets.DRIVER, presets.PASSENGER):
            for _label, values in table.values():
                self.assertLessEqual(set(values), known)


if __name__ == "__main__":
    unittest.main()
