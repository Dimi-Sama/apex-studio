# SPDX-License-Identifier: GPL-3.0-or-later
"""Turn a VehicleState and a sound profile into stereo stems."""
from dataclasses import dataclass, field

import numpy as np

from . import dsp, effects, sampler, spatial, synth
from .sources import ac, custom

SAMPLE_GAIN = 1.0


@dataclass
class Settings:
    rate: int = 48000
    bits: int = 24
    perspective: str = "EXTERIOR"
    volumes: dict = field(default_factory=lambda: {s: 1.0 for s in spatial.STEMS})
    master: float = 1.0
    normalise: bool = True
    peak: float = 0.89           # about -1 dBFS
    limiter: bool = True
    fade_in: float = 0.05
    fade_out: float = 0.25
    doppler: bool = True
    muffle: float = 1.0
    seed: int = 11
    engine_start: bool = False
    engine_stop: bool = False
    surface: str = ""            # "" = the profile's


@dataclass
class Result:
    stems: dict
    rate: int
    report: dict
    events: list          # (seconds, kind)
    warnings: list


def _upsample(state, values, n, rate, stepped=False):
    t = np.arange(n) / rate
    x = np.asarray(state.time, float)
    y = np.asarray(values, float)
    if stepped:
        index = np.clip(np.searchsorted(x, t, side="right") - 1, 0, len(x) - 1)
        return y[index].astype(np.float32)
    return np.interp(t, x, y).astype(np.float32)


def _opening(state):
    """0..1 how open the cabin is, from windows and doors."""
    total = np.zeros(len(state.time))
    for key, values in state.extra.items():
        if key.startswith("window_"):
            total += 0.3 * np.asarray(values)
        elif key.startswith("open_door"):
            total += 0.6 * np.asarray(values)
    return np.clip(total, 0, 1)


def load_samples(profile, settings, decode=None):
    """(layers, oneshots, source report) of a sample-based profile."""
    if profile.kind == "ac":
        return ac.load(profile.bank, settings.rate, settings.perspective in spatial.INSIDE)
    if profile.kind == "custom":
        return custom.load(profile, settings.rate, decode)
    return None, {}, {}


def vehicle_stems(state, profile, settings, samples=None, decode=None):
    """Mono stems of one vehicle, before any listener position."""
    rate = settings.rate
    seconds = len(state) / state.fps
    n = max(1, int(round(seconds * rate)))
    rpm = _upsample(state, state.rpm, n, rate)
    throttle = _upsample(state, state.throttle, n, rate)
    load = _upsample(state, state.engine_load, n, rate)
    clutch = _upsample(state, state.clutch, n, rate)
    gear = _upsample(state, state.gear, n, rate, stepped=True)
    speed = np.abs(_upsample(state, state.speed, n, rate))
    driven = (np.abs(np.asarray(state.wheel_speed["RL"])) + np.abs(np.asarray(state.wheel_speed["RR"]))) / 2
    driven = _upsample(state, driven, n, rate)
    slip = np.max([np.asarray(v) for v in state.wheel_slip.values()], axis=0)
    slip = _upsample(state, slip, n, rate)
    report, events, warnings = {}, [], []

    # smooth steps in rpm and load so that shifts do not click
    rpm = dsp.lowpass(rpm, rate, 30).clip(0)
    load = dsp.lowpass(load, rate, 40).clip(0, 1)

    layers, oneshots, source = samples or load_samples(profile, settings, decode)
    if profile.kind == "procedural":
        bay, exhaust = synth.engine(rpm, load, throttle, rate, profile.layout, profile.voice, profile.redline,
                                    settings.seed, 1.0 if profile.turbo else 0.0)
        report["source"] = "procedural synthesis (original, not a recording)"
    else:
        bay, exhaust = sampler.engine(layers, rpm, load, rate)
        bay, exhaust = bay * SAMPLE_GAIN, exhaust * SAMPLE_GAIN
        report["source"] = profile.describe()
        report.update(source)

    # rev limiter: fuel cut stutter
    limit = (rpm >= profile.redline * 0.985) & (throttle > 0.9)
    if limit.any():
        gate = np.where(limit & ((np.arange(n) * 14 // rate) % 2 == 1), 0.35, 1.0).astype(np.float32)
        gate = dsp.lowpass(gate, rate, 200)
        bay, exhaust = bay * gate, exhaust * gate

    if settings.engine_start:
        crank = effects.starter(rate, seed=settings.seed)
        ramp = np.clip((np.arange(n) / rate - 0.65) / 0.25, 0, 1).astype(np.float32)
        bay, exhaust = bay * ramp, exhaust * ramp
        dsp.place(bay, 0, crank, 0.5)
        events.append((0.0, "engine_start"))
    if settings.engine_stop:
        ramp = np.clip((seconds - np.arange(n) / rate) / 0.6, 0, 1).astype(np.float32)
        bay, exhaust = bay * ramp, exhaust * ramp
        events.append((max(0.0, seconds - 0.6), "engine_stop"))

    exhaust = exhaust + effects.backfires(n, rate, state.backfires, oneshots.get("backfire", ()), settings.seed)
    events += [(when, "backfire") for when, _p in state.backfires]

    turbo_events = []
    turbo = np.zeros(n, np.float32)
    if profile.turbo:
        turbo = effects.turbo(rpm, throttle, rate, settings.seed + 2, profile.spool_rpm, profile.flutter,
                              profile.blow_off, turbo_events)
    if profile.supercharger:
        phase = 2 * np.pi * np.cumsum(rpm / 60 * 11) / rate
        turbo = turbo + (np.sin(phase) * np.clip(rpm / profile.redline, 0, 1) * (0.02 + 0.07 * load)).astype(
            np.float32)
    events += turbo_events

    tyre_slip = slip.copy()
    surface = settings.surface or profile.surface
    tyres = effects.tyres(tyre_slip, speed, rate, surface, settings.seed + 3)

    box = effects.transmission(rpm, driven, gear, load, rate, profile.transmission_sound)
    ups = [s for s in state.shifts if s[2] > s[1]]
    downs = [s for s in state.shifts if s[2] <= s[1]]
    sequential = profile.transmission_sound == "SEQUENTIAL"
    for group, key in ((ups, "shift_up"), (downs, "shift_down")):
        clip = (oneshots.get(key) or [None])[0]
        box = box + effects.shifts(n, rate, group, clip, sequential, settings.seed + 5)
    events += [(t, f"shift {a}>{b}") for t, a, b in state.shifts]

    mechanical = np.zeros(n, np.float32)
    windows = [np.asarray(v) for k, v in state.extra.items() if k.startswith("window_")]
    if windows:
        moving = np.zeros(len(state))
        for values in windows:
            moving[1:] = np.maximum(moving[1:], np.abs(np.diff(values)) > 1e-4)
        mechanical += effects.window_motor(_upsample(state, moving, n, rate, stepped=True), rate)
    for key, values in state.extra.items():
        if key.startswith("open_door"):
            for i in range(1, len(values)):
                if values[i - 1] <= 0.02 < values[i] or values[i] <= 0.02 < values[i - 1]:
                    dsp.place(mechanical, int(state.time[i] * rate), effects.door_thud(rate, settings.seed + i), 0.6)
                    events.append((state.time[i], "door"))
    handbrake = state.handbrake
    for i in range(1, len(handbrake)):
        if handbrake[i - 1] <= 0.5 < handbrake[i]:
            dsp.place(mechanical, int(state.time[i] * rate), effects.shift_clunk(rate, settings.seed + i), 0.4)
            events.append((state.time[i], "handbrake"))
    if clutch.max() > 0.5:
        report["clutch operated"] = True

    stems = {"Engine": bay, "Exhaust": exhaust, "Tyres": tyres, "Turbo": turbo, "Transmission": box,
             "Mechanical": mechanical}
    return stems, report, sorted(events), warnings


def place_listener(state, stems, settings, listener=None):
    """Apply viewpoint, distance, Doppler and cabin muffling. Returns stereo stems.

    listener: optional (positions (frames, 3), right vectors (frames, 3))."""
    rate, perspective = settings.rate, settings.perspective
    n = len(next(iter(stems.values())))
    opening = _upsample(state, _opening(state), n, rate)
    balance = dict(zip(spatial.STEMS, spatial.BALANCE.get(perspective, spatial.BALANCE["EXTERIOR"])))
    pans = {"Engine": 0.0, "Exhaust": 0.0, "Tyres": 0.0, "Turbo": 0.1, "Transmission": -0.05, "Mechanical": 0.2}
    out = {}
    moving = listener is not None and perspective in ("ROADSIDE", "AUTO", "CHASE", "EXTERIOR")
    if moving:
        car = np.stack([_upsample(state, np.asarray(state.position)[:, i], n, rate) for i in range(3)], 1)
        ear = np.stack([_upsample(state, np.asarray(listener[0])[:, i], n, rate) for i in range(3)], 1)
        right = np.stack([_upsample(state, np.asarray(listener[1])[:, i], n, rate) for i in range(3)], 1)
    for name, mono in stems.items():
        signal = mono * balance[name] * settings.volumes.get(name, 1.0)
        if perspective in spatial.INSIDE:
            if name not in ("Mechanical", "Transmission"):
                signal = spatial.cabin(signal, rate, opening, settings.muffle)
            out[name] = spatial.stereo(signal, pans[name])
        elif moving and signal.any():
            out[name] = spatial.moving(signal, rate, car, ear, right, settings.doppler)
        else:
            out[name] = spatial.stereo(signal, 0.0 if perspective != "CHASE" else pans[name])
    return out


def master(parts, settings):
    """Sum stems of one or more vehicles; one gain for stems and master so
    that the stems still add up to the master before limiting."""
    n = max(len(v) for stems in parts for v in stems.values())
    total = {name: np.zeros((n, 2), np.float32) for name in spatial.STEMS}
    for stems in parts:
        for name, value in stems.items():
            total[name][:len(value)] += value
    mix = sum(total.values())
    peak = float(np.abs(mix).max())
    gain = settings.master
    warnings = []
    if peak < 1e-4:
        warnings.append("The mix is silent: check the engine, throttle and volumes.")
    elif settings.normalise:
        gain *= settings.peak / peak
    for name in total:
        total[name] = dsp.fade(total[name] * gain, settings.rate, settings.fade_in, settings.fade_out)
    mix = sum(total.values())
    if settings.limiter:
        mix = dsp.limit(mix, settings.peak, settings.rate)
    elif np.abs(mix).max() > 1.0:
        warnings.append("The master clips: enable the limiter or normalisation.")
    total["Master"] = mix.astype(np.float32)
    return total, warnings


def render(state, profile, settings=None, listener=None, samples=None, decode=None):
    """One vehicle to finished stems."""
    settings = settings or Settings()
    stems, report, events, warnings = vehicle_stems(state, profile, settings, samples, decode)
    placed = place_listener(state, stems, settings, listener)
    final, more = master([placed], settings)
    report["analysis"] = dsp.analyse(final["Master"], settings.rate)
    return Result(final, settings.rate, report, events, warnings + more)
