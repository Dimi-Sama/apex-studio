# SPDX-License-Identifier: GPL-3.0-or-later
"""Sample-based engine rebuilt from an Assetto Corsa car's own sample bank.

The game's event graph (crossfade curves, effects) is not read: layers are
inferred from sample names, so this is a reconstruction, not the game's mix.
The bank is only read; nothing is copied out of it onto disk.
"""
import re
from dataclasses import dataclass, field
from pathlib import Path

from .. import sampler
from . import fsb5

RPM = re.compile(r"(?<![\d])(\d{3,5})(?!\d)")
NOT_ENGINE = ("backfire", "turbo", "gear", "door", "horn", "skid", "tyre", "wind", "flutter", "transmission",
              "miss", "limiter", "kick", "bodywork", "traction", "crash", "brake", "shift", "bov", "supercharger")


@dataclass
class Map:
    layers: list = field(default_factory=list)   # (sample, rpm, load, interior)
    backfire: list = field(default_factory=list)
    shift_up: list = field(default_factory=list)
    shift_down: list = field(default_factory=list)
    limiter: list = field(default_factory=list)
    door_open: list = field(default_factory=list)
    door_close: list = field(default_factory=list)
    unused: list = field(default_factory=list)


def bank_of(car_dir):
    car_dir = Path(car_dir)
    exact = car_dir / "sfx" / f"{car_dir.name}.bank"
    if exact.is_file():
        return exact
    banks = sorted((car_dir / "sfx").glob("*.bank"))
    return banks[0] if banks else None


def classify(samples):
    out = Map()
    chosen = []  # near duplicates (letter variants) are dropped
    for sample in sorted(samples, key=lambda s: s.name.lower()):
        name = sample.name.lower()
        if "backfire" in name:
            out.backfire.append(sample)
            continue
        if name.startswith("gearup"):
            out.shift_up.append(sample)
            continue
        if name.startswith("geardn"):
            out.shift_down.append(sample)
            continue
        if name.startswith("limiter"):
            out.limiter.append(sample)
            continue
        if name.startswith("door_open"):
            out.door_open.append(sample)
            continue
        if name.startswith("door_close"):
            out.door_close.append(sample)
            continue
        numbers = [int(v) for v in RPM.findall(name) if 500 <= int(v) <= 12000]
        if not numbers or any(word in name for word in NOT_ENGINE):
            out.unused.append(sample)
            continue
        rpm = numbers[0]
        load = "off" if "off" in name else "any" if name.startswith("idle") else "on"
        interior = name.startswith("int_") or "_in_" in name or name.startswith("in_")
        if any(load == c[2] and interior == c[3] and abs(rpm - c[1]) < max(60, 0.025 * c[1]) for c in chosen):
            out.unused.append(sample)
            continue
        chosen.append((sample, rpm, load, interior))
    out.layers = sorted(chosen, key=lambda c: (c[3], c[2], c[1]))
    return out


def inspect(bank):
    return classify(fsb5.list_samples(bank))


def usable(bank):
    """(True, "") when engine loops can be rebuilt from this bank, else why not."""
    try:
        found = inspect(bank)
    except (OSError, fsb5.BankError) as exc:
        return False, f"its bank cannot be read ({exc})"
    for inside in (False, True):
        group = [c for c in found.layers if c[3] == inside]
        if len(group) >= 2:
            codecs = sorted({c[0].codec for c in group} - {"PCM16", "PCMFLOAT", "PCM8"})
            if codecs:
                return False, "its bank uses compressed audio that is not decoded"
            return True, ""
    return False, "its sample names do not state engine speeds"


def load(bank, rate, interior=False):
    """(layers, oneshots, report) ready for the renderer."""
    found = inspect(bank)
    inside = [c for c in found.layers if c[3]]
    outside = [c for c in found.layers if not c[3]]
    use_inside = interior and len(inside) >= 2
    chosen = inside if use_inside else outside or inside
    if len(chosen) < 2:
        raise fsb5.BankError("This bank has no RPM-labelled engine loops that can be recognised.")
    layers = [sampler.prepare(fsb5.read_pcm(bank, s), s.rate, rate, rpm, load_, "engine", s.name)
              for s, rpm, load_, _i in chosen]

    def clips(samples):
        out = []
        for s in samples:
            data = fsb5.read_pcm(bank, s).mean(axis=1)
            out.append(sampler.dsp.resample(data, s.rate, rate))
        return out

    oneshots = {"backfire": clips(found.backfire), "shift_up": clips(found.shift_up[:1]),
                "shift_down": clips(found.shift_down[:1])}
    report = {
        "engine loops": len(layers),
        "rpm range": f"{min(la.rpm for la in layers):.0f}-{max(la.rpm for la in layers):.0f}",
        "off load loops": sum(la.load == "off" for la in layers),
        "interior recordings": use_inside,
        "backfire samples": len(oneshots["backfire"]),
        "shift samples": len(oneshots["shift_up"]) + len(oneshots["shift_down"]),
        "samples not used": len(found.unused),
    }
    return layers, oneshots, report
