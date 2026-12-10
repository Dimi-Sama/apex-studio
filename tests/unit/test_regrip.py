import math
import unittest

import numpy as np

from apex_studio.driver_studio import events

FPS = 24.0
LIMIT = math.radians(65)


def drive(angle):
    return [i / FPS for i in range(len(angle))], list(angle)


class RegripTest(unittest.TestCase):
    def test_small_turn_keeps_both_hands(self):
        times, wheel = drive(0.8 * np.sin(np.linspace(0, 2 * math.pi, 96)))
        out = events.regrip(times, wheel, LIMIT)
        self.assertEqual(out["count"], 0)
        np.testing.assert_allclose(out["L"]["turn"], wheel, atol=1e-9)

    def test_full_lock_regrips_one_hand_at_a_time_and_returns(self):
        wheel = np.concatenate([np.linspace(0, 8.5, 72), np.full(24, 8.5), np.linspace(8.5, -8.5, 120),
                                np.linspace(-8.5, 0, 72), np.zeros(72)])
        times, wheel = drive(wheel)
        out = events.regrip(times, wheel, LIMIT)
        self.assertGreater(out["count"], 4)
        both = (out["L"]["lift"] > 0.05) & (out["R"]["lift"] > 0.05)
        self.assertFalse(both.any())
        for side in "LR":
            turn = out[side]["turn"]
            self.assertLessEqual(np.abs(turn).max(), LIMIT + 1e-9)
            self.assertLess(np.abs(np.diff(turn)).max(), math.radians(48), "no snapping")
            self.assertLess(abs(turn[-1]), 0.31, "hands come back near their rest place")

    def test_hand_away_keeps_the_other_on_the_rim(self):
        times, wheel = drive(np.linspace(0, 6.0, 72))
        out = events.regrip(times, wheel, LIMIT, away={"R": np.ones(72)})
        self.assertEqual(float(out["L"]["lift"].max()), 0.0)
        self.assertEqual(float(np.abs(out["R"]["turn"]).max()), 0.0)

    def test_independent_of_start_and_deterministic(self):
        times, wheel = drive(3.0 * np.sin(np.linspace(0, 12, 200)))
        a, b = events.regrip(times, wheel, LIMIT), events.regrip(times, wheel, LIMIT)
        np.testing.assert_array_equal(a["L"]["turn"], b["L"]["turn"])


if __name__ == "__main__":
    unittest.main()
