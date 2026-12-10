# SPDX-License-Identifier: GPL-3.0-or-later
"""Engine sound from RPM-labelled loops: pitch follows rpm, neighbouring loops
and on/off load loops crossfade."""
from dataclasses import dataclass

import numpy as np

from . import dsp


@dataclass
class Layer:
    rpm: float
    data: np.ndarray        # mono loop at the render rate
    load: str = "on"        # on | off | any
    place: str = "exhaust"  # exhaust | engine
    name: str = ""
    gain: float = 1.0


def prepare(samples, rate, target_rate, rpm, load="on", place="exhaust", name="", normalise=True,
            loop=None, crossfade=0.05):
    """A playable Layer from raw recorded frames. `loop`: (start, end) seconds
    of the part to repeat; end 0 means the end of the recording."""
    if loop is not None:
        first, last = int(max(0.0, loop[0]) * rate), int(loop[1] * rate) or len(samples)
        samples = samples[first:last]
        if len(samples) < rate // 20:
            raise ValueError(f"{name}: the loop is shorter than 50 ms")
    mono = samples.mean(axis=1) if samples.ndim > 1 else samples
    mono = dsp.resample(np.asarray(mono, np.float32), rate, target_rate)
    mono = dsp.seamless_loop(mono - float(mono.mean()), target_rate, crossfade)
    gain = 1.0
    if normalise:
        rms = float(np.sqrt(np.mean(mono ** 2)))
        gain = min(8.0, 0.18 / max(rms, 1e-5))
    return Layer(float(rpm), np.asarray(mono, np.float32), load, place, name, gain)


def _play(layer, rpm, rate):
    """The loop, read at a speed proportional to rpm."""
    ratio = np.clip(rpm / max(layer.rpm, 1.0), 0.25, 3.0)
    position = np.cumsum(ratio) % len(layer.data)
    base = position.astype(int)
    frac = (position - base).astype(np.float32)
    after = (base + 1) % len(layer.data)
    return (layer.data[base] * (1 - frac) + layer.data[after] * frac) * layer.gain


def weights(rpm, marks):
    """Equal-power crossfade between the two loops around each rpm value."""
    index = np.interp(rpm, marks, np.arange(len(marks))) if len(marks) > 1 else np.zeros(len(rpm))
    out = []
    for i in range(len(marks)):
        w = np.clip(1 - np.abs(index - i), 0, 1)
        out.append(np.sqrt(w).astype(np.float32))
    return out


def engine(layers, rpm, load, rate):
    """(engine bay signal, exhaust signal)."""
    n = len(rpm)
    out = {"engine": np.zeros(n, np.float32), "exhaust": np.zeros(n, np.float32)}
    running = np.clip((rpm - 100) / 300, 0, 1).astype(np.float32)
    load = np.clip(load, 0, 1).astype(np.float32)
    for place in out:
        here = [la for la in layers if la.place == place]
        if not here:
            continue
        has_off = any(la.load == "off" for la in here)
        has_on = any(la.load in ("on", "any") for la in here)
        for kind in ("on", "off"):
            group = {}
            for la in here:
                if la.load == kind or (la.load == "any" and kind == "on"):
                    group.setdefault(la.rpm, la)
            if not group:
                continue
            marks = sorted(group)
            if kind == "on":
                mix = np.sqrt(load) if has_off else (0.45 + 0.55 * load)
            else:
                mix = np.sqrt(1 - load) if has_on else np.ones(n, np.float32)
            for mark, w in zip(marks, weights(rpm, marks)):
                gain = w * mix * running
                if gain.any():
                    out[place] += _play(group[mark], rpm, rate) * gain
    return out["engine"], out["exhaust"]
