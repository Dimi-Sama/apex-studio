# SPDX-License-Identifier: GPL-3.0-or-later
"""Small numpy-only signal tools: WAV files, resampling, filtering, analysis."""
import math
import struct
from pathlib import Path

import numpy as np

SOUND_SPEED = 343.0


def write_wav(path, data, rate=48000, bits=24):
    """data: float (n,) or (n, channels) in -1..1."""
    data = np.asarray(data, np.float32)
    if data.ndim == 1:
        data = data[:, None]
    if bits not in (16, 24):
        raise ValueError("Only 16 and 24 bit WAV are written.")
    full = 2 ** (bits - 1) - 1
    ints = np.round(np.clip(np.nan_to_num(data), -1.0, 1.0) * full).astype("<i4")
    if bits == 16:
        raw = ints.astype("<i2").tobytes()
    else:
        raw = ints.reshape(-1, 1).view(np.uint8)[:, :3].tobytes()
    channels, block = data.shape[1], data.shape[1] * bits // 8
    header = b"RIFF" + struct.pack("<I", 36 + len(raw)) + b"WAVEfmt "
    header += struct.pack("<IHHIIHH", 16, 1, channels, rate, rate * block, block, bits)
    header += b"data" + struct.pack("<I", len(raw))
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(header + raw)
    return path


def read_wav(path):
    """(float32 (n, channels), rate) of a PCM 8/16/24/32 or float WAV."""
    blob = Path(path).read_bytes()
    if blob[:4] != b"RIFF" or blob[8:12] != b"WAVE":
        raise ValueError(f"{Path(path).name}: not a WAV file")
    pos, fmt, data = 12, None, None
    while pos + 8 <= len(blob):
        tag, size = blob[pos:pos + 4], struct.unpack_from("<I", blob, pos + 4)[0]
        body = blob[pos + 8:pos + 8 + size]
        if tag == b"fmt " and len(body) >= 16:
            fmt = list(struct.unpack_from("<HHIIHH", body))
            if fmt[0] == 0xFFFE and len(body) >= 26:
                fmt[0] = struct.unpack_from("<H", body, 24)[0]
        elif tag == b"data":
            data = body
        pos += 8 + size + (size & 1)
    if fmt is None or data is None:
        raise ValueError(f"{Path(path).name}: incomplete WAV file")
    kind, channels, rate, bits = fmt[0], fmt[1], fmt[2], fmt[5]
    if not 1 <= channels <= 8 or not 4000 <= rate <= 384000:
        raise ValueError(f"{Path(path).name}: unsupported WAV layout")
    data = data[:len(data) - len(data) % (channels * max(1, bits // 8))]
    if kind == 3 and bits == 32:
        out = np.frombuffer(data, "<f4").astype(np.float32)
    elif kind == 1 and bits == 16:
        out = np.frombuffer(data, "<i2").astype(np.float32) / 32768
    elif kind == 1 and bits == 8:
        out = (np.frombuffer(data, np.uint8).astype(np.float32) - 128) / 128
    elif kind == 1 and bits == 32:
        out = np.frombuffer(data, "<i4").astype(np.float32) / 2147483648
    elif kind == 1 and bits == 24:
        raw = np.frombuffer(data, np.uint8).reshape(-1, 3)
        wide = np.zeros((len(raw), 4), np.uint8)
        wide[:, 1:] = raw
        out = wide.view("<i4")[:, 0].astype(np.float32) / 2147483648
    else:
        raise ValueError(f"{Path(path).name}: unsupported WAV encoding")
    return np.nan_to_num(out).reshape(-1, channels), rate


def resample(data, rate_from, rate_to):
    """Band limited resampling through the spectrum."""
    if rate_from == rate_to or not len(data):
        return data
    n = len(data)
    m = max(1, int(round(n * rate_to / rate_from)))
    spectrum = np.fft.rfft(data, axis=0)
    shape = (m // 2 + 1,) + spectrum.shape[1:]
    out = np.zeros(shape, complex)
    keep = min(len(spectrum), shape[0])
    out[:keep] = spectrum[:keep]
    return (np.fft.irfft(out, m, axis=0) * (m / n)).astype(np.float32)


def _size(n):
    return 1 << max(1, math.ceil(math.log2(n)))


def convolve(signal, kernel):
    """Causal convolution, same length as `signal`."""
    size = _size(len(signal) + len(kernel))
    out = np.fft.irfft(np.fft.rfft(signal, size) * np.fft.rfft(kernel, size), size)
    return out[:len(signal)].astype(np.float32)


def shape_spectrum(signal, rate, curve):
    """Multiply the spectrum by curve(frequencies)."""
    pad = min(len(signal), rate // 10)
    size = _size(len(signal) + pad)
    gain = curve(np.fft.rfftfreq(size, 1 / rate))
    return np.fft.irfft(np.fft.rfft(signal, size) * gain, size)[:len(signal)].astype(np.float32)


def lowpass(signal, rate, cutoff, order=2):
    return shape_spectrum(signal, rate, lambda f: 1 / np.sqrt(1 + (f / cutoff) ** (2 * order)))


def highpass(signal, rate, cutoff, order=2):
    def curve(f):
        r = (f / cutoff) ** order
        return r / np.sqrt(1 + r * r)

    return shape_spectrum(signal, rate, curve)


def bandpass(signal, rate, centre, width):
    return shape_spectrum(signal, rate, lambda f: np.exp(-0.5 * ((f - centre) / width) ** 2))


def variable_lowpass(signal, rate, cutoff, steps=6):
    """Low pass whose cutoff changes over time: crossfade of fixed filters."""
    cutoff = np.clip(cutoff, 80.0, rate * 0.45)
    low, high = float(cutoff.min()), float(cutoff.max())
    if high / low < 1.03:
        return lowpass(signal, rate, math.sqrt(low * high))
    marks = np.geomspace(low, high, steps)
    position = np.interp(np.log(cutoff), np.log(marks), np.arange(steps))
    out = np.zeros_like(signal, dtype=np.float32)
    for i, mark in enumerate(marks):
        weight = np.clip(1 - np.abs(position - i), 0, 1).astype(np.float32)
        if weight.any():
            out += lowpass(signal, rate, float(mark)) * weight
    return out


def envelope(n, rate, attack, decay):
    t = np.arange(n) / rate
    return (np.minimum(1.0, t / max(attack, 1e-5)) * np.exp(-t / max(decay, 1e-5))).astype(np.float32)


def place(target, start, clip, gain=1.0):
    """Add `clip` into `target` at sample `start`, cropping both ends."""
    a, b = max(0, start), min(len(target), start + len(clip))
    if b > a:
        target[a:b] += clip[a - start:b - start] * gain


def fade(data, rate, fade_in=0.01, fade_out=0.05):
    out = np.array(data, np.float32)
    for length, sl in ((int(fade_in * rate), slice(None)), (int(fade_out * rate), slice(None, None, -1))):
        length = min(length, len(out))
        if length > 1:
            ramp = np.linspace(0, 1, length, dtype=np.float32)
            view = out[sl]
            view[:length] *= ramp.reshape((-1,) + (1,) * (out.ndim - 1))
    return out


def limit(data, ceiling=0.97, rate=48000, window=0.004):
    """Look-ahead peak limiter: gain is reduced around peaks, never clipped."""
    peaks = np.abs(data).max(axis=1) if data.ndim > 1 else np.abs(data)
    if not len(peaks) or peaks.max() <= ceiling:
        return data
    block = max(1, int(window * rate))
    count = (len(peaks) + block - 1) // block
    padded = np.pad(peaks, (0, count * block - len(peaks)))
    top = padded.reshape(count, block).max(1)
    spread = np.maximum.reduce([np.roll(np.pad(top, 2, mode="edge"), k) for k in (-2, -1, 0, 1, 2)])[2:-2]
    gain = np.minimum(1.0, ceiling / np.maximum(spread, 1e-9))
    curve = np.interp(np.arange(len(peaks)), (np.arange(count) + 0.5) * block, gain)
    curve = np.minimum(curve, ceiling / np.maximum(peaks, 1e-9))
    return (data * (curve[:, None] if data.ndim > 1 else curve)).astype(np.float32)


def analyse(data, rate):
    """Numbers that catch broken audio. They say nothing about how it sounds."""
    data = np.asarray(data, np.float32)
    mono = data.mean(axis=1) if data.ndim > 1 else data
    peak = float(np.abs(data).max()) if data.size else 0.0
    rms = float(np.sqrt(np.mean(data ** 2))) if data.size else 0.0
    block = rate // 10
    blocks = [float(np.sqrt(np.mean(mono[i:i + block] ** 2))) for i in range(0, len(mono), block)]
    spectrum = np.abs(np.fft.rfft(mono)) ** 2 if len(mono) else np.zeros(1)
    freqs = np.fft.rfftfreq(len(mono), 1 / rate) if len(mono) else np.zeros(1)
    total = float(spectrum.sum()) or 1.0
    steps = np.abs(np.diff(mono)) if len(mono) > 1 else np.zeros(1)
    return {
        "duration": len(mono) / rate, "peak": peak, "rms": rms,
        "clipped_samples": int(np.sum(np.abs(data) >= 0.9999)),
        "dc": float(np.max(np.abs(data.mean(axis=0)))) if data.size else 0.0,
        "silent": peak < 1e-4,
        "silent_blocks": sum(v < 1e-4 for v in blocks), "blocks": len(blocks),
        "centroid_hz": float((spectrum * freqs).sum() / total),
        "max_step": float(steps.max()),
        "finite": bool(np.isfinite(data).all()),
    }


def dominant_frequency(mono, rate, low=20.0, high=2000.0):
    spectrum = np.abs(np.fft.rfft(mono * np.hanning(len(mono))))
    freqs = np.fft.rfftfreq(len(mono), 1 / rate)
    mask = (freqs >= low) & (freqs <= high)
    return float(freqs[mask][np.argmax(spectrum[mask])])


def seamless_loop(data, rate, overlap=0.05):
    """Crossfade the tail of a recording into its head so it repeats cleanly."""
    n = min(int(overlap * rate), len(data) // 4)
    if n < 8:
        return data
    ramp = np.linspace(0, 1, n, dtype=np.float32).reshape((-1,) + (1,) * (data.ndim - 1))
    out = np.array(data[:-n], np.float32)
    out[:n] = data[:n] * np.sqrt(ramp) + data[-n:] * np.sqrt(1 - ramp)
    return out


def loop_jump(data):
    """Step across the loop point relative to the typical sample step."""
    mono = data.mean(axis=1) if data.ndim > 1 else data
    typical = float(np.percentile(np.abs(np.diff(mono)), 99)) or 1e-6
    return float(abs(mono[0] - mono[-1])) / typical
