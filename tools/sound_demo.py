# SPDX-License-Identifier: GPL-3.0-or-later
"""Original audio only (no game data): one rev sweep per procedural preset, and timing.

Run: python3 tools/sound_demo.py OUT_FOLDER
"""
import sys
import time
import types
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
package = types.ModuleType("apex_studio")
package.__path__ = [str(ROOT / "apex_studio")]
sys.modules["apex_studio"] = package

from apex_studio.animation import state as st  # noqa: E402
from apex_studio.sound_lab import dsp, profiles, render  # noqa: E402


def sweep(profile, seconds=4.0, fps=48):
    n = int(seconds * fps)
    t = [i / fps for i in range(n)]
    lift = seconds * 0.7
    throttle = [0.0 if x < 0.4 or x > lift else 1.0 for x in t]
    span = profile.redline - profile.idle
    rpm = [profile.idle + span * (min(1.0, max(0.0, (x - 0.4) / (lift - 0.4))) if x <= lift
                                  else max(0.0, 1 - (x - lift) / (seconds - lift))) for x in t]
    zero = [0.0] * n
    return st.VehicleState(
        fps=fps, frames=list(range(n)), time=t, position=[(0, 0, 0)] * n, forward=[(0, -1, 0)] * n, speed=zero,
        accel=zero, gear=[0] * n, rpm=rpm, throttle=throttle, brake=zero, clutch=zero, handbrake=zero,
        steering=zero, wheel_speed={k: zero for k in st.WHEELS}, wheel_slip={k: zero for k in st.WHEELS},
        engine_running=[True] * n, engine_load=[0.2 + 0.8 * v for v in throttle], flame=zero,
        backfires=st.backfire_events(t, throttle, rpm, [0] * n, zero, profile.redline))


def main():
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    settings = render.Settings()
    clips, order = [], []
    for key in profiles.PRESETS:
        profile = profiles.preset(key)
        result = render.render(sweep(profile), profile, settings)
        clips += [result.stems["Master"], np.zeros((settings.rate // 3, 2), np.float32)]
        order.append(f"{len(order) * (4 + 1 / 3):6.1f} s  {profile.name}")
    dsp.write_wav(out / "procedural_comparison.wav", np.vstack(clips), settings.rate, 16)
    (out / "procedural_comparison.txt").write_text("\n".join(order) + "\n", encoding="utf-8")
    for seconds in (10, 30, 60):
        profile = profiles.preset("I4_TURBO")
        state = sweep(profile, seconds, 24)
        started = time.perf_counter()
        render.render(state, profile, settings)
        print(f"BENCH procedural {seconds:3d} s audio: {time.perf_counter() - started:.2f} s")


if __name__ == "__main__":
    main()
