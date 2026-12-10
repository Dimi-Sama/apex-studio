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
