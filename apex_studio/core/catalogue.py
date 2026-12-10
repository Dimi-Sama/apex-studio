# SPDX-License-Identifier: GPL-3.0-or-later
"""Cached vehicle catalogue (no bpy, no mesh loading).

The scan is a generator so a UI can run it in slices and cancel it. Entries are
reused while their modification stamp is unchanged.
"""
import json
import os
import tempfile
from pathlib import Path

from ..importers.assetto_corsa import ac_data
from ..importers.forza_horizon_6.importer import parse_car_id

VERSION = 1


def load(path):
    try:
        data = json.loads(Path(path).read_text("utf-8"))
        if data.get("version") == VERSION:
            return data
    except (OSError, ValueError):
        pass
    return {"version": VERSION, "games": {}, "favorites": [], "recent": [], "validated": []}


def save(path, data):
    """Atomic write so an interrupted save cannot corrupt the cache."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    with os.fdopen(handle, "w", encoding="utf-8") as stream:
        json.dump(data, stream)
    os.replace(temp, path)


def _stamp(path):
    """Changes when a car folder or one of its key files changes."""
    path = Path(path)
    stamps = []
    for p in (path, path / "ui" / "ui_car.json", path / "skins") if path.is_dir() else (path,):
        try:
            stat = p.stat()
            stamps.append(f"{stat.st_mtime_ns}:{stat.st_size}")
        except OSError:
            stamps.append("-")
    return "|".join(stamps)


def ac_entry(folder):
    folder = Path(folder)
    meta = ac_data.metadata(folder)
    models = ac_data.model_files(folder)
    skins = ac_data.skins(folder)
    warnings, supported = [], True
    if not models:
        supported = False
        warnings.append("No KN5 model found (encrypted or incomplete mod).")
    if (folder / "data.acd").is_file() and not (folder / "data").is_dir():
        warnings.append("Physics data is packed (data.acd); wheel sizes come from the model.")
    brand, name = meta["brand"], meta["name"]
    model = name[len(brand):].strip() if brand and name.lower().startswith(brand.lower()) else name
    return {
        "id": folder.name, "game": "AC", "name": name, "brand": brand or "Unknown", "model": model,
        "year": meta["year"], "class": meta["class"], "mod": ac_data.is_mod(folder.name),
        "path": str(folder), "supported": supported, "warnings": warnings,
        "lods": [label for label, _ in models],
        "skins": [s["id"] for s in skins],
        "thumbnail": next((s["preview"] for s in skins if s["preview"]), ""),
    }


def fh6_entry(archive):
    archive = Path(archive)
    brand, model, year = parse_car_id(archive.stem)
    try:
        size = archive.stat().st_size
    except OSError:
        size = 0
    supported = size > 100_000
    return {
        "id": archive.stem, "game": "FH6", "name": f"{brand} {model}" + (f" ({year})" if year else ""),
        "brand": brand, "model": model, "year": year, "class": "", "mod": False, "path": str(archive),
        "supported": supported, "warnings": [] if supported else ["Archive is empty or incomplete."],
        "lods": ["LOD0", "LOD1", "LOD2"], "skins": [], "thumbnail": "",
    }


def scan(cache, game, cars_dir, force=False):
    """Update cache["games"][game]. Yields (done, total); stop iterating to cancel,
    in which case the previous listing is left untouched."""
    cars_dir = Path(cars_dir)
    try:
        if game == "AC":
            items = sorted(p for p in cars_dir.iterdir() if p.is_dir())
        else:
            items = sorted(p for p in cars_dir.glob("*.zip") if not p.name.startswith("_"))
    except OSError:
        items = []
    previous = cache["games"].get(game, {})
    old = previous.get("entries", {}) if previous.get("root") == str(cars_dir) and not force else {}
    entries, reused = {}, 0
    for index, path in enumerate(items):
        key = path.name if game == "AC" else path.stem
        stamp = _stamp(path)
        cached = old.get(key)
        if cached and cached.get("stamp") == stamp:
            entries[key] = cached
            reused += 1
        else:
            try:
                entry = ac_entry(path) if game == "AC" else fh6_entry(path)
            except (OSError, ValueError) as exc:
                entry = {"id": key, "game": game, "name": key, "brand": "Unknown", "model": key, "year": 0,
                         "class": "", "mod": True, "path": str(path), "supported": False,
                         "warnings": [f"Could not read metadata: {exc}"], "lods": [], "skins": [], "thumbnail": ""}
            entry["stamp"] = stamp
            entries[key] = entry
        yield index + 1, len(items)
    cache["games"][game] = {"root": str(cars_dir), "entries": entries, "reused": reused}


def query(cache, game, text="", brand="", year_from=0, year_to=0, kind="ALL"):
    """Filtered, sorted entries. kind: ALL, ORIGINAL, MOD, FAVORITE, RECENT."""
    entries = cache["games"].get(game, {}).get("entries", {})
    favorites = set(cache.get("favorites", []))
    recent = cache.get("recent", [])
    words = text.lower().split()
    out = []
    for entry in entries.values():
        key = f"{game}:{entry['id']}"
        haystack = f"{entry['name']} {entry['brand']} {entry['id']} {entry['year']}".lower()
        if any(w not in haystack for w in words):
            continue
        if brand and entry["brand"].lower() != brand.lower():
            continue
        if year_from and entry["year"] < year_from or year_to and entry["year"] > year_to:
            continue
        if kind == "ORIGINAL" and entry["mod"] or kind == "MOD" and not entry["mod"]:
            continue
        if kind == "FAVORITE" and key not in favorites or kind == "RECENT" and key not in recent:
            continue
        out.append(entry)
    if kind == "RECENT":
        out.sort(key=lambda e: recent.index(f"{game}:{e['id']}"))
    else:
        out.sort(key=lambda e: (e["brand"].lower(), e["model"].lower(), e["year"]))
    return out


def brands(cache, game):
    return sorted({e["brand"] for e in cache["games"].get(game, {}).get("entries", {}).values()}, key=str.lower)


def toggle_favorite(cache, game, car_id):
    key = f"{game}:{car_id}"
    favorites = cache.setdefault("favorites", [])
    if key in favorites:
        favorites.remove(key)
        return False
    favorites.append(key)
    return True


def add_recent(cache, game, car_id, limit=20):
    key = f"{game}:{car_id}"
    recent = [k for k in cache.get("recent", []) if k != key]
    cache["recent"] = [key, *recent][:limit]
