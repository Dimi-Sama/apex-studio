import math
import struct
import tempfile
import unittest
from pathlib import Path

from apex_studio.animation import motion
from apex_studio.telemetry import protocols, recording

WHEELS = {"FL": (0.75, -1.25), "FR": (-0.75, -1.25), "RL": (0.75, 1.25), "RR": (-0.75, 1.25)}


def arc(radius, speed, seconds, fps=24):
    """Left-hand circle starting at the origin heading -Y."""
    out = []
    for i in range(int(seconds * fps) + 1):
        a = speed * i / fps / radius
        out.append((radius * (1 - math.cos(a)), -radius * math.sin(a), a))
    return out


class Motion(unittest.TestCase):
    settings = motion.Settings(fps=24, wheelbase=2.5, max_steer=0.6)

    def test_straight_line_forward_and_reverse(self):
        line = [(0, -i * 0.5, 0.0) for i in range(25)]
        out = motion.solve(line, WHEELS, self.settings)
        for key in WHEELS:
            self.assertAlmostEqual(out[f"dist_{key}"][-1], 12.0, places=6)
        back = motion.solve(line[::-1], WHEELS, self.settings)
        self.assertAlmostEqual(back["dist_FL"][-1], -12.0, places=6)
        self.assertEqual(back["gear_auto"][12], -1.0)

    def test_left_turn_steers_left_and_inner_wheels_travel_less(self):
        out = motion.solve(arc(20.0, 10.0, 4), WHEELS, self.settings)
        mid = len(out["speed"]) // 2
        self.assertAlmostEqual(out["steering_auto"][mid] * 0.6, math.atan(2.5 / 20), delta=0.01)
        self.assertGreater(out["roll_auto"][mid], 0)
        self.assertLess(out["dist_RL"][-1], out["dist_RR"][-1])
        self.assertAlmostEqual(out["dist_RR"][-1] / out["dist_RL"][-1], (20 + .75) / (20 - .75), delta=0.01)

    def test_handbrake_locks_only_the_rear(self):
        line = [(0, -i * 0.5, 0.0) for i in range(25)]
        out = motion.solve(line, WHEELS, self.settings, handbrake=[1.0] * 25)
        self.assertEqual(out["dist_RL"][-1], 0.0)
        self.assertGreater(out["dist_FL"][-1], 11)

    def test_braking_dives_and_is_repeatable(self):
        y, v, line = 0.0, 20.0, []
        for _ in range(48):
            line.append((0, y, 0.0))
            y -= v / 24
            v = max(0.0, v - 10 / 24)
        out = motion.solve(line, WHEELS, self.settings)
        self.assertLess(out["pitch_auto"][24], -0.01)
        self.assertGreater(out["brake_auto"][24], 0.9)
        self.assertEqual(out, motion.solve(line, WHEELS, self.settings))


class Recording(unittest.TestCase):
    def test_resample_reduce_unwrap(self):
        self.assertEqual(recording.resample([0, 1, 2], [0, 10, 20], [-1, 0.5, 5]), [0, 5, 20])
        times = list(range(11))
        self.assertEqual(recording.reduce_keys(times, [2 * t for t in times], 0.01), [0, 10])
        self.assertIn(5, recording.reduce_keys(times, [0] * 5 + [3] + [0] * 5, 0.5))
        self.assertAlmostEqual(recording.unwrap([3.1, -3.1])[1], 3.1 + (2 * math.pi - 6.2))

    def test_roundtrip_and_rejection(self):
        data = recording.make("AC", "car", [(5.0, {"speed": 1.0}), (5.1, {"speed": 2.0})])
        self.assertEqual(data["channels"], ["speed"])
        self.assertIn("rpm", data["missing"])
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "a.apxrec"
            recording.save(path, data)
            self.assertEqual(recording.load(path)["samples"]["speed"], [1.0, 2.0])
            path.write_text('{"format": "other"}')
            with self.assertRaises(ValueError):
                recording.load(path)

    def test_data_out_decoding_and_axes(self):
        packet = bytearray(protocols.FH_PACKET)
        struct.pack_into("<i", packet, 0, 1)
        struct.pack_into("<3f", packet, 244, 3.0, 1.0, 7.0)  # game: right, up, forward
        struct.pack_into("<f", packet, 256, 12.0)
        struct.pack_into("<f", packet, 40, 12.0)
        struct.pack_into("<b", packet, 320, 127)  # full right
        sample = protocols.parse_fh(bytes(packet))
        self.assertEqual((sample["x"], sample["y"], sample["z"]), (-3.0, -7.0, 1.0))
        self.assertEqual((sample["steering"], sample["gear"]), (-1.0, -1.0))
        self.assertIsNone(protocols.parse_fh(bytes(100)))

    def test_ac_packet_size(self):
        self.assertEqual(protocols.AC_CARINFO.size, 328)
        self.assertIsNone(protocols.parse_ac(bytes(100)))


if __name__ == "__main__":
    unittest.main()
