# SPDX-License-Identifier: GPL-3.0-or-later
"""UDP telemetry decoding (no bpy). Both are interfaces the games provide;
nothing is injected into or read from a game process.

Assetto Corsa: Kunos "AC UDP Remote Telemetry" (port 9996).
Forza Horizon 6: "Data Out". The 324-byte layout below follows a third-party
description and has not been checked against a running game.

Every decoder returns a sample in Apex conventions: metres, Z up, -Y forward,
+X left; steering +1 = full left; gear -1 reverse, 0 neutral.
"""
import math
import struct

AC_PORT = 9996
AC_SUBSCRIBE, AC_DISMISS = 1, 3
AC_CARINFO = struct.Struct("<4si3f6?2x3f4i5fif56f2f3f")
FH_PACKET = 324
FH_WHEELS = ("FL", "FR", "RL", "RR")


def ac_handshake(operation=0):
    return struct.pack("<3i", 1, 1, operation)


def parse_ac(data, steering_lock=450.0):
    """RTCarInfo packet -> sample, or None for anything else."""
    if len(data) < AC_CARINFO.size:
        return None
    v = AC_CARINFO.unpack_from(data)
    if v[0][:1] != b"a":
        return None
    speed = v[4]
    acc_vertical, acc_lateral, acc_front = v[11:14]
    gas, brake, _clutch, rpm, steer = v[18:23]
    gear = v[23]
    wheels = v[25:81]  # 14 groups of 4
    x, y, z = v[83:86]
    omega, slip_angle, slip_ratio = wheels[0:4], wheels[4:8], wheels[12:16]
    suspension = wheels[52:56]
    return {
        "speed": speed, "throttle": gas, "brake": brake, "handbrake": 0.0,
        "rpm": rpm, "gear": float(gear - 1),
        "steering": max(-1.0, min(1.0, -steer / steering_lock)),
        "x": x, "y": -z, "z": y,
        "accel": acc_front * 9.81,
        **{f"omega_{k}": omega[i] for i, k in enumerate(FH_WHEELS)},
        # AC reports suspension height; compression is its negation
        **{f"comp_{k}": -suspension[i] for i, k in enumerate(FH_WHEELS)},
        "slip": max(max(abs(s) for s in slip_ratio[2:]), max(abs(math.radians(a)) for a in slip_angle[2:])),
        "drift_angle": 0.0,
    }


def parse_fh(data):
    """Data Out packet -> sample, or None if the size is not recognised."""
    if len(data) != FH_PACKET:
        return None

    def f(offset):
        return struct.unpack_from("<f", data, offset)[0]

    if struct.unpack_from("<i", data, 0)[0] == 0:  # not in a race / paused
        return None
    vx, vz = f(32), f(40)  # car frame: +x right, +z forward
    speed = f(256)
    gear = data[319]
    steer = struct.unpack_from("<b", data, 320)[0]
    x, y, z = f(244), f(248), f(252)
    sample = {
        "time_ms": struct.unpack_from("<I", data, 4)[0],
        "speed": speed if vz >= -0.5 else -speed,
        "throttle": data[315] / 255, "brake": data[316] / 255, "handbrake": data[318] / 255,
        "rpm": f(16), "gear": -1.0 if gear == 0 else (0.0 if gear >= 11 else float(gear)),
        "steering": max(-1.0, min(1.0, -steer / 127)),
        "x": -x, "y": -z, "z": y,
        "accel": f(28),
        "drift_angle": math.atan2(vx, abs(vz)) if speed > 3 else 0.0,
        "slip": max(f(188), f(192)),  # rear combined slip
        "car_ordinal": struct.unpack_from("<i", data, 212)[0],
    }
    for i, k in enumerate(FH_WHEELS):
        sample[f"omega_{k}"] = f(100 + 4 * i)
        sample[f"comp_{k}"] = f(196 + 4 * i)
    return sample
