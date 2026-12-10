# SPDX-License-Identifier: GPL-3.0-or-later
"""ForzaTech material instances/materialbins and swatchbin textures (no bpy).

Layouts from Doliman100/ForzaTech-extraction-tools (GPL-3.0) and
ForzaTechStudio (MIT). See THIRD_PARTY_NOTICES.md.
"""
import struct
from dataclasses import dataclass, field

from .bundle import Bundle, FormatError, Reader
from .param_names import BY_HASH


@dataclass
class Material:
    name: str = ""
    parent: str = ""        # materialbin game path
    chain: list = field(default_factory=list)
    params: dict = field(default_factory=dict)    # name (or hex hash) -> value
    textures: dict = field(default_factory=dict)  # name -> game path


def _parameters(blob, material):
    r = blob.reader()
    count = r.u16() if blob.at_least(2, 1) else r.u8()
    for _ in range(count):
        major, minor = r.u8(), r.u8()
        key = r.u32()
        name = BY_HASH.get(key, f"0x{key:08X}")
        if (major, minor) >= (3, 1) and r.u8():
            r.skip(4)
        kind = r.u8()
        if major >= 3:
            r.skip(16)  # guid
        if kind in (0, 5, 9, 12):  # 12 is new in FH6
            material.params[name] = r.unpack("<4f")
        elif kind == 1:
            material.params[name] = r.unpack("<4f")
        elif kind == 2:
            material.params[name] = r.f32()
        elif kind == 4:
            material.params[name] = r.s32()
        elif kind == 3:
            material.params[name] = r.u32() != 0
        elif kind == 6:
            path = r.string7()
            if major >= 2:
                r.skip(4)  # path hash
            if path:
                material.textures[name] = path
        elif kind == 7:
            r.skip(8)
            if major >= 1 and minor >= 1:
                r.skip(4)
            if (major, minor) >= (3, 2):
                r.skip(4)  # mip LOD bias, seen in FH6 (3.4)
        elif kind == 8:
            r.skip(16 * r.u32())  # RGBA stops
        elif kind == 11:
            material.params[name] = r.unpack("<2f")
            if major == 1:
                r.skip(8)
        else:
            raise FormatError(f"unknown shader parameter type {kind}")


def parse_material(data, resolve, name="", _depth=0):
    """Parse a material bundle, following the parent chain through `resolve(path)`.

    Parent parameters are inherited and overridden by children.
    """
    bundle = Bundle(data)
    material = Material(name=name)
    parent_blob = bundle.first("MATI") or bundle.first("MATL")
    if parent_blob is not None:
        path = parent_blob.reader().string7()
        if path and _depth < 6:
            material.parent = path
            parent_data = resolve(path)
            if parent_data is not None:
                parent = parse_material(parent_data, resolve, name, _depth + 1)
                material.params.update(parent.params)
                material.textures.update(parent.textures)
                material.chain = [path] + parent.chain
            else:
                material.chain = [path]
    for tag in ("DFPR", "MTPR"):  # defaults first, then instance values
        blob = bundle.first(tag)
        if blob is not None:
            _parameters(blob, material)
    return material


# swatchbin "encoding" -> (DXGI linear, DXGI sRGB, bytes per 4x4 block or 0)
_ENCODINGS = {
    0: (71, 72, 8), 1: (74, 75, 16), 2: (77, 78, 16), 3: (80, 80, 8), 4: (81, 81, 8),
    5: (83, 83, 16), 6: (84, 84, 16), 7: (95, 95, 16), 8: (96, 96, 16),
    9: (98, 99, 16), 13: (28, 29, 0),
}


@dataclass
class Texture:
    width: int
    height: int
    mips: int
    dxgi: int
    srgb: bool
    data: bytes

    def to_dds(self, max_size=0):
        """Serialise as a DX10 DDS, optionally dropping mips above `max_size`."""
        w, h, mips, offset = self.width, self.height, self.mips, 0
        block = next((b for lin, s, b in _ENCODINGS.values() if self.dxgi in (lin, s)), 0)

        def level_size(w, h):
            if block:
                return max(1, (w + 3) // 4) * max(1, (h + 3) // 4) * block
            return w * h * 4

        while max_size and mips > 1 and max(w, h) > max_size:
            offset += level_size(w, h)
            w, h, mips = max(1, w // 2), max(1, h // 2), mips - 1
        pitch = level_size(w, h) if block else w * 4
        flags = 0x1 | 0x2 | 0x4 | 0x1000 | (0x80000 if block else 0x8) | (0x20000 if mips > 1 else 0)
        header = struct.pack("<4s7I44x", b"DDS ", 124, flags, h, w, pitch, 1, mips)
        header += struct.pack("<2I4s5I", 32, 0x4, b"DX10", 0, 0, 0, 0, 0)
        header += struct.pack("<5I", 0x1000 | (0x400008 if mips > 1 else 0), 0, 0, 0, 0)
        payload, dxgi = bytes(self.data[offset:]), self.dxgi
        if dxgi in (81, 84):  # BC4/BC5 SNORM, which Blender cannot read
            payload, dxgi = snorm_to_unorm(payload), dxgi - 1
        header += struct.pack("<5I", dxgi, 3, 0, 1, 0)
        return header + payload


def snorm_to_unorm(data):
    """Rewrite signed BC4 blocks as unsigned: offsetting both endpoints keeps
    their ordering, so the per-texel indices stay valid."""
    out = bytearray(data[:len(data) // 8 * 8])
    for start in (0, 1):  # the two endpoint bytes of each 8-byte block
        out[start::8] = bytes(out[start::8]).translate(_FLIP_SIGN)
    return bytes(out)


_FLIP_SIGN = bytes(i ^ 0x80 for i in range(256))


def parse_swatchbin(data):
    bundle = Bundle(data)
    blob = bundle.first("TXCB")
    if blob is None or "TXCH" not in blob.metadata:
        raise FormatError("swatchbin has no texture content")
    r = Reader(blob.metadata["TXCH"])
    r.skip(8 + 16)
    width, height = r.u32(), r.u32()
    r.skip(6)
    mips = r.u8()
    r.skip(1)
    transcoding = r.u32()
    r.skip(4)
    colour_profile = r.u32()
    r.skip(12)
    encoding = r.u32()
    code = encoding if transcoding <= 1 else transcoding - 2
    if code not in _ENCODINGS:
        raise FormatError(f"unknown texture encoding {code}")
    linear, srgb, _ = _ENCODINGS[code]
    return Texture(width, height, max(1, mips), srgb if colour_profile else linear,
                   bool(colour_profile), bytes(blob.data))
