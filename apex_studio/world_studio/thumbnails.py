# SPDX-License-Identifier: GPL-3.0-or-later
"""A plan view for tracks that ship no preview picture."""
import hashlib
import struct
import zlib
from pathlib import Path

import numpy as np

from ..materials import pbr
from . import ai_line, index

SIZE = 320


def _path(track_id, layout_id):
    name = hashlib.sha1(f"{track_id}/{layout_id}".encode()).hexdigest()[:16]
    return pbr.cache_dir() / f"track_{name}.png"


def generated(track_id, layout_id):
    path = _path(track_id, layout_id)
    return str(path) if path.is_file() else ""


def write_png(path, pixels):
    """`pixels`: (height, width, 3) uint8."""
    height, width, _ = pixels.shape

    def chunk(tag, body):
        return struct.pack(">I", len(body)) + tag + body + struct.pack(">I", zlib.crc32(tag + body))

    rows = b"".join(b"\x00" + pixels[y].tobytes() for y in range(height))
    Path(path).write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
                           + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


def _points(layout):
    for name in ("fast_lane.ai", "pit_lane.ai"):
        path = layout.ai_file(name)
        if path:
            try:
                return np.array(ai_line.parse(path.read_bytes()).points)[:, :2]
            except ai_line.AiError:
                pass
    found = index.build(layout)
    meshes = [m for m in found.meshes if m.surface == "road" or m.category == "Road"] or found.meshes
    clouds, maps = [], {}
    for mesh in meshes[:400]:
        data = maps.get(mesh.model)
        if data is None:
            data = maps[mesh.model] = index.open_map(found.files[mesh.model].path)
        positions, _n, _u, _t, matrix = index.geometry(mesh, data)
        clouds.append((positions @ matrix[:3, :3].T + matrix[:3, 3])[::3, :2])
    if not clouds:
        raise ValueError("Nothing to draw for this layout.")
    return np.vstack(clouds)


def generate(track_id, layout):
    points = _points(layout)
    low, high = points.min(0), points.max(0)
    scale = (SIZE - 24) / max(float((high - low).max()), 1.0)
    middle = (low + high) / 2
    at = ((points - middle) * scale + SIZE / 2).astype(int)
    pixels = np.full((SIZE, SIZE, 3), 34, np.uint8)
    for dx in range(-1, 2):
        for dy in range(-1, 2):
            x = np.clip(at[:, 0] + dx, 0, SIZE - 1)
            y = np.clip(SIZE - 1 - at[:, 1] + dy, 0, SIZE - 1)
            pixels[y, x] = (225, 225, 230)
    path = _path(track_id, layout.id)
    write_png(path, pixels)
    return str(path)
