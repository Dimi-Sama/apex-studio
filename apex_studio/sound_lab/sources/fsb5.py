# SPDX-License-Identifier: GPL-3.0-or-later
"""Reader for the PCM sample tables of plain (unencrypted) FMOD banks (no bpy).

Only the raw samples are read. A bank's event graph (which sample plays at which
RPM, with what automation and mix) is not interpreted. Compressed codecs and
encrypted banks are reported as unsupported, never worked around.
"""
import mmap
import struct
from dataclasses import dataclass

import numpy as np

CODECS = {1: "PCM8", 2: "PCM16", 3: "PCM24", 4: "PCM32", 5: "PCMFLOAT", 6: "GCADPCM", 7: "IMAADPCM",
          10: "XMA", 11: "MPEG", 15: "VORBIS", 16: "FADPCM", 17: "OPUS"}
RATES = {1: 8000, 2: 11000, 3: 11025, 4: 16000, 5: 22050, 6: 24000, 7: 32000, 8: 44100, 9: 48000, 10: 96000}


class BankError(Exception):
    pass


@dataclass
class Sample:
    name: str
    rate: int
    channels: int
    frames: int
    offset: int       # byte offset of the data inside the bank file
    size: int
    codec: str
    loop: tuple | None = None


def _bank_table(data, at):
    version, count, header_size, name_size, data_size, mode = struct.unpack_from("<6I", data, at + 4)
    if version != 1 or not 0 < count < 20000:
        raise BankError("unrecognised sample table (protected or newer format)")
    codec = CODECS.get(mode, f"codec {mode}")
    pos = at + 0x3C
    names_at = pos + header_size
    data_at = names_at + name_size
    samples = []
    for _ in range(count):
        raw = struct.unpack_from("<Q", data, pos)[0]
        pos += 8
        more, rate_index = raw & 1, (raw >> 1) & 0xF
        channels = ((raw >> 5) & 1) + 1
        offset = ((raw >> 6) & 0xFFFFFFF) * 16
        frames = (raw >> 34) & 0x3FFFFFFF
        rate, loop = RATES.get(rate_index, 0), None
        while more:
            chunk = struct.unpack_from("<I", data, pos)[0]
            pos += 4
            more, size, kind = chunk & 1, (chunk >> 1) & 0xFFFFFF, (chunk >> 25) & 0x7F
            if kind == 1:
                channels = data[pos]
            elif kind == 2:
                rate = struct.unpack_from("<I", data, pos)[0]
            elif kind == 3 and size >= 8:
                loop = struct.unpack_from("<II", data, pos)
            pos += size
        samples.append(Sample("", rate, channels, frames, offset, 0, codec, loop))
    for i, sample in enumerate(samples):
        end = samples[i + 1].offset if i + 1 < len(samples) else data_size
        sample.size = max(0, end - sample.offset)
        sample.offset += data_at
        if name_size:
            start = names_at + struct.unpack_from("<I", data, names_at + 4 * i)[0]
            sample.name = bytes(data[start:data.find(b"\0", start)]).decode("utf-8", "replace")
        else:
            sample.name = f"sample_{i:03d}"
    return samples


def list_samples(path):
    """All samples of every sample table in a bank file."""
    with open(path, "rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as data:
        if data[:4] != b"RIFF" and data[:4] != b"FSB5":
            raise BankError("not an FMOD bank (it may be encrypted)")
        out, at = [], data.find(b"FSB5")
        while at >= 0:
            out += _bank_table(data, at)
            at = data.find(b"FSB5", at + 0x3C)
        if not out:
            raise BankError("no readable sample table (the bank may be encrypted)")
        return out


def read_pcm(path, sample):
    """Sample data as float32 (frames, channels)."""
    with open(path, "rb") as f:
        f.seek(sample.offset)
        raw = f.read(sample.size)
    if sample.codec == "PCM16":
        data = np.frombuffer(raw[:len(raw) // 2 * 2], "<i2").astype(np.float32) / 32768.0
    elif sample.codec == "PCMFLOAT":
        data = np.frombuffer(raw[:len(raw) // 4 * 4], "<f4").astype(np.float32)
    elif sample.codec == "PCM8":
        data = np.frombuffer(raw, "i1").astype(np.float32) / 128.0
    else:
        raise BankError(f"{sample.name}: {sample.codec} is not supported")
    usable = min(len(data) // sample.channels, sample.frames)
    return data[:usable * sample.channels].reshape(-1, sample.channels).copy()
