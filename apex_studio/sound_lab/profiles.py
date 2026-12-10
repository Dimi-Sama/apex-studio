# SPDX-License-Identifier: GPL-3.0-or-later
"""A sound profile says how one vehicle should sound. It stores settings and
paths to the user's own or the game's files, never audio data."""
import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

KINDS = {
    "procedural": "Procedural (original synthesis)",
    "ac": "Reconstructed from this PC's Assetto Corsa sample bank",
    "custom": "Your own recordings",
}


@dataclass
class Profile:
    name: str = "Procedural I4"
    kind: str = "procedural"
    layout: str = "I4"
    voice: str = "STOCK"
    idle: float = 900.0
    redline: float = 7200.0
    turbo: bool = False
    supercharger: bool = False
    spool_rpm: float = 2800.0
    blow_off: bool = True
    flutter: bool = True
    transmission_sound: str = "SYNCHRO"
    surface: str = "ASPHALT"
    bank: str = ""            # ac: path of the .bank file
    folder: str = ""          # custom: folder holding the loops
    layers: list = field(default_factory=list)   # custom: {file, rpm, load, place, gain}
    oneshots: dict = field(default_factory=dict)  # custom: {"backfire": [files], "shift": file, ...}
    notes: str = ""
    version: int = 1

    def describe(self):
        return f"{self.name}: {KINDS.get(self.kind, self.kind)}"

    def to_json(self):
        return json.dumps(asdict(self), indent=1)

    @classmethod
    def from_json(cls, text):
        data = json.loads(text)
        if not isinstance(data, dict):
            raise ValueError("not a sound profile")
        known = {k: v for k, v in data.items() if k in cls.__dataclass_fields__}
        profile = cls(**known)
        for name, spec in cls.__dataclass_fields__.items():
            if spec.type in (float, "float"):
                setattr(profile, name, float(getattr(profile, name)))
        if profile.kind not in KINDS:
            raise ValueError(f"unknown profile kind {profile.kind!r}")
        if not 0 < profile.idle < profile.redline <= 25000:
            raise ValueError("idle and redline are out of range")
        return profile

    def missing_files(self):
        out = []
        if self.kind == "ac" and not Path(self.bank).is_file():
            out.append(self.bank or "(no bank set)")
        if self.kind == "custom":
            root = Path(self.folder)
            names = [layer.get("file", "") for layer in self.layers]
            for value in self.oneshots.values():
                names += value if isinstance(value, list) else [value]
            out += [n for n in names if n and not (root / n).is_file()]
            if not self.layers:
                out.append("(no engine loops in the profile)")
        return out


# artistic presets: starting points, not replicas of real cars
PRESETS = {
    "I3_TURBO": Profile("Peppy I3 turbo", layout="I3", voice="SPORT", turbo=True, spool_rpm=2400),
    "I4": Profile("Street I4", layout="I4", voice="STOCK"),
    "I4_SPORT": Profile("Sport I4", layout="I4", voice="SPORT", redline=8200),
    "I4_TURBO": Profile("Turbo I4", layout="I4", voice="SPORT", turbo=True),
    "I5": Profile("Warbling I5", layout="I5", voice="SPORT", turbo=True),
    "I6": Profile("Smooth I6", layout="I6", voice="SMOOTH"),
    "I6_TURBO": Profile("Boosted I6", layout="I6", voice="SPORT", turbo=True, redline=7800),
    "F4": Profile("Burbling boxer", layout="F4", voice="SPORT", turbo=True),
    "F6": Profile("Flat six", layout="F6", voice="SPORT", redline=8400),
    "V6": Profile("V6", layout="V6", voice="STOCK"),
    "V8_CROSS": Profile("Cross-plane V8 muscle", layout="V8", voice="MUSCLE", idle=750, redline=6500),
    "V8_FLAT": Profile("Flat-plane V8", layout="V8_FLAT", voice="RACE", idle=1100, redline=9000),
    "V10": Profile("Screaming V10", layout="V10", voice="RACE", idle=1100, redline=9000),
    "V12": Profile("V12", layout="V12", voice="SPORT", idle=950, redline=8500),
    "ROTARY": Profile("Rotary", layout="ROTARY", voice="RAW", idle=1000, redline=9000, turbo=True),
    "ELECTRIC": Profile("Electric drive", layout="ELECTRIC", voice="SMOOTH", idle=1, redline=14000,
                        transmission_sound="SILENT"),
    "RACE": Profile("Race car (straight cut)", layout="I4", voice="RACE", redline=8800,
                    transmission_sound="STRAIGHT_CUT"),
}


def preset(key):
    return Profile.from_json(PRESETS[key].to_json())


class Library:
    """User profiles kept as small JSON files in one folder."""

    def __init__(self, folder):
        self.folder = Path(folder)

    def path(self, name):
        safe = "".join(c if c.isalnum() or c in " -_()" else "_" for c in name).strip()[:80] or "profile"
        return self.folder / f"{safe}.apxsound.json"

    def save(self, profile, overwrite=True):
        self.folder.mkdir(parents=True, exist_ok=True)
        path = self.path(profile.name)
        if path.exists() and not overwrite:
            raise FileExistsError(f"A profile called {profile.name!r} already exists.")
        path.write_text(profile.to_json(), encoding="utf-8")
        return path

    def duplicate(self, name, new_name):
        profile = self.load(name)
        profile.name = new_name
        return self.save(profile, overwrite=False)

    def load(self, name):
        return Profile.from_json(self.path(name).read_text(encoding="utf-8"))

    def names(self):
        out = []
        for path in sorted(self.folder.glob("*.apxsound.json")):
            try:
                out.append(Profile.from_json(path.read_text(encoding="utf-8")).name)
            except (ValueError, OSError, TypeError):
                continue
        return out
