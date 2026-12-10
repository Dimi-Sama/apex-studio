# SPDX-License-Identifier: GPL-3.0-or-later
"""Reader for Assetto Corsa .ksanim part animations (no bpy)."""
import struct

import numpy as np


def parse(path):
    """{node name: (frames, 10 or 16) array}; {} if unreadable."""
    try:
        data = path.read_bytes()
        version, count = struct.unpack_from("<II", data, 0)
        stride = {1: 16, 2: 10}[version]
        at, out = 8, {}
        for _ in range(min(count, 1000)):
            length = struct.unpack_from("<I", data, at)[0]
            name = data[at + 4:at + 4 + length].decode("latin1")
            at += 4 + length
            frames = struct.unpack_from("<I", data, at)[0]
            at += 4
            out[name] = np.frombuffer(data, "<f4", frames * stride, at).reshape(frames, stride).copy()
            at += frames * stride * 4
        return out
    except (OSError, KeyError, struct.error, ValueError):
        return {}


def moving_nodes(path):
    return [name for name, frames in parse(path).items() if len(frames) > 1 and np.ptp(frames, axis=0).max() > 1e-3]


def rotation(frames):
    """(axis in the parent frame, angle) between the first and last key."""
    if frames.shape[1] == 10:
        q0, q1 = frames[0][:4], frames[-1][:4]
        x0, y0, z0, w0 = -q0[0], -q0[1], -q0[2], q0[3]
        x1, y1, z1, w1 = q1
        w = w1 * w0 - x1 * x0 - y1 * y0 - z1 * z0
        v = np.array([w1 * x0 + x1 * w0 + y1 * z0 - z1 * y0,
                      w1 * y0 - x1 * z0 + y1 * w0 + z1 * x0,
                      w1 * z0 + x1 * y0 - y1 * x0 + z1 * w0])
    else:
        a = frames[0].reshape(4, 4)[:3, :3]
        b = frames[-1].reshape(4, 4)[:3, :3]
        m = (np.linalg.pinv(a) @ b).T
        w = np.sqrt(max(0.0, 1 + np.trace(m))) / 2
        v = np.array([m[2, 1] - m[1, 2], m[0, 2] - m[2, 0], m[1, 0] - m[0, 1]]) / max(4 * w, 1e-6)
    length = float(np.linalg.norm(v))
    if length < 1e-6:
        return None, 0.0
    return v / length, float(2 * np.arctan2(length, abs(w)))
