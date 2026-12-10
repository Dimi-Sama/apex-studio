# SPDX-License-Identifier: GPL-3.0-or-later
"""ForzaTech .modelbin geometry parser (numpy, no bpy).

Binary layout from Doliman100/ForzaTech-extraction-tools (GPL-3.0).
All returned data stays in ForzaTech space (left-handed, Y up, +Z forward).
"""
from dataclasses import dataclass, field

import numpy as np

from .bundle import Bundle, FormatError

# DXGI formats used by car meshes -> byte size
FORMAT_SIZE = {2: 16, 6: 12, 10: 8, 13: 8, 16: 8, 24: 4, 28: 4, 34: 4, 35: 4, 37: 4}


@dataclass
class Bone:
    name: str
    parent: int
    matrix: np.ndarray  # 4x4 row-vector convention, model space


@dataclass
class SubMesh:
    name: str
    material: int
    bone: int
    lod_flags: int
    render_pass: int
    positions: np.ndarray  # (n, 3)
    normals: np.ndarray | None
    uvs: list  # list of (n, 2) per TEXCOORD index, or None
    colors: np.ndarray | None
    triangles: np.ndarray  # (m, 3) winding as stored
    morph_pos: np.ndarray | None = None  # (n, targets, 3)
    morph_nrm: np.ndarray | None = None
    morph_weight_index: np.ndarray | None = None  # (n, targets)

    def morphed(self, weights):
        """Positions with morph target weights applied (wheel/tyre sizing)."""
        if self.morph_pos is None or weights is None:
            return self.positions
        w = np.zeros(max(int(self.morph_weight_index.max()) + 1, len(weights)))
        w[:len(weights)] = weights
        return self.positions + (self.morph_pos * w[self.morph_weight_index][..., None]).sum(axis=1)


@dataclass
class MaterialSlot:
    name: str
    data: memoryview  # nested material-instance bundle


@dataclass
class Model:
    bones: list = field(default_factory=list)
    meshes: list = field(default_factory=list)
    materials: dict = field(default_factory=dict)
    warnings: list = field(default_factory=list)

    def bone(self, name):
        for b in self.bones:
            if b.name == name:
                return b
        return None


def _skeleton(blob):
    r = blob.reader()
    bones = []
    for _ in range(r.u16()):
        name = r.string()
        parent, _child, _next = r.s16(), r.s16(), r.s16()
        matrix = np.array(r.unpack("<16f"), dtype=np.float64).reshape(4, 4)
        if 0 <= parent < len(bones):
            matrix = matrix @ bones[parent].matrix
        bones.append(Bone(name, parent, matrix))
    return bones


def _vertex_layout(blob):
    """Return [(semantic, slot, format, offset_within_slot)]."""
    r = blob.reader()
    names = [r.string() for _ in range(r.u16())]
    offsets = {}
    elements = []
    for _ in range(r.u16()):
        name_index, semantic_index, slot = r.u16(), r.u16(), r.u16()
        r.skip(2)
        fmt = r.u32()
        r.skip(8)
        size = FORMAT_SIZE.get(fmt)
        if size is None:
            raise FormatError(f"unsupported vertex element format {fmt}")
        offset = offsets.get(slot, 0)
        elements.append((f"{names[name_index]}{semantic_index}", slot, fmt, offset))
        offsets[slot] = offset + size
    return elements


def _buffer(blob):
    r = blob.reader()
    length, size = r.u32(), r.u32()
    stride = r.u16()
    r.skip(2)
    fmt = 0
    start = 0xC
    if blob.at_least(1, 0):
        fmt = r.u32()
        start = 0x10
    if start + size > len(blob.data):
        raise FormatError("vertex/index buffer overruns blob")
    return length, stride, fmt, blob.data[start:start + size]


def _mesh_header(blob):
    r = blob.reader()
    h = {"name": blob.name()}
    if blob.at_least(1, 13):
        r.skip(4)
    h["material"] = r.s16()
    if blob.at_least(1, 9):
        h["material"] = r.s16()
        r.skip(4)
    h["bone"] = r.s16()
    h["lod"] = r.u16()
    r.skip(2)
    h["pass"] = r.u16()
    r.skip(1)
    h["morphs"] = 0
    if blob.at_least(1, 2):
        r.u8()  # skinning element count
        h["morphs"] = r.u32() if blob.at_least(1, 10) else r.u8()
    if blob.at_least(1, 3):
        r.skip(1)
    r.skip(3)
    h["index_buffer"] = r.s32()
    r.skip(4)
    h["start_index"] = r.s32()
    h["base_vertex"] = r.s32()
    h["index_count"] = r.u32()
    r.skip(4)
    if blob.at_least(1, 6):
        r.skip(8)
        if blob.at_least(1, 11):
            r.skip(4 * r.u32())
    h["layout"] = r.u32()
    streams = {}
    for _ in range(r.u32()):
        ident, slot, stride, offset = r.unpack("<iiii")
        if blob.at_least(1, 12):
            r.skip(4)
        streams[slot] = (ident, stride, offset)
    h["streams"] = streams
    h["morph_buffer"] = -1
    if blob.at_least(1, 4):
        h["morph_buffer"], _skin = r.s32(), r.s32()
    constant_buffers = r.u32()
    h["constant_buffers"] = constant_buffers
    h["uv_transforms"] = [(0.0, 1.0, 0.0, 1.0)] * 5
    h["scale"], h["translate"] = (1.0, 1.0, 1.0), (0.0, 0.0, 0.0)
    if constant_buffers == 0:
        if blob.at_least(1, 1):
            r.skip(4)
        if blob.at_least(1, 5):
            h["uv_transforms"] = [r.unpack("<4f") for _ in range(5)]
        if blob.at_least(1, 8):
            h["scale"] = r.unpack("<4f")[:3]
            h["translate"] = r.unpack("<4f")[:3]
    return h


def _column(raw, stride, first, count, offset, dtype, width):
    """Read `width` values of `dtype` per vertex from an interleaved buffer."""
    item = np.dtype(dtype).itemsize * width
    begin = first * stride + offset
    end = begin + (count - 1) * stride + item
    if begin < 0 or end > len(raw):
        raise FormatError("vertex attribute outside buffer")
    window = np.frombuffer(raw, dtype=np.uint8, count=end - begin, offset=begin)
    index = np.arange(count)[:, None] * stride + np.arange(item)[None, :]
    return window[index].copy().view(dtype).reshape(count, width)


def _build_mesh(h, layout, index_buf, vbufs, morph_bufs):
    _, istride, _, idata = index_buf
    itype = np.uint32 if istride == 4 else np.uint16
    if (h["start_index"] + h["index_count"]) * istride > len(idata):
        raise FormatError("index range outside buffer")
    indices = np.frombuffer(idata, dtype=itype, count=h["index_count"],
                            offset=h["start_index"] * istride).astype(np.int64)
    indices = indices[:len(indices) // 3 * 3]
    if not len(indices):
        return None
    vmin, vmax = int(indices.min()), int(indices.max())
    count = vmax - vmin + 1
    first = vmin + h["base_vertex"]

    elements = {sem: (slot, fmt, off) for sem, slot, fmt, off in layout}

    def read(semantic, dtype, width):
        slot, _fmt, off = elements[semantic]
        ident, _, base = h["streams"][slot]
        _, stride, _, data = vbufs[ident]
        return _column(data, stride, first, count, base + off, dtype, width)

    slot, pfmt, _ = elements["POSITION0"]
    pos_w = None
    if pfmt == 13:
        p = np.maximum(read("POSITION0", "<i2", 4) / 32767.0, -1.0)
        pos_w = p[:, 3]
        positions = p[:, :3] * np.array(h["scale"]) + np.array(h["translate"])
    elif pfmt == 6:
        positions = read("POSITION0", "<f4", 3).astype(np.float64)
    else:
        raise FormatError(f"unsupported position format {pfmt}")

    normals = None
    if "NORMAL0" in elements:
        nfmt = elements["NORMAL0"][1]
        if nfmt == 37 and pos_w is not None:
            n = np.maximum(read("NORMAL0", "<i2", 2) / 32767.0, -1.0)
            normals = np.column_stack([pos_w, n])
        elif nfmt == 10:
            normals = read("NORMAL0", "<f2", 3).astype(np.float64)

    uvs = []
    for i in range(5):
        sem = f"TEXCOORD{i}"
        if sem not in elements or elements[sem][1] != 35:
            uvs.append(None)
            continue
        t = read(sem, "<u2", 2) / 65535.0
        ou, su, ov, sv = h["uv_transforms"][i]
        uvs.append(np.column_stack([t[:, 0] * su + ou, 1.0 - (t[:, 1] * sv + ov)]))

    colors = None
    if "COLOR0" in elements and elements["COLOR0"][1] == 28:
        colors = read("COLOR0", "u1", 4) / 255.0

    mesh = SubMesh(h["name"], h["material"], h["bone"], h["lod"], h["pass"],
                   positions, normals, uvs, colors,
                   (indices - vmin).reshape(-1, 3))

    targets = h["morphs"]
    if targets and h["morph_buffer"] in morph_bufs:
        _, mstride, mfmt, mdata = morph_bufs[h["morph_buffer"]]
        # per vertex: `targets` x (position delta xyz + weight index), then normals
        if mfmt == 10 and mstride >= targets * 8:
            m = _column(mdata, mstride, first, count, 0, "<f2", targets * 4)
            m = m.astype(np.float64).reshape(count, targets, 4)
            mesh.morph_pos = m[..., :3]
            mesh.morph_weight_index = np.clip(m[..., 3].astype(np.int64), 0, 255)
    return mesh


def parse(data, lod_mask=2, want_pass=0x10, strict=False):
    """Parse a modelbin. lod_mask bit0=LODS, bit1=LOD0, bit2=LOD1...

    Only meshes in the main render pass (`want_pass`) are returned.
    """
    bundle = Bundle(data)
    model = Model()
    skel = bundle.first("Skel")
    if skel is not None:
        model.bones = _skeleton(skel)
    for blob in bundle.all("MatI"):
        model.materials[blob.ident()] = MaterialSlot(blob.name(), blob.data)
    layouts = [_vertex_layout(b) for b in bundle.all("VLay")]
    mesh_blobs = bundle.all("Mesh")
    if not mesh_blobs:
        return model
    index_blobs = bundle.all("IndB")
    if not index_blobs:
        raise FormatError("model has meshes but no index buffer")
    index_buf = _buffer(index_blobs[0])
    vbufs = {b.ident(): _buffer(b) for b in bundle.all("VerB")}
    morph_bufs = {b.ident(): _buffer(b) for b in bundle.all("MBuf")}

    headers = []
    for blob in mesh_blobs:
        try:
            headers.append(_mesh_header(blob))
        except FormatError as exc:
            if strict:
                raise
            model.warnings.append(f"{blob.name()}: mesh header: {exc}")
    selected = [h for h in headers if h["lod"] & lod_mask and h["pass"] & want_pass]
    for h in selected:
        try:
            mesh = _build_mesh(h, layouts[h["layout"]], index_buf, vbufs, morph_bufs)
        except (FormatError, KeyError, IndexError, ValueError) as exc:
            if strict:
                raise
            model.warnings.append(f"{h['name']}: {exc!r}")
            continue
        if mesh is not None:
            model.meshes.append(mesh)
    return model
