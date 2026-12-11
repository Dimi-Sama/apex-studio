import math
import unittest

from apex_studio.animation import pathplan

S = pathplan.Settings(fps=24, cruise=72, acceleration=4, deceleration=6)


class PathPlanTest(unittest.TestCase):
    def test_constant_speed_covers_the_length(self):
        out = pathplan.solve(100.0, [], S)
        self.assertAlmostEqual(out["duration"], 5.0, places=2)
        self.assertAlmostEqual(out["distance"][-1], 100.0, places=3)

    def test_speed_points_respect_acceleration(self):
        events = [pathplan.event("SPEED", 0.5, speed=144)]
        out = pathplan.solve(300.0, events, S)
        steps = [(b - a) * 24 for a, b in zip(out["speed"], out["speed"][1:])]
        self.assertLess(max(steps), 4.6)
        self.assertGreater(max(out["speed"]), 35.0)

    def at(self, out, metres):
        return next(v for d, v in zip(out["distance"], out["speed"]) if d >= metres) * 3.6

    def test_launch_reaches_top_speed_in_the_seconds_asked(self):
        settings = pathplan.Settings(fps=24, standing_start=True)
        events = [pathplan.event("ACCEL", 0.0, 0.2, speed=288, seconds=2.5)]
        out = pathplan.solve(1000.0, events, settings)
        self.assertAlmostEqual(out["speed"][int(2.5 * 24) + 1] * 3.6, 288, delta=3)
        self.assertLess(out["speed"][24] * 3.6, 130)
        self.assertAlmostEqual(self.at(out, 900), 288, delta=1)  # held until something changes it

    def test_section_without_a_time_arrives_at_its_end(self):
        out = pathplan.solve(1000.0, [pathplan.event("ACCEL", 0.2, 0.6, speed=216)], S)
        self.assertAlmostEqual(self.at(out, 199), 72, delta=1)
        self.assertLess(self.at(out, 500), 205)
        self.assertAlmostEqual(self.at(out, 602), 216, delta=2)

    def test_accelerate_brake_drift_on_one_path(self):
        events = [pathplan.event("ACCEL", 0.0, 0.3, ident=1, speed=180),
                  pathplan.event("BRAKE", 0.5, 0.6, ident=2, speed=54),
                  pathplan.event("DRIFT", 0.6, 0.8, ident=3, angle=25)]
        out = pathplan.solve(1000.0, events, S)
        self.assertAlmostEqual(self.at(out, 400), 180, delta=1)
        self.assertAlmostEqual(self.at(out, 700), 54, delta=1)  # the braked speed holds
        self.assertGreater(max(out["drift"]), 0.4)
        self.assertEqual(pathplan.warnings(events, S), [])

    def test_a_short_braking_section_does_not_slow_the_car_before_it(self):
        events = [pathplan.event("ACCEL", 0.0, 0.3, ident=1, speed=216), pathplan.event("BRAKE", 0.8, 0.9, speed=36)]
        out = pathplan.solve(600.0, events, S)
        self.assertAlmostEqual(self.at(out, 470), 216, delta=2)
        self.assertAlmostEqual(self.at(out, 545), 36, delta=2)

    def test_a_speed_the_path_cannot_reach_is_reported(self):
        events = [pathplan.event("ACCEL", 0.9, 1.0, speed=300, seconds=20)]
        self.assertTrue(pathplan.short(200.0, events, S))
        self.assertEqual(pathplan.short(2000.0, [pathplan.event("ACCEL", 0.1, 0.5, speed=100)], S), [])

    def test_stop_holds_and_resumes_without_negative_motion(self):
        out = pathplan.solve(100.0, [pathplan.event("STOP", 0.5, hold=2.0)], S)
        still = [d for d in out["distance"] if abs(d - 50.0) < 0.01]
        self.assertGreaterEqual(len(still), 47)
        self.assertTrue(all(b >= a - 1e-9 for a, b in zip(out["distance"], out["distance"][1:])))
        self.assertAlmostEqual(out["distance"][-1], 100.0, places=3)

    def test_final_stop_ends_there(self):
        out = pathplan.solve(100.0, [pathplan.event("STOP", 0.6, resume=False, hold=1.0)], S)
        self.assertAlmostEqual(out["distance"][-1], 60.0, places=3)

    def test_braking_zone_reaches_exit_speed_smoothly(self):
        events = [pathplan.event("BRAKE", 0.4, 0.6, speed=18)]
        s, v = pathplan.speed_by_position(100.0, events, S)
        self.assertAlmostEqual(v[int(0.6 * (len(s) - 1))], 5.0, delta=0.1)

    def test_drift_blends_in_and_out_and_signs_follow(self):
        events = [pathplan.event("DRIFT", 0.2, 0.7, angle=-30, handbrake=True)]
        out = pathplan.solve(150.0, events, S)
        self.assertAlmostEqual(min(out["drift"]), math.radians(-30), delta=0.01)
        self.assertEqual(out["drift"][0], 0.0)
        self.assertEqual(out["drift"][-1], 0.0)
        self.assertLess(max(abs(b - a) for a, b in zip(out["drift"], out["drift"][1:])), 0.25)
        self.assertTrue(any(out["handbrake"]) and any(out["smoke"]))

    def test_reverse_remaps_and_is_its_own_inverse(self):
        events = [pathplan.event("SPEED", 0.2, ident=1), pathplan.event("DRIFT", 0.3, 0.5, ident=2, angle=20)]
        back = pathplan.reverse(events)
        drift = next(e for e in back if e["type"] == "DRIFT")
        self.assertAlmostEqual(drift["at"], 0.5)
        self.assertEqual(drift["angle"], -20)
        for a, b in zip(pathplan.reverse(back), events):
            self.assertAlmostEqual(a["at"], b["at"])

    def test_contradictions_are_reported(self):
        events = [pathplan.event("DRIFT", 0.2, 0.6, ident=1), pathplan.event("DRIFT", 0.4, 0.8, ident=2),
                  pathplan.event("STOP", 0.3, ident=3)]
        self.assertEqual(len(pathplan.warnings(events, S)), 2)


if __name__ == "__main__":
    unittest.main()
