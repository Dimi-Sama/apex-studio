# SPDX-License-Identifier: GPL-3.0-or-later
"""Texture sizes, identity and cheap downscaling of DDS files (no bpy)."""
import hashlib
import struct

_BLOCKS = {b"DXT1": 8, b"DXT2": 16, b"DXT3": 16, b"DXT4": 16, b"DXT5": 16, b"ATI1": 8, b"ATI2": 16,
           b"BC4U": 8, b"BC4S": 8, b"BC5U": 16, b"BC5S": 16}
# DXGI formats of the DX10 extension: block size of the compressed ones
_DXGI = {70: 8, 71: 8, 72: 8, 73: 16, 74: 16, 75: 16, 76: 16, 77: 16, 78: 16, 79: 8, 80: 8, 81: 8,
         82: 16, 83: 16, 84: 16, 94: 16, 95: 16, 96: 16, 97: 16, 98: 16, 99: 16}


def identity(data):
    """Equal files get the equal key, without hashing hundreds of megabytes."""
    h = hashlib.blake2b(digest_size=12)
    size = len(data)
    h.update(size.to_bytes(8, "little"))
    h.update(data[:65536])
    h.update(data[size // 2: size // 2 + 4096])
    h.update(data[max(0, size - 4096):])
    return h.hexdigest()


def dimensions(head):
    """(width, height) from the first bytes of a DDS, PNG, BMP, JPEG or TGA."""
    head = bytes(head[:65536])
    if head[:4] == b"DDS " and len(head) >= 20:
        height, width = struct.unpack_from("<2I", head, 12)
        return width, height
    if head[:8] == b"\x89PNG\r\n\x1a\n" and len(head) >= 24:
        return struct.unpack_from(">2I", head, 16)
    if head[:2] == b"BM" and len(head) >= 26:
        width, height = struct.unpack_from("<2i", head, 18)
        return width, abs(height)
    if head[:2] == b"\xff\xd8":
        at = 2
        while at + 9 < len(head):
            if head[at] != 0xFF:
                break
            marker, size = head[at + 1], struct.unpack_from(">H", head, at + 2)[0]
            if marker in (0xC0, 0xC1, 0xC2, 0xC3):
                height, width = struct.unpack_from(">2H", head, at + 5)
                return width, height
            at += 2 + size
        return 0, 0
    if len(head) >= 18 and head[2] in (1, 2, 3, 9, 10, 11):
        return struct.unpack_from("<2H", head, 12)
    return 0, 0


def memory(width, height, limit=0):
    """Approximate GPU bytes of an RGBA8 image with mipmaps, after the limit."""
    while limit and max(width, height) > limit:
        width, height = max(1, width // 2), max(1, height // 2)
    return int(width * height * 4 * 4 / 3)


def shrink_dds(data, limit):
    """Drop the largest mip levels until the image fits `limit`. Returns new
    bytes, or None when it already fits or cannot be done this way."""
    if limit <= 0 or len(data) < 128 or bytes(data[:4]) != b"DDS ":
        return None
    header = bytearray(data[:128])
    height, width = struct.unpack_from("<2I", header, 12)
    mips = struct.unpack_from("<I", header, 28)[0]
    if max(width, height) <= limit or mips < 2 or struct.unpack_from("<I", header, 112)[0]:
        return None  # fits, has no mip chain, or is a cube or volume map
    fourcc = bytes(header[84:88])
    extra, block, bits = 0, 0, 0
    if fourcc == b"DX10":
        if len(data) < 148:
            return None
        extra = 20
        fmt = struct.unpack_from("<I", data, 128)[0]
        block = _DXGI.get(fmt, 0)
        bits = 32 if fmt in (27, 28, 29, 87, 88, 90, 91) else 0
    elif struct.unpack_from("<I", header, 80)[0] & 0x4:
        block = _BLOCKS.get(fourcc, 0)
    else:
        bits = struct.unpack_from("<I", header, 88)[0]
    if not block and (not bits or bits % 8):
        return None

    def level(w, h):
        if block:
            return max(1, (w + 3) // 4) * max(1, (h + 3) // 4) * block
        return w * h * bits // 8

    skip, dropped, w, h = 0, 0, width, height
    while max(w, h) > limit and dropped < mips - 1:
        skip += level(w, h)
        w, h, dropped = max(1, w // 2), max(1, h // 2), dropped + 1
    if 128 + extra + skip >= len(data):
        return None
    struct.pack_into("<2I", header, 12, h, w)
    struct.pack_into("<I", header, 20, level(w, h) if block else w * bits // 8)
    struct.pack_into("<I", header, 28, mips - dropped)
    return bytes(header) + bytes(data[128:128 + extra]) + bytes(data[128 + extra + skip:])
