import tempfile
import unittest
from pathlib import Path

import numpy as np

from apex_studio.animation import state as st
from apex_studio.sound_lab import dsp, effects, profiles, render, sampler, spatial, synth
from apex_studio.sound_lab.sources import ac, custom, fh6, fsb5

RATE = 24000


def steady(rpm, seconds=1.0):
    n = int(RATE * seconds)
    return np.full(n, float(rpm), np.float32)


def make_state(seconds=3.0, fps=24.0, rpm=3000.0, throttle=0.8, speed=20.0, slip=0.0, **extra):
    n = int(round(seconds * fps))
    t = [i / fps for i in range(n)]

    def full(v):
        return list(v) if isinstance(v, (list, np.ndarray)) else [v] * n

    return st.VehicleState(
        fps=fps, frames=list(range(1, n + 1)), time=t, position=[(0.0, -speed * x, 0.0) for x in t],
        forward=[(0.0, -1.0, 0.0)] * n, speed=full(speed), accel=full(0.0), gear=full(3), rpm=full(rpm),
        throttle=full(throttle), brake=full(0.0), clutch=full(0.0), handbrake=full(0.0), steering=full(0.0),
        wheel_speed={k: full(speed) for k in st.WHEELS}, wheel_slip={k: full(slip) for k in st.WHEELS},
        engine_running=full(True), engine_load=full(throttle), flame=full(0.0), extra=extra)


def rms(x):
    return float(np.sqrt(np.mean(np.square(x))))


class DspTest(unittest.TestCase):
    def test_wav_round_trip_16_and_24(self):
        data = np.stack([np.sin(np.linspace(0, 60, 4800)) * 0.7, np.zeros(4800)], 1).astype(np.float32)
        with tempfile.TemporaryDirectory() as folder:
            for bits, tol in ((16, 1e-4), (24, 1e-6)):
                path = dsp.write_wav(Path(folder) / f"{bits}.wav", data, 48000, bits)
                back, rate = dsp.read_wav(path)
                self.assertEqual((rate, back.shape), (48000, data.shape))
                np.testing.assert_allclose(back, data, atol=tol)

    def test_bad_wav_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "x.wav"
            path.write_bytes(b"RIFF\0\0\0\0WAVEjunk")
            with self.assertRaises(ValueError):
                dsp.read_wav(path)

    def test_limiter_never_exceeds_ceiling(self):
        data = (np.random.default_rng(1).standard_normal((RATE, 2)) * 0.6).astype(np.float32)
        out = dsp.limit(data, 0.9, RATE)
        self.assertLessEqual(float(np.abs(out).max()), 0.9 + 1e-6)

    def test_seamless_loop(self):
        t = np.arange(RATE) / RATE
        tone = np.sin(2 * np.pi * 101.3 * t).astype(np.float32)  # does not end where it starts
        self.assertLess(dsp.loop_jump(dsp.seamless_loop(tone, RATE)), 1.6)
        self.assertGreater(dsp.loop_jump(tone), 3)


class EngineTest(unittest.TestCase):
    def test_firing_frequency_follows_layout_and_rpm(self):
        for layout, per_rev in (("I4", 2), ("I6", 3), ("V12", 6), ("I3", 1.5)):
            where, *_ = synth.firing_events(synth.cycle_phase(steady(3000, 2.0), RATE), synth.LAYOUTS[layout])
            self.assertAlmostEqual(len(where) / 2.0, 50 * per_rev, delta=1.5, msg=layout)
        _bay, exhaust = synth.engine(steady(3000, 2), steady(1, 2), steady(1, 2), RATE, "I4")
        self.assertAlmostEqual(dsp.dominant_frequency(exhaust[RATE:], RATE, 40, 150), 100, delta=2)

    def test_every_layout_is_finite_audible_and_deterministic(self):
        for layout in synth.LAYOUTS:
            args = (steady(4000, 0.5), steady(0.8, 0.5), steady(0.8, 0.5), RATE, layout)
            bay, exhaust = synth.engine(*args)
            again = synth.engine(*args)
            total = bay + exhaust
            self.assertTrue(np.isfinite(total).all(), layout)
            self.assertGreater(rms(total), 0.005, layout)
            np.testing.assert_array_equal(total, again[0] + again[1])

    def test_engine_off_is_silent_and_load_is_louder(self):
        bay, exhaust = synth.engine(steady(0), steady(0), steady(0), RATE)
        self.assertEqual(float(np.abs(bay + exhaust).max()), 0.0)
        loud = synth.engine(steady(4000), steady(1), steady(1), RATE)[1]
        soft = synth.engine(steady(4000), steady(0), steady(0), RATE)[1]
        self.assertGreater(rms(loud), rms(soft) * 1.4)

    def test_sample_pitch_and_crossfade(self):
        def layer(rpm, freq, load="on"):
            t = np.arange(RATE) / RATE
            return sampler.Layer(rpm, np.sin(2 * np.pi * freq * t).astype(np.float32), load, "engine")

        layers = [layer(2000, 200), layer(4000, 400)]
        for rpm, freq in ((2000, 200), (2500, 250), (4000, 400), (5000, 500)):
            bay, _ = sampler.engine([layer(2000 if rpm < 3000 else 4000, 200 if rpm < 3000 else 400)],
                                    steady(rpm), steady(1), RATE)
            self.assertAlmostEqual(dsp.dominant_frequency(bay, RATE), freq, delta=2)
        w = sampler.weights(np.array([2000.0, 3000.0, 4000.0]), [2000, 4000])
        np.testing.assert_allclose(w[0] ** 2 + w[1] ** 2, 1.0, atol=1e-6)
        bay, _ = sampler.engine(layers, np.linspace(2000, 4000, RATE).astype(np.float32), steady(1), RATE)
        self.assertGreater(min(rms(bay[i:i + 2000]) for i in range(0, RATE - 2000, 2000)), 0.25)


class EffectTest(unittest.TestCase):
    def test_backfires_are_where_the_events_are(self):
        out = effects.backfires(RATE * 2, RATE, [(0.5, 1.0), (1.5, 0.6)])
        self.assertEqual(float(np.abs(out[:int(0.49 * RATE)]).max()), 0.0)
        self.assertGreater(float(np.abs(out[int(0.5 * RATE):int(0.53 * RATE)]).max()), 0.1)
        self.assertGreater(float(np.abs(out[int(1.5 * RATE):int(1.53 * RATE)]).max()), 0.05)

    def test_squeal_needs_slip_and_wet_is_different(self):
        grip = effects.tyres(steady(0), steady(0), RATE)
        slide = effects.tyres(steady(8), steady(0), RATE)
        self.assertEqual(rms(grip), 0.0)
        self.assertGreater(rms(slide), 0.05)
        self.assertEqual(rms(effects.tyres(steady(0), steady(0), RATE, "GRAVEL")), 0.0)

    def test_blow_off_follows_lift(self):
        throttle = np.concatenate([np.ones(RATE * 2), np.zeros(RATE)]).astype(np.float32)
        events = []
        effects.turbo(steady(5000, 3), throttle, RATE, events=events)
        self.assertEqual(len(events), 1)
        self.assertAlmostEqual(events[0][0], 2.0, delta=0.1)


class SpatialTest(unittest.TestCase):
    def test_cabin_opens_up_continuously(self):
        noise = np.random.default_rng(2).standard_normal(RATE).astype(np.float32)
        energy = [rms(dsp.highpass(spatial.cabin(noise, RATE, np.full(RATE, v)), RATE, 3000))
                  for v in (0.0, 0.25, 0.5, 1.0)]
        self.assertEqual(energy, sorted(energy))
        self.assertGreater(energy[-1], energy[0] * 4)

    def test_doppler_direction(self):
        seconds = 4
        n = RATE * seconds
        t = np.arange(n) / RATE
        tone = np.sin(2 * np.pi * 500 * t).astype(np.float32)
        source = np.stack([np.full(n, 5.0), 60 - 30 * t, np.zeros(n)], 1)
        right = np.tile((1.0, 0, 0), (n, 1))
        out = spatial.moving(tone, RATE, source, np.zeros((n, 3)), right).mean(1)
        before = dsp.dominant_frequency(out[:RATE], RATE, 300, 700)
        after = dsp.dominant_frequency(out[-RATE:], RATE, 300, 700)
        self.assertAlmostEqual(before, 500 * 343 / (343 - 30), delta=6)
        self.assertAlmostEqual(after, 500 * 343 / (343 + 30), delta=6)


class RenderTest(unittest.TestCase):
    def settings(self, **kw):
        return render.Settings(rate=RATE, **kw)

    def test_duration_matches_fractional_frame_rate(self):
        fps = 30000 / 1001
        state = make_state(seconds=90 / fps, fps=fps)
        out = render.render(state, profiles.preset("I4"), self.settings())
        self.assertEqual(len(out.stems["Master"]), round(90 * 1001 / 30000 * RATE))

    def test_master_is_clean_and_stems_add_up(self):
        out = render.render(make_state(), profiles.preset("I4_TURBO"), self.settings(limiter=False))
        a = out.report["analysis"]
        self.assertEqual(a["clipped_samples"], 0)
        self.assertAlmostEqual(a["peak"], 0.89, delta=0.01)
        self.assertLess(a["dc"], 0.02)
        total = sum(v for k, v in out.stems.items() if k != "Master")
        np.testing.assert_allclose(total, out.stems["Master"], atol=1e-6)
        self.assertEqual(out.warnings, [])

    def test_engine_off_warns_silent(self):
        state = make_state(rpm=0.0, throttle=0.0, speed=0.0)
        out = render.render(state, profiles.preset("I4"), self.settings())
        self.assertTrue(out.report["analysis"]["silent"])
        self.assertIn("silent", out.warnings[0])

    def test_volumes_and_interior(self):
        quiet = render.render(make_state(), profiles.preset("I4"),
                              self.settings(normalise=False, volumes={"Exhaust": 0.0}))
        self.assertEqual(rms(quiet.stems["Exhaust"]), 0.0)
        closed = render.render(make_state(), profiles.preset("I4"),
                               self.settings(perspective="INTERIOR", normalise=False))
        opened = render.render(make_state(window_FL=[1.0] * 72, window_FR=[1.0] * 72), profiles.preset("I4"),
                               self.settings(perspective="INTERIOR", normalise=False))
        high = [rms(dsp.highpass(o.stems["Exhaust"][:, 0], RATE, 2000)) for o in (closed, opened)]
        self.assertGreater(high[1], high[0] * 1.5)

    def test_two_vehicles_mix(self):
        s = self.settings()
        parts = []
        for key in ("I4", "V8_CROSS"):
            state = make_state()
            stems, *_ = render.vehicle_stems(state, profiles.preset(key), s)
            parts.append(render.place_listener(state, stems, s))
        total, warnings = render.master(parts, s)
        self.assertEqual(warnings, [])
        self.assertLessEqual(float(np.abs(total["Master"]).max()), 0.9)


class ProfileTest(unittest.TestCase):
    def test_json_and_library(self):
        with tempfile.TemporaryDirectory() as folder:
            library = profiles.Library(folder)
            library.save(profiles.preset("V10"))
            library.duplicate("Screaming V10", "Mine")
            self.assertEqual(library.names(), ["Mine", "Screaming V10"])
            self.assertEqual(library.load("Mine").layout, "V10")
            with self.assertRaises(FileExistsError):
                library.duplicate("Screaming V10", "Mine")
        with self.assertRaises(ValueError):
            profiles.Profile.from_json('{"kind": "stolen"}')

    def test_demo_loops_scan_load_and_missing(self):
        with tempfile.TemporaryDirectory() as folder:
            profile = custom.demo(folder, RATE)
            self.assertEqual((profile.kind, len(profile.layers)), ("custom", 9))
            self.assertEqual((profile.idle, profile.redline), (1000.0, 7000.0))
            layers, _shots, report = custom.load(profile, RATE)
            self.assertEqual(report["engine loops"], 9)
            self.assertTrue(all(abs(dsp.loop_jump(la.data)) < 4 for la in layers))
            out = render.render(make_state(), profile, render.Settings(rate=RATE))
            self.assertIn("recordings", out.report["source"])
            profile.layers[0].update(loop_start=0.5, loop_end=1.5, crossfade=0.1)
            trimmed = custom.load(profile, RATE)[0][0]
            self.assertAlmostEqual(len(trimmed.data) / RATE, 0.9, delta=0.01)
            profile.layers[0].update(loop_end=0.51)
            with self.assertRaises(ValueError):
                custom.load(profile, RATE)
            profile.layers[0].update(loop_start=0.0, loop_end=0.0)
            (Path(folder) / "demo_4000_on.wav").unlink()
            self.assertEqual(profile.missing_files(), ["demo_4000_on.wav"])
            with self.assertRaises(FileNotFoundError):
                custom.load(profile, RATE)

    def test_ac_name_rules(self):
        def sample(name):
            return fsb5.Sample(name, 44100, 1, 100, 0, 200, 2, None)

        names = ["idle_1332", "idle_1318", "4360a", "4360b", "6459b_off", "limiter_7227", "backfireEXT_1",
                 "500_backfire3", "gearup", "geardnEXT", "turbo_low1", "rb26_in_on_high2", "door_open", "wind"]
        found = ac.classify([sample(n) for n in names])
        self.assertEqual([(s.name, rpm, load) for s, rpm, load, _i in found.layers],
                         [("idle_1318", 1318, "any"), ("6459b_off", 6459, "off"), ("4360a", 4360, "on")])
        self.assertEqual(len(found.backfire), 2)
        self.assertEqual((len(found.shift_up), len(found.shift_down), len(found.limiter)), (1, 1, 1))

    def test_fh6_profile_is_procedural_and_says_so(self):
        p = fh6.profile({"engine": {"layout": "V8", "aspiration": "turbo"}, "transmission": {"type": "sequential"}})
        self.assertEqual((p.kind, p.layout, p.turbo, p.transmission_sound),
                         ("procedural", "V8", True, "SEQUENTIAL"))
        self.assertIn("Not the game's recording", p.notes)
        self.assertEqual(fh6.profile({"engine": {"layout": "R2"}}).layout, "ROTARY")
