# SPDX-License-Identifier: GPL-3.0-or-later
"""Find Assetto Corsa tracks and their layouts without loading geometry (no bpy)."""
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from ..importers.assetto_corsa.ac_data import read_ini


@dataclass
class Model:
    path: Path
    position: tuple = (0.0, 0.0, 0.0)  # AC coordinates (Y up)
    heading: float = 0.0               # degrees about the vertical


@dataclass
class Layout:
    id: str                  # "" for a single-layout track
    name: str
    models: list = field(default_factory=list)
    folder: Path = None      # holds ai/ and data/ of this layout
    ui: dict = field(default_factory=dict)
    preview: str = ""
    map: str = ""
    notes: list = field(default_factory=list)

    def ai_file(self, name="fast_lane.ai"):
        path = self.folder / "ai" / name
        return path if path.is_file() else None


@dataclass
class Track:
    id: str
    path: Path
    layouts: list = field(default_factory=list)

    @property
    def name(self):
        names = [la.ui.get("name", "") for la in self.layouts]
        if len(names) > 1:  # "Barcelona - GP", "Barcelona - Moto" -> "Barcelona"
            first = re.split(r"\s+[-–:(]\s*", names[0])[0]
            return first or self.id
        return (names[0] if names else "") or self.id

    def layout(self, ident=""):
        return next((la for la in self.layouts if la.id == ident), self.layouts[0])


def tracks_dir(ac_root):
    return Path(ac_root) / "content" / "tracks"


def read_json(path):
    """AC ui files are often not strict JSON (raw newlines, trailing commas, BOM)."""
    try:
        raw = Path(path).read_bytes()
    except OSError:
        return {}
    for encoding in ("utf-8-sig", "utf-16", "cp1252"):
        try:
            text = raw.decode(encoding)
            break
        except UnicodeError:
            continue
    else:
        return {}
    for attempt in (text, re.sub(r",\s*([}\]])", r"\1", text)):
        try:
            data = json.loads(attempt, strict=False)
            return data if isinstance(data, dict) else {}
        except ValueError:
            continue
    return {}


def _vector(text):
    try:
        values = tuple(float(v) for v in text.split(",")[:3])
    except (ValueError, AttributeError):
        return (0.0, 0.0, 0.0)
    return values if len(values) == 3 else (0.0, 0.0, 0.0)


def read_models(ini, folder):
    """Models listed by a models*.ini. Returns (models, notes)."""
    models, notes, dynamic = [], [], 0
    for section, values in read_ini(ini).items():
        upper = {k.upper(): v for k, v in values.items()}
        if section.upper().startswith("DYNAMIC_OBJECT"):
            dynamic += 1
            continue
        if not section.upper().startswith("MODEL_") or not upper.get("FILE"):
            continue
        name = upper["FILE"].strip()
        path = folder / name
        if not path.is_file():
            match = [p for p in folder.glob("*.kn5") if p.name.lower() == name.lower()]
            if not match:
                notes.append(f"{ini.name} lists {name}, which is not installed")
                continue
            path = match[0]
        models.append(Model(path, _vector(upper.get("POSITION")), _vector(upper.get("ROTATION"))[0]))
    if dynamic:
        notes.append(f"{dynamic} dynamic object(s) (birds, balloons...) are not imported")
    return models, notes


def _first(*paths):
    return next((str(p) for p in paths if p.is_file()), "")


def _layout(folder, ident, models, notes):
    ui_dir = folder / "ui" / ident if ident else folder / "ui"
    data_dir = folder / ident if ident else folder
    ui = read_json(ui_dir / "ui_track.json") or read_json(ui_dir / "dlc_ui_track.json")
    return Layout(ident, str(ui.get("name") or ident or folder.name), models, data_dir, ui,
                  _first(ui_dir / "preview.png", ui_dir / "preview.jpg", ui_dir / "dlc_preview.png"),
                  _first(data_dir / "map.png", ui_dir / "outline.png"), notes)


def read_track(folder):
    """One Track, or None when the folder holds no model."""
    folder = Path(folder)
    layouts = []
    for ini in sorted(folder.glob("models_*.ini")):
        ident = ini.stem[len("models_"):]
        models, notes = read_models(ini, folder)
        if models:
            layouts.append(_layout(folder, ident, models, notes))
    if not layouts:
        ini = folder / "models.ini"
        models, notes = read_models(ini, folder) if ini.is_file() else ([], [])
        if not models:
            own = folder / f"{folder.name}.kn5"
            files = [own] if own.is_file() else sorted(folder.glob("*.kn5"))
            if len(files) > 1:
                notes.append("no models.ini: every KN5 of the folder is used")
            models = [Model(p) for p in files]
        if models:
            layouts.append(_layout(folder, "", models, notes))
    return Track(folder.name, folder, layouts) if layouts else None


def scan(ac_root):
    root = tracks_dir(ac_root)
    out = []
    try:
        folders = sorted((p for p in root.iterdir() if p.is_dir()), key=lambda p: p.name.lower())
    except OSError:
        return out
    for folder in folders:
        try:
            track = read_track(folder)
        except OSError:
            continue
        if track:
            out.append(track)
    return out
