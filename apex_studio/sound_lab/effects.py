# SPDX-License-Identifier: GPL-3.0-or-later
"""Turbo, tyres, backfire, transmission and mechanical sounds, all synthesised.
A profile may replace one-shots (backfire, shift, door) with its own samples."""
import numpy as np

from . import dsp

SURFACES = {  # noise centre, width, squeal tone level, rolling level
    "ASPHALT": (1500, 700, 1.0, 1.0), "CONCRETE": (1900, 800, 0.85, 1.2), "WET": (3200, 1800, 0.12, 1.6),
    "GRAVEL": (700, 900, 0.0, 2.6), "DIRT": (420, 500, 0.0, 2.0), "SNOW": (2600, 2000, 0.0, 1.1),
}


def boost_curve(rpm, throttle, rate, spool_rpm=2800.0, lag=0.45):
    """0..1 turbo pressure: builds slowly, drops fast."""
    block = 256
    count = (len(rpm) + block - 1) // block
    centres = np.minimum(np.arange(count) * block + block // 2, len(rpm) - 1)
    target = np.clip((rpm[centres] - spool_rpm * 0.6) / spool_rpm, 0, 1) * np.clip(throttle[centres], 0, 1)
    boost, out, step = 0.0, np.zeros(count), block / rate
    for i, want in enumerate(target):
        tau = lag if want > boost else 0.12
        boost += (want - boost) * (1 - np.exp(-step / tau))
        out[i] = boost
    return np.interp(np.arange(len(rpm)), centres, out).astype(np.float32)


def turbo(rpm, throttle, rate, seed=3, spool_rpm=2800.0, flutter=True, blow_off=True, events=None):
    boost = boost_curve(rpm, throttle, rate, spool_rpm)
    rng = np.random.default_rng(seed)
    n = len(rpm)
    noise = rng.standard_normal(n).astype(np.float32)
    freq = 1800 + 5200 * boost
    whistle = np.sin(2 * np.pi * np.cumsum(freq) / rate).astype(np.float32)
    air = dsp.bandpass(noise, rate, 4200, 1800)
    out = (whistle * 0.12 + air * 0.5) * boost ** 2 * 0.6
    # lifting off under boost releases it
    block = int(0.05 * rate)
    last = -rate
    for i in range(block, n - block, block):
        if throttle[i - block] - throttle[i] > 0.35 and boost[i] > 0.3 and i - last > rate // 3:
            last, power = i, float(boost[i])
            if events is not None:
                events.append((i / rate, "flutter" if flutter and power < 0.65 else "blow_off"))
            length = int(rate * 0.55)
            hiss = dsp.bandpass(rng.standard_normal(length).astype(np.float32), rate, 3000, 1500)
            env = dsp.envelope(length, rate, 0.008, 0.14)
            if flutter and power < 0.65:
                t = np.arange(length) / rate
                env = env * (0.5 + 0.5 * np.sign(np.sin(2 * np.pi * (26 - 18 * t) * t))).astype(np.float32)
                dsp.place(out, i, hiss * env, 0.7 * power)
            elif blow_off:
                dsp.place(out, i, hiss * env, 0.9 * power)
    return out.astype(np.float32)


def tyres(slips, speeds, rate, surface="ASPHALT", seed=5):
    """slips and speeds: per-sample sliding and rolling speed (m/s)."""
    centre, width, tone, roll = SURFACES.get(surface, SURFACES["ASPHALT"])
    n = len(slips)
    rng = np.random.default_rng(seed)
    noise = rng.standard_normal(n).astype(np.float32)
    amount = np.clip((slips - 1.2) / 8.0, 0, 1).astype(np.float32)
    amount = dsp.lowpass(amount, rate, 25).clip(0, 1)
    scrub = dsp.bandpass(noise, rate, centre, width) * amount * 0.9
    wobble = dsp.lowpass(rng.standard_normal(n).astype(np.float32), rate, 14) * 5
    freq = 780 + 260 * amount + wobble * 18
    phase = 2 * np.pi * np.cumsum(freq) / rate
    squeal = (np.sin(phase) + 0.45 * np.sin(2.01 * phase) + 0.2 * np.sin(3.02 * phase)).astype(np.float32)
    squeal *= amount * np.sqrt(np.sqrt(amount)) * tone * 0.22 * (1 + 0.3 * np.clip(wobble, -1, 1))
    rolling = dsp.lowpass(noise, rate, 520) * np.clip(np.abs(speeds) / 45, 0, 1).astype(np.float32) * 0.35 * roll
    return (scrub + squeal + rolling).astype(np.float32)


def pop(rate, power, rng):
    length = int(rate * (0.09 + 0.12 * power))
    noise = rng.standard_normal(length).astype(np.float32)
    crack = dsp.bandpass(noise, rate, 1700, 1200) * dsp.envelope(length, rate, 0.0008, 0.006 + 0.008 * power)
    boom = dsp.lowpass(noise, rate, 230) * dsp.envelope(length, rate, 0.002, 0.035 + 0.04 * power) * 5
    return (np.tanh((crack * 1.8 + boom) * (0.7 + power)) * 0.65).astype(np.float32)


def backfires(n, rate, events, samples=(), seed=9, start=0.0):
    """One pop per event of the shared timeline (same list the flames use)."""
    rng = np.random.default_rng(seed)
    out = np.zeros(n, np.float32)
    for index, (when, power) in enumerate(events):
        at = int((when - start) * rate)
        if samples:
            dsp.place(out, at, samples[(index * 7 + seed) % len(samples)], 0.5 + 0.5 * power)
        else:
            dsp.place(out, at, pop(rate, power, rng), 0.8 * min(1.0, 0.3 + power))
    return out


def transmission(rpm, wheel_speed, gear, load, rate, style="SYNCHRO"):
    """Gear whine that follows road speed and gear."""
    level = {"SYNCHRO": 0.012, "SEQUENTIAL": 0.09, "STRAIGHT_CUT": 0.13, "AUTOMATIC": 0.006,
             "SILENT": 0.0}.get(style, 0.012)
    teeth = np.where(gear < 0, 17.0, 23.0 + 2 * np.clip(gear, 0, 8))
    freq = np.abs(wheel_speed) * teeth * 1.55
    phase = 2 * np.pi * np.cumsum(freq) / rate
    amount = (np.clip(np.abs(wheel_speed) / 25, 0, 1) * (0.35 + 0.65 * load) * (gear != 0)).astype(np.float32)
    reverse = np.where(gear < 0, 4.0, 1.0)
    return ((np.sin(phase) + 0.35 * np.sin(2 * phase)) * amount * level * reverse).astype(np.float32)


def shift_clunk(rate, seed, sequential=False):
    rng = np.random.default_rng(seed)
    length = int(rate * 0.12)
    noise = rng.standard_normal(length).astype(np.float32)
    t = np.arange(length) / rate
    metal = np.sin(2 * np.pi * (240 if sequential else 160) * t).astype(np.float32)
    knock = metal * dsp.envelope(length, rate, 0.001, 0.018)
    click = dsp.bandpass(noise, rate, 2300, 900) * dsp.envelope(length, rate, 0.0005, 0.008) * 4
    return (knock * (0.5 if sequential else 0.3) + click * 0.18).astype(np.float32)


def shifts(n, rate, events, sample=None, sequential=False, seed=21, start=0.0):
    out = np.zeros(n, np.float32)
    for i, (when, _old, _new) in enumerate(events):
        clip = sample if sample is not None else shift_clunk(rate, seed + i, sequential)
        dsp.place(out, int((when - start) * rate), clip, 0.7)
    return out


def starter(rate, seconds=0.8, seed=31):
    rng = np.random.default_rng(seed)
    n = int(rate * seconds)
    t = np.arange(n) / rate
    chug = 0.55 + 0.45 * np.sin(2 * np.pi * 11 * t)
    whine = np.sin(2 * np.pi * 310 * t) * 0.25 + np.sin(2 * np.pi * 620 * t) * 0.08
    noise = dsp.bandpass(rng.standard_normal(n).astype(np.float32), rate, 500, 350) * 0.6
    return dsp.fade(((whine + noise) * chug).astype(np.float32), rate, 0.02, 0.08)


def door_thud(rate, seed=41):
    rng = np.random.default_rng(seed)
    n = int(rate * 0.25)
    noise = rng.standard_normal(n).astype(np.float32)
    return (dsp.lowpass(noise, rate, 180) * dsp.envelope(n, rate, 0.002, 0.05) * 4
            + dsp.bandpass(noise, rate, 1700, 700) * dsp.envelope(n, rate, 0.001, 0.012) * 0.8).astype(np.float32)


def window_motor(movement, rate, seed=43):
    """movement: per-sample 0/1 while any window travels."""
    rng = np.random.default_rng(seed)
    n = len(movement)
    smooth = dsp.lowpass(movement.astype(np.float32), rate, 30).clip(0, 1)
    t = np.arange(n) / rate
    hum = np.sin(2 * np.pi * 190 * t) * 0.5 + np.sin(2 * np.pi * 570 * t) * 0.2
    rub = dsp.bandpass(rng.standard_normal(n).astype(np.float32), rate, 1100, 500) * 0.35
    return ((hum + rub) * smooth * 0.18).astype(np.float32)
