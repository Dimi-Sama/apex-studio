"""Tiny synthetic game files built in code (no proprietary data)."""
import json
import math
import struct
from pathlib import Path

from apex_studio.importers.assetto_corsa import kn5


def _s(text):
    raw = text.encode()
    return struct.pack("<i", len(raw)) + raw


def _box(cx, cy, cz, sx, sy, sz):
    verts = [(cx + dx * sx / 2, cy + dy * sy / 2, cz + dz * sz / 2)
             for dx in (-1, 1) for dy in (-1, 1) for dz in (-1, 1)]
    quads = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    tris = [i for q in quads for i in (q[0], q[1], q[2], q[0], q[2], q[3])]
    return verts, tris


def _cylinder(radius, width, segments=32):
    """Tyre shape: axis along X."""
    verts, tris = [], []
    for x in (-width / 2, width / 2):
        verts += [(x, radius * math.cos(2 * math.pi * i / segments), radius * math.sin(2 * math.pi * i / segments))
                  for i in range(segments)]
    for i in range(segments):
        j = (i + 1) % segments
        tris += [i, j, j + segments, i, j + segments, i + segments]
    return verts, tris


def _mesh_node(name, shape, material):
    verts, tris = shape
    out = struct.pack("<i", 2) + _s(name) + struct.pack("<iBBBB", 0, 1, 1, 1, 0)
    out += struct.pack("<i", len(verts))
    for v in verts:
        out += struct.pack("<11f", *v, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0)
    out += struct.pack("<i", len(tris)) + struct.pack(f"<{len(tris)}H", *tris)
    out += struct.pack("<iiff", material, 0, 0.0, 0.0) + struct.pack("<4f", 0, 0, 0, 10) + b"\x01"
    return out


def _dummy(name, children, translate=(0, 0, 0)):
    m = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, *translate, 1]
    return struct.pack("<i", 1) + _s(name) + struct.pack("<iB", children, 1) + struct.pack("<16f", *m)


def kn5_car(path):
    """A box car in KN5 space (Y up, +Z forward, +X left)."""
    materials = [("car_paint", "ksPerPixelReflection"), ("tyre", "ksTyres")]
    data = kn5.MAGIC + struct.pack("<ii", 6, 0) + struct.pack("<i", 0)
    data += struct.pack("<i", len(materials))
    for name, shader in materials:
        data += _s(name) + _s(shader) + struct.pack("<BBi", 0, 0, 0) + struct.pack("<i", 0) + struct.pack("<i", 0)
    nodes = [_mesh_node("body", _box(0, 0.65, 0, 1.6, 0.6, 3.8), 0)]
    for tag, x, z in (("LF", 0.75, 1.25), ("RF", -0.75, 1.25), ("LR", 0.75, -1.25), ("RR", -0.75, -1.25)):
        nodes.append(_dummy(f"WHEEL_{tag}", 1, (x, 0.31, z)))
        nodes.append(_mesh_node(f"tyre_{tag}", _cylinder(0.31, 0.22), 1))
    data += _dummy("root", 5) + b"".join(nodes)
    Path(path).write_bytes(data)


def ac_car_folder(root, car_id="ks_test", name="Test Roadster", brand="Testa", year=1999, skins=("red", "blue")):
    folder = Path(root) / car_id
    (folder / "ui").mkdir(parents=True)
    (folder / "ui" / "ui_car.json").write_text(json.dumps({"name": f"{brand} {name}", "brand": brand, "year": year}))
    for skin in skins:
        (folder / "skins" / skin).mkdir(parents=True)
    kn5_car(folder / f"{car_id}.kn5")
    return folder


def steam_library(root, appid, folder, flags=4, cars=None):
    apps = Path(root) / "steamapps"
    game = apps / "common" / folder
    game.mkdir(parents=True)
    (apps / f"appmanifest_{appid}.acf").write_text(
        f'"AppState"\n{{\n "appid" "{appid}"\n "StateFlags" "{flags}"\n "installdir" "{folder}"\n "buildid" "1"\n}}\n')
    if cars:
        (game / cars).mkdir(parents=True)
    return game
