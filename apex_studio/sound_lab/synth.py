# SPDX-License-Identifier: GPL-3.0-or-later
"""Original procedural engine sound: firing pulses through resonators.

These are synthetic engine voices shaped by cylinder layout. They are not
recordings and not replicas of any particular car.
"""
import numpy as np

from . import dsp

# Firing angles over the 720 degree cycle as (angle, exhaust bank, strength)
def _even(count, banks=None, strengths=None):
    return [(720 / count * i, banks[i % len(banks)] if banks else 0,
             strengths[i % len(strengths)] if strengths else 1.0) for i in range(count)]


LAYOUTS = {
    "I3": _even(3, strengths=(1.0, 0.86, 0.93)),
    "I4": _even(4),
    "I5": _even(5, strengths=(1.0, 0.9, 0.97, 0.88, 0.94)),
    "I6": _even(6),
    "F4": [(0, 0, 1.0), (180, 0, 0.72), (360, 1, 1.0), (540, 1, 0.72)],  # unequal header lengths
    "F6": _even(6, banks=(0, 1)),
    "V6": _even(6, banks=(0, 1), strengths=(1.0, 0.92)),
    # cross-plane: each bank fires unevenly, which gives the burble
    "V8": [(90 * i, bank, 1.0 if i % 4 else 1.15) for i, bank in enumerate((0, 1, 0, 0, 1, 0, 1, 1))],
    "V8_FLAT": _even(8, banks=(0, 1)),
    "V10": _even(10, banks=(0, 1)),
    "V12": _even(12, banks=(0, 1)),
    "ROTARY": _even(4, strengths=(1.0, 0.95)),
    "ELECTRIC": [],
}

# resonances (Hz, decay s, gain), brightness, intake level, roughness
VOICES = {
    "STOCK": {"modes": ((88, 0.020, 1.0), (176, 0.012, 0.6), (420, 0.005, 0.25), (1100, 0.002, 0.1)),
              "bright": 2600, "intake": 0.16, "rough": 0.10, "drive": 1.2},
    "SPORT": {"modes": ((96, 0.018, 1.0), (233, 0.011, 0.8), (610, 0.005, 0.45), (1700, 0.002, 0.2)),
              "bright": 5200, "intake": 0.26, "rough": 0.12, "drive": 1.7},
    "RACE": {"modes": ((120, 0.012, 0.8), (340, 0.009, 1.0), (940, 0.004, 0.7), (2600, 0.0015, 0.35)),
             "bright": 9000, "intake": 0.4, "rough": 0.14, "drive": 2.6},
    "MUSCLE": {"modes": ((62, 0.034, 1.2), (124, 0.022, 0.9), (290, 0.008, 0.35), (880, 0.002, 0.1)),
               "bright": 2100, "intake": 0.22, "rough": 0.2, "drive": 2.0},
    "SMOOTH": {"modes": ((82, 0.022, 0.8), (165, 0.015, 0.5), (360, 0.006, 0.15)),
               "bright": 1600, "intake": 0.08, "rough": 0.04, "drive": 1.0},
    "RAW": {"modes": ((105, 0.015, 1.0), (390, 0.008, 0.9), (1250, 0.003, 0.7), (3300, 0.0012, 0.4)),
            "bright": 11000, "intake": 0.35, "rough": 0.3, "drive": 3.2},
}


def cycle_phase(rpm, rate):
    """Engine cycles (720 degrees) elapsed at every sample."""
    return np.cumsum(np.maximum(rpm, 0.0) / 120.0 / rate)


def firing_events(phase, layout):
    """(sample positions, banks, strengths, event numbers) of every firing."""
    if not len(phase) or not layout or phase[-1] <= 0:
        empty = np.zeros(0)
        return empty, empty.astype(int), empty, empty.astype(int)
    samples = np.arange(len(phase), dtype=float)
    moving = np.concatenate(([True], np.diff(phase) > 0))
    xp, fp = phase[moving], samples[moving]
    cycles = np.arange(int(phase[-1]) + 1)
    where, banks, strengths, numbers = [], [], [], []
    for k, (angle, bank, strength) in enumerate(layout):
        target = cycles + angle / 720.0
        use = (target >= xp[0]) & (target <= xp[-1])
        where.append(np.interp(target[use], xp, fp))
        banks.append(np.full(use.sum(), bank))
        strengths.append(np.full(use.sum(), strength))
        numbers.append(cycles[use] * len(layout) + k)
    where = np.concatenate(where)
    order = np.argsort(where, kind="stable")
    return (where[order], np.concatenate(banks)[order].astype(int), np.concatenate(strengths)[order],
            np.concatenate(numbers)[order])


def impulses(n, where, amplitude):
    """Sample-accurate pulse train with linear interpolation between samples."""
    out = np.zeros(n + 1, np.float64)
    base = where.astype(int)
    frac = where - base
    np.add.at(out, base, amplitude * (1 - frac))
    np.add.at(out, base + 1, amplitude * frac)
    return out[:n]


def kernel(rate, modes, bright, stretch=1.0):
    length = int(rate * 0.12)
    t = np.arange(length) / rate
    out = np.zeros(length)
    for freq, decay, gain in modes:
        out += gain * np.sin(2 * np.pi * freq * stretch * t) * np.exp(-t / decay)
    out += 0.8 * np.exp(-t / 0.0012)  # the pressure edge
    return dsp.lowpass(out.astype(np.float32), rate, bright)


def engine(rpm, load, throttle, rate, layout="I4", voice="STOCK", redline=7200.0, seed=7, turbo=0.0):
    """(engine bay signal, exhaust signal) for per-sample rpm, load and throttle."""
    n = len(rpm)
    running = (rpm > 30).astype(np.float32)
    if layout == "ELECTRIC":
        return _electric(rpm, load, rate, redline, seed)
    config = VOICES.get(voice, VOICES["STOCK"])
    rng = np.random.default_rng(seed)
    phase = cycle_phase(rpm, rate)
    where, banks, strengths, numbers = firing_events(phase, LAYOUTS.get(layout, LAYOUTS["I4"]))
    jitter = rng.standard_normal(int(numbers.max()) + 1 if len(numbers) else 1)
    load_at = np.interp(where, np.arange(n), load)
    amplitude = strengths * (0.28 + 0.72 * load_at) * (1 + config["rough"] * jitter[numbers] * (1.3 - load_at))

    exhaust = np.zeros(n, np.float32)
    for bank, stretch in ((0, 1.0), (1, 1.09)):
        use = banks == bank
        if not use.any():
            continue
        train = impulses(n, where[use], amplitude[use]).astype(np.float32)
        soft = dsp.convolve(train, kernel(rate, config["modes"], config["bright"] * 0.35, stretch))
        hard = dsp.convolve(train, kernel(rate, config["modes"], config["bright"], stretch))
        mix = np.clip(load, 0, 1).astype(np.float32)
        exhaust += soft * (1 - mix) + hard * mix
    exhaust = np.tanh(exhaust * 0.35 * config["drive"]) / max(1.0, config["drive"] * 0.55)
    if turbo:
        exhaust = exhaust * (1 - 0.3 * turbo) + dsp.lowpass(exhaust, rate, 1400) * 0.3 * turbo
    exhaust = dsp.highpass(exhaust, rate, 28)

    noise = rng.standard_normal(n).astype(np.float32)
    level = np.clip(rpm / redline, 0, 1.2).astype(np.float32)
    firing = max(1, len(LAYOUTS.get(layout, LAYOUTS["I4"])))
    pulse = (0.55 + 0.45 * np.cos(2 * np.pi * phase * firing)).astype(np.float32)
    pedal = np.clip(throttle, 0, 1).astype(np.float32)
    intake = dsp.bandpass(noise, rate, 650, 420) * pulse * pedal * np.sqrt(pedal) * level
    valvetrain = dsp.bandpass(noise, rate, 3600, 1500) * (0.25 + 0.75 * pulse) * level
    knock = dsp.convolve(impulses(n, where, amplitude).astype(np.float32),
                         kernel(rate, ((520, 0.004, 0.6), (1450, 0.0015, 0.4)), 4000))
    bay = intake * config["intake"] * 2.2 + valvetrain * 0.09 + knock * 0.07
    return (bay * running).astype(np.float32), (exhaust * running).astype(np.float32)


def _electric(rpm, load, rate, redline, seed):
    n = len(rpm)
    rng = np.random.default_rng(seed)
    turns = np.cumsum(np.maximum(rpm, 0) / 60.0 / rate)
    level = np.clip(rpm / redline, 0, 1).astype(np.float32)
    gain = (0.15 + 0.85 * load).astype(np.float32) * np.clip(rpm / 600, 0, 1).astype(np.float32)
    whine = sum(a * np.sin(2 * np.pi * turns * h) for h, a in ((4, 0.5), (12, 0.25), (24, 0.12), (48, 0.06)))
    inverter = np.sin(2 * np.pi * np.cumsum((7800 + 600 * level) / rate)) * 0.03 * load
    hiss = dsp.bandpass(rng.standard_normal(n).astype(np.float32), rate, 2400, 900) * level * 0.1
    bay = ((whine * 0.45 + inverter) * gain + hiss).astype(np.float32)
    return bay, np.zeros(n, np.float32)
