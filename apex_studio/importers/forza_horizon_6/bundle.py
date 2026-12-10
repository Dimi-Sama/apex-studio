# SPDX-License-Identifier: GPL-3.0-or-later
"""ForzaTech 'Grub' bundle container (modelbin, swatchbin, materialbin).

Layout based on Doliman100/ForzaTech-extraction-tools (GPL-3.0).
Pure Python: no bpy.
"""
import struct


class FormatError(ValueError):
    pass


class Reader:
    """Bounds-checked little-endian cursor over a bytes-like object."""

    def __init__(self, data, pos=0):
        self.data = memoryview(data)
        self.pos = pos

    def unpack(self, fmt):
        size = struct.calcsize(fmt)
        if self.pos < 0 or self.pos + size > len(self.data):
            raise FormatError(f"unexpected end of data at offset {self.pos}")
        values = struct.unpack_from(fmt, self.data, self.pos)
        self.pos += size
        return values

    def u8(self):
        return self.unpack("<B")[0]

    def u16(self):
        return self.unpack("<H")[0]

    def s16(self):
        return self.unpack("<h")[0]

    def u32(self):
        return self.unpack("<I")[0]

    def s32(self):
        return self.unpack("<i")[0]

    def u64(self):
        return self.unpack("<Q")[0]

    def f32(self):
        return self.unpack("<f")[0]

    def skip(self, n):
        self.pos += n

    def raw(self, n):
        if n < 0 or self.pos + n > len(self.data):
            raise FormatError(f"block of {n} bytes overruns data at offset {self.pos}")
        out = self.data[self.pos:self.pos + n]
        self.pos += n
        return out

    def string(self):
        n = self.u32()
        return bytes(self.raw(n)).decode("utf-8", "replace")

    def string7(self):
        n = shift = 0
        while True:
            b = self.u8()
            n |= (b & 0x7F) << shift
            if not b & 0x80:
                break
            shift += 7
            if shift > 28:
                raise FormatError("bad 7-bit length")
        return bytes(self.raw(n)).decode("utf-8", "replace")


class Blob:
    def __init__(self, tag, major, minor, data, metadata):
        self.tag = tag
        self.major = major
        self.minor = minor
        self.data = data
        self.metadata = metadata  # tag -> memoryview

    def at_least(self, major, minor):
        return (self.major, self.minor) >= (major, minor)

    def reader(self):
        return Reader(self.data)

    def name(self):
        m = self.metadata.get("Name")
        return bytes(m).split(b"\0")[0].decode("utf-8", "replace") if m is not None else ""

    def ident(self):
        m = self.metadata.get("Id  ")
        return struct.unpack_from("<i", m)[0] if m is not None else None


def _tag(value):
    return value.to_bytes(4, "big").decode("latin-1")


class Bundle:
    def __init__(self, data):
        data = memoryview(data)
        r = Reader(data)
        if _tag(r.u32()) != "Grub":
            raise FormatError("not a Grub bundle")
        self.major, self.minor = r.u8(), r.u8()
        count = r.u16()
        r.skip(8)
        if (self.major, self.minor) >= (1, 1):
            count = r.u32()
        if count > 200_000:
            raise FormatError(f"implausible blob count {count}")
        self.blobs = {}
        for _ in range(count):
            tag = _tag(r.u32())
            major, minor = r.u8(), r.u8()
            meta_count = r.u16()
            meta_off, data_off, data_size = r.u32(), r.u32(), r.u32()
            r.skip(4)
            if data_off + data_size > len(data):
                raise FormatError(f"blob {tag} overruns file (truncated download?)")
            metadata = {}
            for i in range(meta_count):
                entry = Reader(data, meta_off + i * 8)
                mtag = _tag(entry.u32())
                version_size = entry.u16()
                offset = entry.u16()
                size = version_size >> 4
                start = meta_off + i * 8 + offset
                metadata[mtag] = data[start:start + size]
            blob = Blob(tag, major, minor, data[data_off:data_off + data_size], metadata)
            self.blobs.setdefault(tag, []).append(blob)

    def all(self, tag):
        return self.blobs.get(tag, [])

    def first(self, tag):
        found = self.blobs.get(tag)
        return found[0] if found else None
