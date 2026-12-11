# SPDX-License-Identifier: GPL-3.0-or-later
"""Independent reader for Assetto Corsa KN5 model files (numpy, no bpy).

Encrypted or otherwise protected files are reported as unsupported; no attempt
is made to work around protection.
"""
import struct
from dataclasses import dataclass, field

import numpy as np

MAGIC = b"sc6969"


class Kn5Error(ValueError):
    pass


@dataclass
class Kn5Material:
    name: str
    shader: str
    blend: int
    alpha_tested: bool
    props: dict = field(default_factory=dict)     # name -> (a, b2, c3, d4)
    textures: dict = field(default_factory=dict)  # sampler -> texture name

    def value(self, name, default=0.0):
        p = self.props.get(name)
        return p[0] if p else default

    def color(self, name, default=(0.0, 0.0, 0.0)):
        p = self.props.get(name)
        return p[2] if p else default


@dataclass
class Kn5Node:
    name: str
    parent: int
    matrix: np.ndarray            # world transform, row-vector convention
    positions: np.ndarray | None = None
    normals: np.ndarray | None = None
    uvs: np.ndarray | None = None
    triangles: np.ndarray | None = None
    material: int = -1
    active: bool = True
    renderable: bool = True
    transparent: bool = False
    lod_in: float = 0.0
    lod_out: float = 0.0
    kind: int = 1                 # 1 dummy, 2 static mesh, 3 skinned mesh
    vertex_count: int = 0
    triangle_count: int = 0
    center: tuple = (0.0, 0.0, 0.0)   # bounding sphere, model space
    radius: float = 0.0
    spans: tuple = ()             # (vertex offset, vertex bytes, index offset, index bytes)


@dataclass
class Kn5:
    version: int
    textures: dict   # name -> bytes
    materials: list
    nodes: list
    texture_spans: dict = field(default_factory=dict)  # name -> (offset, size)

    def path(self, index):
        names = []
        while index >= 0:
            names.append(self.nodes[index].name)
            index = self.nodes[index].parent
        return names[::-1]


class _R:
    def __init__(self, data):
        self.d = memoryview(data)
        self.p = 0

    def raw(self, n):
        if n < 0 or self.p + n > len(self.d):
            raise Kn5Error(f"truncated or protected file (offset {self.p})")
        out = self.d[self.p:self.p + n]
        self.p += n
        return out

    def unpack(self, fmt):
        return struct.unpack(fmt, self.raw(struct.calcsize(fmt)))

    def i32(self):
        return self.unpack("<i")[0]

    def u8(self):
        return self.raw(1)[0]

    def f32(self):
        return self.unpack("<f")[0]

    def string(self):
        n = self.i32()
        if not 0 <= n <= 4096:
            raise Kn5Error(f"bad string length {n} (offset {self.p})")
        return bytes(self.raw(n)).decode("utf-8", "replace")

    def count(self, limit):
        n = self.i32()
        if not 0 <= n <= limit:
            raise Kn5Error(f"implausible element count {n} (offset {self.p})")
        return n


PROTECTION_MARK = b"__AC_SHADERS_PATCH_KN5ENC"


def is_protected(data):
    """True for a KN5 encrypted by Custom Shaders Patch: its visible geometry
    and textures are decoys. Such files are refused, never decoded."""
    return PROTECTION_MARK in bytes(data[-64:])


def parse(data, geometry=True, keep_textures=True, want=None):
    """Read a KN5. `geometry=False` indexes it only (counts, bounds, byte spans);
    `want(node)` decodes just the meshes it accepts. `data` may be an mmap."""
    r = _R(data)
    if bytes(r.raw(6)) != MAGIC:
        raise Kn5Error("not a KN5 file (wrong signature)")
    version = r.i32()
    if not 1 <= version <= 6:
        raise Kn5Error(f"unsupported KN5 version {version}")
    if version > 5:
        r.i32()

    textures, spans = {}, {}
    for _ in range(r.count(4096)):
        kind = r.i32()
        if kind == 0:
            continue
        name = r.string()
        size = r.i32()
        spans[name] = (r.p, size)
        blob = r.raw(size)
        textures[name] = bytes(blob) if keep_textures else b""

    materials = []
    for _ in range(r.count(4096)):
        name, shader = r.string(), r.string()
        blend, tested = r.u8(), bool(r.u8())
        if version > 4:
            r.i32()  # depth mode
        mat = Kn5Material(name, shader, blend, tested)
        for _ in range(r.count(256)):
            prop = r.string()
            v = r.unpack("<10f")
            mat.props[prop] = (v[0], v[1:3], v[3:6], v[6:10])
        for _ in range(r.count(64)):
            sampler = r.string()
            r.i32()
            mat.textures[sampler] = r.string()
        materials.append(mat)

    nodes = []
    identity = np.eye(4)

    def read_node(parent, depth):
        if depth > 128 or len(nodes) > 100_000:
            raise Kn5Error("node hierarchy too deep")
        kind = r.i32()
        name = r.string()
        children = r.count(100_000)
        active = bool(r.u8())
        world = nodes[parent].matrix if parent >= 0 else identity
        node = Kn5Node(name, parent, world, active=active, kind=kind)
        if kind == 1:
            local = np.array(r.unpack("<16f"), dtype=np.float64).reshape(4, 4)
            node.matrix = local @ world
        elif kind in (2, 3):
            r.u8()  # cast shadows
            visible = bool(r.u8())
            node.transparent = bool(r.u8())
            stride = 44
            if kind == 3:
                for _ in range(r.count(4096)):
                    r.string()
                    r.raw(64)
                stride = 76
            n = r.count(4_000_000)
            vertex_at = r.p
            vbuf = r.raw(n * stride)
            ni = r.count(24_000_000)
            index_at = r.p
            ibuf = r.raw(ni * 2)
            node.vertex_count, node.triangle_count = n, ni // 3
            node.spans = (vertex_at, n * stride, index_at, ni * 2)
            node.material = r.i32()
            r.i32()  # layer
            node.lod_in, node.lod_out = r.f32(), r.f32()
            renderable = True
            if kind == 2:
                x, y, z, radius = r.unpack("<4f")
                renderable = bool(r.u8())
                centre = np.array((x, y, z, 1.0)) @ world
                scale = float(np.linalg.norm(world[:3, :3], axis=1).max())
                node.center, node.radius = tuple(float(v) for v in centre[:3]), radius * scale
            node.renderable = visible and renderable
            if geometry and n and (want is None or want(node)):
                v = np.frombuffer(vbuf, dtype="<f4").reshape(n, stride // 4)
                pos = v[:, 0:3].astype(np.float64)
                nrm = v[:, 3:6].astype(np.float64)
                if kind == 2:  # skinned vertices are already in model space
                    pos = pos @ world[:3, :3] + world[3, :3]
                    nrm = nrm @ world[:3, :3]
                length = np.linalg.norm(nrm, axis=1, keepdims=True)
                node.positions = pos
                node.normals = nrm / np.where(length > 1e-8, length, 1)
                node.uvs = v[:, 6:8].astype(np.float64)
                idx = np.frombuffer(ibuf, dtype="<u2").astype(np.int64)
                idx = idx[:len(idx) // 3 * 3].reshape(-1, 3)
                if len(idx) and idx.max() >= n:
                    raise Kn5Error(f"{name}: index out of range")
                node.triangles = idx
        else:
            raise Kn5Error(f"unknown node class {kind} (offset {r.p})")
        nodes.append(node)
        index = len(nodes) - 1
        for _ in range(children):
            read_node(index, depth + 1)

    read_node(-1, 0)
    return Kn5(version, textures, materials, nodes, spans)
