# SPDX-License-Identifier: GPL-3.0-or-later
"""What the driver's limbs do, derived from the car's animation (no bpy).

Weights are 0..1 per frame: how far a limb has moved from its resting place to
a control. Everything is computed from the whole track, so the result does not
depend on the order in which frames are evaluated.
"""
import numpy as np


def smooth(t):
    t = np.clip(t, 0.0, 1.0)
    return t * t * (3 - 2 * t)


def intervals(flags, times):
    """[(start time, end time)] of the runs of true values."""
    out, start, previous = [], None, 0.0
    for flag, t in zip(flags, times):
        if flag and start is None:
            start = t
        elif not flag and start is not None:
            out.append((start, previous))
            start = None
        previous = t
    if start is not None:
        out.append((start, previous))
    return out


def merge(spans, gap):
    out = []
    for a, b in sorted(spans):
        if out and a - out[-1][1] <= gap:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


def envelope(times, spans, reach, hold, back):
    """Move in before each span, stay `hold` after it, then return. Spans too
    close to come back between them are joined, so a hand does not bounce."""
    times = np.asarray(times, float)
    out = np.zeros(len(times))
    for a, b in merge(spans, reach + hold + back):
        rise = smooth((times - (a - reach)) / max(reach, 1e-3))
        fall = 1.0 - smooth((times - (b + hold)) / max(back, 1e-3))
        out = np.maximum(out, np.minimum(rise, fall))
    return out


def hysteresis(values, on, off):
    state, out = False, []
    for v in values:
        state = v > off if state else v > on
        out.append(state)
    return out


def shift_spans(times, lever, gears):
    """Spans where the gear lever moves or the gear changes (paddles and
    sequential levers rest at the same place before and after)."""
    moving = [False] * len(times)
    for i in range(1, len(times)):
        if lever and lever[i] and max(abs(a - b) for a, b in zip(lever[i], lever[i - 1])) > 0.004:
            moving[i] = moving[i - 1] = True
    spans = intervals(moving, times)
    spans += [(times[i], times[i]) for i in range(1, len(times)) if gears[i] != gears[i - 1]]
    return merge(spans, 0.05)


def driving(times, lever, gears, clutch, brake, handbrake, manual=True, has_lever=True,
            reach=0.3, hold=0.12, back=0.35):
    """Limb weights: knob (shift hand), handbrake (same hand), brake and clutch feet."""
    n = len(times)
    spans = shift_spans(times, lever, gears) if has_lever and manual else []
    knob = envelope(times, spans, reach, hold, back)
    hand = envelope(times, intervals(hysteresis(handbrake, 0.15, 0.05), times), reach, 0.05, back)
    knob = knob * (1.0 - hand)  # the handbrake wins when both want the hand
    foot_brake = envelope(times, intervals(hysteresis(brake, 0.08, 0.03), times), 0.18, 0.04, 0.2)
    foot_clutch = envelope(times, intervals(hysteresis(clutch, 0.08, 0.03), times), 0.2, 0.05, 0.28) \
        if manual else np.zeros(n)
    return {"knob": knob, "handbrake": hand, "brake": foot_brake, "clutch": foot_clutch}


def lowpass(values, times, seconds):
    """Zero-phase exponential smoothing."""
    out = np.asarray(values, float).copy()
    for order in (range(1, len(out)), range(len(out) - 2, -1, -1)):
        for i in order:
            j = i - 1 if order.step > 0 else i + 1
            alpha = 1.0 - np.exp(-abs(times[i] - times[j]) / max(seconds, 1e-3))
            out[i] = out[j] + alpha * (out[i] - out[j])
    return out


def body_motion(times, positions, headings, accel, steering, gain=1.0):
    """Torso roll and pitch and head yaw/pitch (radians), bounded and filtered.
    Positive roll leans to the car's left (+X), positive pitch leans forward."""
    n = len(times)
    yaw = np.unwrap([np.arctan2(hx, -hy) for hx, hy in headings])
    speed, rate = np.zeros(n), np.zeros(n)
    for i in range(1, n):
        dt = max(times[i] - times[i - 1], 1e-6)
        speed[i] = np.hypot(positions[i][0] - positions[i - 1][0], positions[i][1] - positions[i - 1][1]) / dt
        rate[i] = (yaw[i] - yaw[i - 1]) / dt
    if n > 1:
        speed[0], rate[0] = speed[1], rate[1]
    lateral = lowpass(speed * rate, times, 0.18)  # positive: turning left, thrown right
    longitudinal = lowpass(accel, times, 0.18)
    steer = lowpass(steering, times, 0.15)
    return {
        "roll": np.clip(-lateral * 0.006, -0.09, 0.09) * gain,  # thrown to the outside
        "pitch": np.clip(-longitudinal * 0.006, -0.06, 0.08) * gain,
        "look_yaw": np.clip(steer * 0.8, -0.35, 0.35),
        "look_pitch": np.zeros(n),
    }
