import math
import struct
import tempfile
import unittest
from pathlib import Path

import numpy as np

from apex_studio.animation import drivetrain, gearbox, state
from apex_studio.core.vehicle import MeshData, MovablePart, VehicleAsset
from apex_studio.importers import parts
from apex_studio.importers.assetto_corsa import ksanim


def times(seconds, fps=48):
    return [i / fps for i in range(int(seconds * fps))]


class LayoutTest(unittest.TestCase):
    def test_six_speed_positions(self):
        p = gearbox.layout(6)
        self.assertEqual((p[1], p[2], p[3], p[4]), ((-1, 1), (-1, -1), (0, 1), (0, -1)))
        self.assertEqual(p[0], (0.0, 0.0))

    def test_reverse_is_configurable(self):
        self.assertLess(gearbox.layout(6, "LEFT_UP")[-1][0], -1)
        self.assertGreater(gearbox.layout(6, "RIGHT_DOWN")[-1][0], 1)
        self.assertEqual(gearbox.layout(6, "BEYOND_UP")[-1], (2, 1))
        self.assertEqual(gearbox.layout(5)[-1], (1, -1))
        for speeds in (4, 5, 6, 7):
            p = gearbox.layout(speeds)
            self.assertEqual(len(set(p.values())), len(p), speeds)

    def test_custom_positions(self):
        self.assertEqual(gearbox.layout(6, custom={1: (-1, -1)})[1], (-1.0, -1.0))

    def test_paths_go_through_neutral(self):
        p = gearbox.layout(6)
        route = gearbox.path(p[2], p[3])
        self.assertEqual(route, [(-1, -1), (-1, 0.0), (0, 0.0), (0, 1)])
        for u in (0.1, 0.3, 0.5, 0.7, 0.9):
            x, y = gearbox.along(route, u)
            # off the neutral gate the lever is inside a column
            self.assertTrue(abs(y) < 1e-6 or min(abs(x + 1), abs(x)) < 1e-6, (x, y))
        self.assertEqual(gearbox.path(p[1], p[2]), [(-1, 1), (-1, -1)])


class ShiftTest(unittest.TestCase):
    def plan(self, old, new, **kw):
        t = times(2.0)
        gears = [old if v < 1.0 else new for v in t]
        return t, gearbox.plan(t, gears, [0.8] * len(t), **kw)

    def test_manual_upshift_order(self):
        t, plan = self.plan(1, 2)

        def first(cond):
            return next(t[i] for i in range(len(t)) if cond(i))

        lift = first(lambda i: plan["throttle"][i] < 0.5)
        clutch = first(lambda i: plan["clutch"][i] > 0.9)
        neutral = first(lambda i: plan["gear"][i] == 0)
        engaged = first(lambda i: plan["gear"][i] == 2)
        self.assertLess(lift, clutch)
        self.assertLess(clutch, neutral)
        self.assertLess(neutral, engaged)
        self.assertEqual((plan["clutch"][-1], plan["throttle"][-1], plan["gear"][-1]), (0.0, 0.8, 2))
        self.assertEqual([s[1:] for s in plan["shifts"]], [(1, 2)])
        self.assertEqual((plan["lever_x"][-1], plan["lever_y"][-1]), (-1, -1))

    def test_downshift_blips_the_throttle(self):
        t = times(2.0)
        gears = [4 if v < 1.0 else 3 for v in t]
        plan = gearbox.plan(t, gears, [0.0] * len(t), rev_match=True)
        self.assertGreater(max(plan["throttle"]), 0.4)
        self.assertEqual(max(gearbox.plan(t, gears, [0.0] * len(t), rev_match=False)["throttle"]), 0.0)

    def test_sequential_and_automatic(self):
        _t, plan = self.plan(2, 3, kind="sequential")
        self.assertEqual(max(plan["clutch"]), 0.0)
        self.assertEqual(plan["lever_y"][-1], 0.0)
        self.assertLess(min(plan["lever_y"]), -0.5)  # pulled back to change up
        _t, plan = self.plan(2, 3, kind="automatic")
        self.assertEqual(set(plan["lever_y"]), {gearbox.SELECTOR["D"][1]})
        _t, plan = self.plan(0, -1, kind="automatic")
        self.assertEqual(plan["lever_y"][-1], gearbox.SELECTOR["R"][1])


class DrivetrainTest(unittest.TestCase):
    def test_neutral_never_divides_and_revs_freely(self):
        box = drivetrain.Box()
        self.assertEqual(box.rpm(30.0, 0), 0.0)
        t = times(2.0)
        rpm = drivetrain.engine_speed(t, [0.0] * len(t), [0] * len(t), [0.0] * len(t), [0.9] * len(t), box)
        self.assertGreater(rpm[-1], 5000)
        rpm = drivetrain.engine_speed(t, [0.0] * len(t), [0] * len(t), [0.0] * len(t), [0.0] * len(t), box)
        self.assertAlmostEqual(rpm[-1], box.idle, delta=1)

    def test_rpm_drops_on_upshift(self):
        box = drivetrain.Box()
        t = times(8.0)
        speed = [min(35.0, v * 5) for v in t]
        gears = drivetrain.choose_gears(t, speed, [0.8] * len(t), box)
        self.assertEqual(sorted(set(gears)), sorted(set(gears)))
        self.assertGreaterEqual(max(gears), 3)
        self.assertTrue(all(b - a in (0, 1) for a, b in zip(gears[1:], gears[2:])))
        rpm = drivetrain.engine_speed(t, speed, gears, [0.0] * len(t), [0.8] * len(t), box)
        change = next(i for i in range(1, len(t)) if gears[i] == 2 and gears[i - 1] == 1)
        self.assertLess(rpm[change + 20], rpm[change - 1])
        self.assertLessEqual(max(rpm), box.redline)

    def test_reverse_and_engine_off(self):
        box = drivetrain.Box()
        t = times(1.0)
        self.assertEqual(drivetrain.choose_gears(t, [-2.0] * len(t), [0.2] * len(t), box)[-1], -1)
        rpm = drivetrain.engine_speed(t, [5] * len(t), [1] * len(t), [0] * len(t), [0] * len(t), box,
                                      running=[False] * len(t))
        self.assertEqual(max(rpm), 0.0)


class StateTest(unittest.TestCase):
    def test_resolution_is_not_a_maximum(self):
        # downshift, neutral and reverse must win over a higher estimate
        for manual in (1, 0, -1):
            self.assertEqual(state.resolve(manual, 4, override=True, has_auto=True), manual)
            self.assertEqual(state.resolve(manual, 4, override=False, has_auto=True), 4)
            self.assertEqual(state.resolve(manual, 4, override=False, has_auto=False), manual)
        self.assertEqual(state.resolve(900.0, 6000.0, True, True), 900.0)

    def test_backfires_are_deterministic_and_follow_lift(self):
        t = times(3.0, 24)
        throttle = [1.0 if v < 1.5 else 0.0 for v in t]
        args = (t, throttle, [5000.0] * len(t), [3] * len(t), [20.0] * len(t))
        events = state.backfire_events(*args)
        self.assertEqual(events, state.backfire_events(*args))
        self.assertTrue(events and 1.4 < events[0][0] < 1.7)
        flames = state.flame_track(t, events, 24)
        self.assertEqual(max(flames[:30]), 0.0)
        self.assertGreater(max(flames), 0.4)

    def test_wheel_slip(self):
        def row(x, roll):
            offsets = {"FL": (1, 0), "FR": (-1, 0), "RL": (1, 2), "RR": (-1, 2)}
            return {"contact": {k: (px, py - x, 0) for k, (px, py) in offsets.items()}, "heading": (0.0, -1.0),
                    "roll": {k: roll for k in state.WHEELS}, "steer": 0.0, "handbrake": 0.0}

        _s, slip = state.wheel_motion([row(0, 0), row(1, 1), row(2, 2)], 10)
        self.assertAlmostEqual(slip["RL"][1], 0.0)
        speeds, slip = state.wheel_motion([row(0, 0), row(0, 2), row(0, 4)], 10)  # burnout
        self.assertAlmostEqual(speeds["RL"][1], 20.0)
        self.assertAlmostEqual(slip["RL"][1], 20.0)


class PartsTest(unittest.TestCase):
    def box(self, centre, size):
        c, s = np.array(centre), np.array(size) / 2
        v = np.array([[x, y, z] for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)]) * s + c
        t = np.array([[0, 1, 3], [0, 3, 2], [4, 6, 7], [4, 7, 5], [0, 4, 5], [0, 5, 1],
                      [2, 3, 7], [2, 7, 6], [0, 2, 6], [0, 6, 4], [1, 5, 7], [1, 7, 3]])
        return v, t

    def merged(self, boxes):
        points, tris, offset = [], [], 0
        for centre, size in boxes:
            v, t = self.box(centre, size)
            points.append(v)
            tris.append(t + offset)
            offset += len(v)
        return np.vstack(points), np.vstack(tris)

    def test_components_and_pedal_order(self):
        # right hand drive: pedals are still clutch, brake, throttle from +X to -X
        p, t = self.merged([((x, -0.8, 0.3), (0.05, 0.03, 0.1)) for x in (-0.55, -0.43, -0.3)])
        self.assertEqual(len(np.unique(parts.components(p, t))), 3)
        asset = VehicleAsset("AC", "x", "x")
        asset.meshes.append(MeshData("pedals", p, t, "m", role="interior"))
        found = parts.split_pedals(asset, list(asset.meshes), {})
        x = {k: v[0].positions[:, 0].mean() for k, v in found.items()}
        self.assertGreater(x["pedal_clutch"], x["pedal_brake"])
        self.assertGreater(x["pedal_brake"], x["pedal_throttle"])
        self.assertEqual(sum(len(m.triangles) for m in asset.meshes), len(t))

    def test_pedal_direction(self):
        hanging = self.box((0, -0.8, 0.2), (0.05, 0.03, 0.08))[0]
        part = parts.pedal_part("pedal_brake", hanging, pivot=(0, -0.8, 0.5))
        self.assertLess(part.open_angle, 0)  # rotating -X moves a hanging pad forward
        standing = self.box((0, -0.8, 0.5), (0.05, 0.03, 0.08))[0]
        self.assertGreater(parts.pedal_part("pedal_brake", standing, pivot=(0, -0.8, 0.2)).open_angle, 0)

    def test_window_stays_inside_its_door(self):
        glass = self.box((0.75, 0.0, 1.05), (0.02, 0.8, 0.4))[0]
        self.assertTrue(parts.is_side_glass(glass))
        self.assertFalse(parts.is_side_glass(self.box((0.0, -0.4, 1.1), (1.3, 0.3, 0.4))[0]))  # windscreen
        deep = parts.window_part("window_FL", glass, self.box((0.75, 0, 0.55), (0.1, 1.0, 0.8))[0], "door_L")
        self.assertAlmostEqual(deep.travel, 0.4 * 0.97, delta=0.01)
        self.assertEqual(deep.kind, "slide")
        self.assertLess(deep.direction[2], -0.99)
        shallow = parts.window_part("window_FL", glass, self.box((0.75, 0, 0.8), (0.1, 1.0, 0.3))[0], "door_L")
        self.assertLess(shallow.travel, 0.2)
        self.assertTrue(parts.slide_report(shallow, 0.4))

    def test_boot_weights(self):
        z = np.array([[0, 0, 0.30], [0, 0, 0.36], [0, 0, 0.48]])
        w = parts.lever_weights(z, 0.30, 0.50)
        self.assertEqual((w[0], w[2]), (0.0, 1.0))
        self.assertTrue(0 < w[1] < 1)

    def test_movable_defaults_stay_compatible(self):
        part = MovablePart("door_L", (0, 0, 0), (0, 0, 1))
        self.assertEqual((part.kind, part.travel, part.parent), ("hinge", 0.0, ""))


class KsanimTest(unittest.TestCase):
    def test_moving_node_and_angle(self):
        def node(name, quats):
            body = b"".join(struct.pack("<10f", *q, 0, 0, 0, 1, 1, 1) for q in quats)
            return struct.pack("<I", len(name)) + name.encode() + struct.pack("<I", len(quats)) + body

        half = math.radians(30) / 2
        data = struct.pack("<II", 2, 2) + node("STILL", [(0, 0, 0, 1)] * 2)
        data += node("LAMP", [(0, 0, 0, 1), (math.sin(half), 0, 0, math.cos(half))])
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "a.ksanim"
            path.write_bytes(data)
            self.assertEqual(ksanim.moving_nodes(path), ["LAMP"])
            axis, angle = ksanim.rotation(ksanim.parse(path)["LAMP"])
        self.assertAlmostEqual(math.degrees(angle), 30, delta=0.1)
        self.assertAlmostEqual(abs(axis[0]), 1, delta=1e-3)
