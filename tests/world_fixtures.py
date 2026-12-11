"""A synthetic Assetto Corsa track folder, built in code (no proprietary data).

The road runs along AC +Z (vehicle -Y) for 200 m: flat, a 10 % climb from 40 to
80 m (up to 4 m), then a banked part from 130 to 170 m (left side higher). A
bridge deck crosses 6 m above the road at 100 m and a roof covers 20..35 m.
"""
import math
import struct
import zlib
from pathlib import Path

from apex_studio.importers.assetto_corsa import kn5

LENGTH = 200.0
HALF_WIDTH = 6.0
BANK = math.radians(8.0)


def height(s):
    return min(4.0, max(0.0, (s - 40.0) * 0.1))


def bank(s):
    ramp = min(1.0, max(0.0, (s - 125.0) / 10.0)) * min(1.0, max(0.0, (175.0 - s) / 10.0))
    return BANK * ramp


def png(size=8, colour=(90, 90, 95, 255)):
    def chunk(tag, body):
        return struct.pack(">I", len(body)) + tag + body + struct.pack(">I", zlib.crc32(tag + body))

    rows = b"".join(b"\x00" + bytes(colour) * size for _ in range(size))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


def dds(size=64, mips=7, fourcc=b"DXT1"):
    """A DXT1 image with a mip chain (all blocks black)."""
    header = bytearray(128)
    header[:4] = b"DDS "
    struct.pack_into("<IIIII", header, 4, 124, 0x21007, size, size, max(1, size // 4) ** 2 * 8)
    struct.pack_into("<I", header, 28, mips)
    struct.pack_into("<I", header, 108, 0x401008)  # texture with mipmaps
    struct.pack_into("<II4s", header, 76, 32, 0x4, fourcc)
    body = b""
    side = size
    for _ in range(mips):
        body += bytes(max(1, (side + 3) // 4) ** 2 * 8)
        side = max(1, side // 2)
    return bytes(header) + body


def _s(text):
    raw = text.encode()
    return struct.pack("<i", len(raw)) + raw


def _mesh(name, verts, tris, material, renderable=True, lod_in=0.0):
    out = struct.pack("<i", 2) + _s(name) + struct.pack("<iBBBB", 0, 1, 1, 1, 0)
    out += struct.pack("<i", len(verts))
    for v in verts:
        out += struct.pack("<11f", *v, 0.0, 1.0, 0.0, v[0] * 0.2, v[2] * 0.2, 1.0, 0.0, 0.0)
    out += struct.pack("<i", len(tris)) + struct.pack(f"<{len(tris)}H", *tris)
    cx, cy, cz = (sum(v[i] for v in verts) / len(verts) for i in range(3))
    radius = max(math.dist(v, (cx, cy, cz)) for v in verts)
    out += struct.pack("<iiff", material, 0, lod_in, 0.0) + struct.pack("<4f", cx, cy, cz, radius)
    return out + (b"\x01" if renderable else b"\x00")


def _dummy(name, children, translate=(0, 0, 0)):
    m = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, *translate, 1]
    return struct.pack("<i", 1) + _s(name) + struct.pack("<iB", children, 1) + struct.pack("<16f", *m)


def strip(points):
    """Mesh from [(left vertex, right vertex), ...]."""
    verts = [v for pair in points for v in pair]
    tris = []
    for i in range(len(points) - 1):
        a = i * 2
        tris += [a, a + 2, a + 1, a + 1, a + 2, a + 3]
    return verts, tris


def road_strip(start=0.0, end=LENGTH, step=2.0, half=HALF_WIDTH, lift=0.0):
    rows = []
    for i in range(int(round((end - start) / step)) + 1):
        s = start + i * step
        rise = math.tan(bank(s)) * half
        rows.append(((half, height(s) + rise + lift, s), (-half, height(s) - rise + lift, s)))
    return strip(rows)


def box(cx, cy, cz, sx, sy, sz):
    verts = [(cx + dx * sx / 2, cy + dy * sy / 2, cz + dz * sz / 2)
             for dx in (-1, 1) for dy in (-1, 1) for dz in (-1, 1)]
    quads = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    return verts, [i for q in quads for i in (q[0], q[1], q[2], q[0], q[2], q[3])]


MATERIALS = [("asphalt", "ksMultilayer", 0, False, "road.png"), ("grass", "ksPerPixel", 0, False, "grass.png"),
             ("leaves", "ksTree", 0, True, "leaf.dds"), ("lamp", "ksPerPixel", 0, False, "grass.png"),
             ("concrete_wall", "ksPerPixelNM", 0, False, "road.png")]
TEXTURES = {"road.png": png(), "grass.png": png(colour=(60, 110, 40, 255)), "leaf.dds": dds()}


def write_kn5(path, nodes, count, protected=False):
    data = kn5.MAGIC + struct.pack("<ii", 6, 0) + struct.pack("<i", len(TEXTURES))
    for name, blob in TEXTURES.items():
        data += struct.pack("<i", 1) + _s(name) + struct.pack("<i", len(blob)) + blob
    data += struct.pack("<i", len(MATERIALS))
    for name, shader, blend, tested, texture in MATERIALS:
        data += _s(name) + _s(shader) + struct.pack("<BBi", blend, tested, 0) + struct.pack("<i", 0)
        data += struct.pack("<i", 1) + _s("txDiffuse") + struct.pack("<i", 0) + _s(texture)
    data += _dummy(Path(path).name, count) + b"".join(nodes)
    if protected:
        data += b"\x00" * 16 + b"__AC_SHADERS_PATCH_KN5ENC_v1__" + b"\x00" * 8
    Path(path).write_bytes(data)


def main_nodes():
    road = road_strip()
    nodes = [_mesh("1ROAD_main", *road, 0, renderable=False),      # physics surface
             _mesh("road_visual", *road, 0),
             _mesh("2GRASS_left", *strip([((40, -0.05, s), (6, -0.05, s)) for s in (0, 20, 40)]), 1),
             _mesh("tree_01", *box(9, 3, 50, 2, 6, 2), 2),
             _mesh("tree_far_lod", *box(9, 3, 50, 2, 6, 2), 2, lod_in=100.0),
             _mesh("streetlamp_A", *box(-8, 3, 60, 0.3, 6, 0.3), 3),
             _mesh("streetlamp_B", *box(-8, 3, 90, 0.3, 6, 0.3), 3),
             _mesh("3WALL_right", *box(-6.5, 0.5, 100, 0.4, 1.0, 40), 4, renderable=False),
             _mesh("building_far", *box(60, 5, 180, 10, 10, 10), 4)]
    nodes += [_dummy("AC_START_0", 0, (0.0, 0.0, 6.0)), _dummy("AC_PIT_0", 0, (3.0, 0.0, 12.0)),
              _dummy("AC_START_1", 1, (-2.0, 0.0, 8.0)),
              _mesh("AC_START_1", *box(-2, 0.5, 8, 1, 1, 1), 4)]
    return nodes, 12


def overhead_nodes():
    deck = strip([((s, 10.0, 104.0), (s, 10.0, 96.0)) for s in (-20, 0, 20)])  # bridge across the road
    roof = road_strip(20.0, 36.0, lift=5.0)
    return [_mesh("1ROAD_bridge", *deck, 0), _mesh("tunnel_roof", *roof, 4)], 2


def ai_bytes(step=2.0):
    count = int(LENGTH / step) + 1
    data = struct.pack("<4i", 7, count, 60000, 0)
    for i in range(count):
        s = i * step
        data += struct.pack("<4fi", 0.0, height(s), s, s, i)
    data += struct.pack("<i", count)
    for _ in range(count):
        values = [0.0] * 18
        values[0], values[5], values[6] = 30.0, HALF_WIDTH, HALF_WIDTH
        data += struct.pack("<18f", *values)
    return data


def track(root, name="apx_test_track", protected=False):
    """Two layouts, "full" and "short"; returns the Assetto Corsa root."""
    root = Path(root)
    folder = root / "content" / "tracks" / name
    folder.mkdir(parents=True)
    write_kn5(folder / "main.kn5", *main_nodes(), protected=protected)
    write_kn5(folder / "overhead.kn5", *overhead_nodes())
    for ident, files in (("full", ["main.kn5", "overhead.kn5"]), ("short", ["main.kn5"])):
        (folder / f"models_{ident}.ini").write_text("".join(
            f"[MODEL_{i}]\nFILE={f}\nPOSITION=0,0,0\nROTATION=0,0,0\n\n" for i, f in enumerate(files)))
        (folder / "ui" / ident).mkdir(parents=True)
        (folder / "ui" / ident / "ui_track.json").write_text(
            '{"name": "Test Hill - %s", "length": "200", "country": "Nowhere", "description": "raw\nnewline",}'
            % ident)
        (folder / ident / "ai").mkdir(parents=True)
        (folder / ident / "data").mkdir()
        (folder / ident / "ai" / "fast_lane.ai").write_bytes(ai_bytes())
        (folder / ident / "data" / "surfaces.ini").write_text(
            "[SURFACE_0]\nKEY=ROAD\nIS_VALID_TRACK=1\n[SURFACE_1]\nKEY=GRASS\nIS_VALID_TRACK=0\n")
    (folder / "ui" / "full" / "preview.png").write_bytes(png(64))
    (root / "content" / "cars").mkdir(parents=True, exist_ok=True)
    return root
