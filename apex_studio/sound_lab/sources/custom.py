# SPDX-License-Identifier: GPL-3.0-or-later
"""The user's own recordings. WAV is read directly; OGG and FLAC need Blender's
audio library and are decoded by the caller."""
import re
from pathlib import Path

from .. import dsp, profiles, sampler

AUDIO = (".wav", ".flac", ".ogg")
RPM = re.compile(r"(?<![\d])(\d{3,5})(?!\d)")


def scan(folder, name=None):
    """A custom Profile guessed from file names such as `4000_on.wav`."""
    folder = Path(folder)
    out = profiles.Profile(name=name or folder.name, kind="custom", folder=str(folder), layers=[])
    for path in sorted(p for p in folder.iterdir() if p.suffix.lower() in AUDIO):
        stem = path.stem.lower()
        if "backfire" in stem or "pop" in stem:
            out.oneshots.setdefault("backfire", []).append(path.name)
            continue
        if "shift" in stem or "gear" in stem:
            out.oneshots["shift"] = path.name
            continue
        numbers = [int(v) for v in RPM.findall(stem) if 300 <= int(v) <= 20000]
        if not numbers:
            continue
        load = "off" if re.search(r"off|decel|coast", stem) else "any" if "idle" in stem else "on"
        place = "engine" if re.search(r"intake|engine|bay", stem) else "exhaust"
        out.layers.append({"file": path.name, "rpm": numbers[0], "load": load, "place": place, "gain": 1.0})
    if out.layers:
        out.idle = float(min(layer["rpm"] for layer in out.layers))
        out.redline = max(float(max(layer["rpm"] for layer in out.layers)), out.idle + 500)
    return out


def _read(path, decode):
    if path.suffix.lower() == ".wav":
        return dsp.read_wav(path)
    if decode is None:
        raise ValueError(f"{path.name}: only WAV can be read outside Blender")
    return decode(path)


def load(profile, rate, decode=None, normalise=True):
    """(layers, oneshots, report). Missing files raise with their names."""
    missing = profile.missing_files()
    if missing:
        raise FileNotFoundError("Missing sound files: " + ", ".join(missing))
    root = Path(profile.folder)
    layers = []
    for item in profile.layers:
        data, source_rate = _read(root / item["file"], decode)
        layer = sampler.prepare(data, source_rate, rate, item["rpm"], item.get("load", "on"),
                                item.get("place", "exhaust"), item["file"], normalise,
                                (float(item.get("loop_start", 0.0)), float(item.get("loop_end", 0.0))),
                                float(item.get("crossfade", 0.05)))
        layer.gain *= float(item.get("gain", 1.0))
        layers.append(layer)

    def clip(name):
        data, source_rate = _read(root / name, decode)
        return dsp.resample(data.mean(axis=1), source_rate, rate)

    oneshots = {"backfire": [clip(n) for n in profile.oneshots.get("backfire", [])]}
    if profile.oneshots.get("shift"):
        oneshots["shift_up"] = oneshots["shift_down"] = [clip(profile.oneshots["shift"])]
    return layers, oneshots, {"engine loops": len(layers), "backfire samples": len(oneshots["backfire"])}


def demo(folder, rate=48000):
    """Write an original demo set of loops (made by the procedural synth)."""
    import numpy as np

    from .. import synth

    folder = Path(folder)
    for rpm in (1000, 2500, 4000, 5500, 7000):
        for load, value in (("on", 1.0), ("off", 0.05)):
            if rpm == 1000 and load == "off":
                continue
            n = rate * 3
            _bay, exhaust = synth.engine(np.full(n, float(rpm), np.float32), np.full(n, value, np.float32),
                                         np.full(n, value, np.float32), rate, "I4", "SPORT", seed=rpm)
            loop = exhaust[rate:rate * 3]
            loop = loop / max(float(np.abs(loop).max()), 1e-6) * 0.7
            dsp.write_wav(folder / f"demo_{rpm}_{load}.wav", loop, rate, 16)
    return scan(folder, "Apex demo loops (synthetic)")
