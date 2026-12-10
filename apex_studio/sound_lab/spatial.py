# SPDX-License-Identifier: GPL-3.0-or-later
"""Where the listener is: distance, panning, Doppler and cabin muffling."""
import numpy as np

from . import dsp

PERSPECTIVES = ("EXTERIOR", "INTERIOR", "DRIVER", "EXHAUST", "ENGINE_BAY", "ROADSIDE", "CHASE", "AUTO")
# stem balance per fixed viewpoint: engine, exhaust, tyres, turbo, transmission, mechanical
BALANCE = {
    "EXTERIOR": (0.7, 1.0, 1.0, 0.8, 0.5, 0.6),
    "INTERIOR": (0.8, 0.8, 0.7, 0.9, 1.4, 1.0),
    "DRIVER": (0.9, 0.7, 0.65, 0.9, 1.5, 1.0),
    "EXHAUST": (0.25, 1.35, 0.8, 0.4, 0.3, 0.2),
    "ENGINE_BAY": (1.5, 0.35, 0.4, 1.4, 0.8, 0.4),
    "ROADSIDE": (0.7, 1.0, 1.0, 0.7, 0.4, 0.4),
    "CHASE": (0.55, 1.1, 0.9, 0.7, 0.35, 0.4),
}
INSIDE = ("INTERIOR", "DRIVER")
STEMS = ("Engine", "Exhaust", "Tyres", "Turbo", "Transmission", "Mechanical")


def cabin(signal, rate, opening, muffle=1.0):
    """Muffling that reduces continuously as windows (or doors) open.

    opening: per-sample 0..1 share of the cabin that is open."""
    opening = np.clip(opening, 0, 1)
    cutoff = 650 * (16000 / 650) ** np.power(opening.astype(np.float64), 0.7)
    cutoff = cutoff * (1 / max(muffle, 0.25))
    filtered = dsp.variable_lowpass(signal, rate, cutoff)
    boom = dsp.bandpass(signal, rate, 110, 45) * (1 - opening).astype(np.float32) * 0.35
    gain = (0.62 + 0.38 * opening).astype(np.float32)
    return (filtered * gain + boom).astype(np.float32)


def stereo(mono, pan):
    """Equal-power pan; pan -1 (left) .. 1 (right), scalar or per sample."""
    angle = (np.clip(pan, -1, 1) + 1) * np.pi / 4
    left, right = mono * np.cos(angle), mono * np.sin(angle)
    return np.stack([left, right], axis=1).astype(np.float32)


def moving(mono, rate, source, listener, right, doppler=True, reference=6.0, start=0.0):
    """A moving source heard from a fixed or moving listener.

    source, listener, right: (n, 3) per sample. Doppler comes from reading the
    signal with the propagation delay."""
    offset = source - listener
    distance = np.maximum(np.linalg.norm(offset, axis=1), 0.5)
    t = np.arange(len(mono)) / rate
    heard = mono
    if doppler:
        # the first sample is heard as if the sound had already arrived
        delay = (distance - distance[0]) / dsp.SOUND_SPEED
        heard = np.interp(t - delay, t, mono).astype(np.float32)
    gain = np.minimum(1.6, reference / (reference * 0.4 + distance)).astype(np.float32)
    far = np.clip(18000 * np.exp(-distance / 140), 1200, 18000)
    heard = dsp.variable_lowpass(heard, rate, far, steps=4) * gain
    pan = np.sum(offset * right, axis=1) / distance
    return stereo(heard, pan * 0.85)
