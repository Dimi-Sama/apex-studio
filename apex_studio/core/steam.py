# SPDX-License-Identifier: GPL-3.0-or-later
"""Read-only discovery of Steam libraries and the two supported games (no bpy).
Nothing here writes to, launches or signals Steam."""
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

GAMES = {
    "AC": {"appid": "244210", "name": "Assetto Corsa", "folder": "assettocorsa", "cars": "content/cars"},
    "FH6": {"appid": "2483190", "name": "Forza Horizon 6", "folder": "ForzaHorizon6", "cars": "media/Cars"},
}
FULLY_INSTALLED = 4  # StateFlags bit


@dataclass
class GameStatus:
    key: str
    state: str = "NOT_DETECTED"  # NOT_DETECTED INSTALLING PARTIAL DETECTED SUPPORTED VALIDATED UNSUPPORTED_VERSION
    root: str = ""
    cars_dir: str = ""
    car_count: int = 0
    build: str = ""
    notes: list = field(default_factory=list)


def parse_vdf(text):
    """Minimal Valve KeyValues reader: quoted keys, quoted values, nested braces."""
    tokens = re.findall(r'"((?:\\.|[^"\\])*)"|([{}])', text)
    stack, key = [{}], None
    for string, brace in tokens:
        if brace == "{":
            child = {}
            stack[-1][key or ""] = child
            stack.append(child)
            key = None
        elif brace == "}":
            if len(stack) > 1:
                stack.pop()
            key = None
        else:
            value = string.replace("\\\\", "\\")
            if key is None:
                key = value
            else:
                stack[-1][key] = value
                key = None
    return stack[0]


def default_roots():
    home = Path.home()
    out = [home / ".local/share/Steam", home / ".steam/steam",
           home / ".var/app/com.valvesoftware.Steam/.local/share/Steam"]
    for env in ("ProgramFiles(x86)", "ProgramFiles"):
        if os.environ.get(env):
            out.append(Path(os.environ[env]) / "Steam")
    for base in (Path("/mnt"), Path("/run/media") / home.name):
        try:
            out += [p / "SteamLibrary" for p in base.iterdir()]
        except OSError:
            pass
    return out


def libraries(extra=()):
    """Every Steam library folder (a directory containing `steamapps`)."""
    found, seen = [], set()

    def add(path):
        try:
            path = Path(path).expanduser()
            # accept the library, its steamapps, or steamapps/common
            for candidate in (path, path.parent, path.parent.parent):
                if (candidate / "steamapps").is_dir():
                    real = (candidate / "steamapps").resolve()
                    if real not in seen:
                        seen.add(real)
                        found.append(candidate)
                    return
        except OSError:
            pass

    roots = [Path(p) for p in extra if p] + default_roots()
    for root in roots:
        add(root)
    for root in list(found) + roots:
        vdf = Path(root).expanduser() / "steamapps" / "libraryfolders.vdf"
        try:
            data = parse_vdf(vdf.read_text("utf-8", "replace"))
        except OSError:
            continue
        for entry in data.get("libraryfolders", {}).values():
            if isinstance(entry, dict) and entry.get("path"):
                add(entry["path"])
    return found


def manifest(library, appid):
    path = Path(library) / "steamapps" / f"appmanifest_{appid}.acf"
    try:
        return parse_vdf(path.read_text("utf-8", "replace")).get("AppState", {})
    except OSError:
        return None


def _count_cars(key, cars_dir):
    try:
        if key == "AC":
            return sum(1 for p in cars_dir.iterdir() if p.is_dir())
        return sum(1 for p in cars_dir.glob("*.zip"))
    except OSError:
        return 0


def _check_fh6(status, cars_dir):
    """Probe a few archives: SUPPORTED if one carbin parses, else say why not."""
    from ..importers.forza_horizon_6 import archive, carbin
    from ..importers.forza_horizon_6.bundle import FormatError

    zips = sorted(cars_dir.glob("*.zip"))
    failures = []
    game = archive.GameFiles(cars_dir.parent)
    try:
        for path in zips[:5]:
            car = path.stem.lower()
            data = game.read(f"game:\\media\\cars\\{car}\\{car}.carbin")
            if data is None:
                failures.append(f"{path.name}: no readable carbin")
                continue
            try:
                carbin.parse(data)
                status.state = "SUPPORTED"
                return
            except FormatError as exc:
                failures.append(f"{path.name}: {exc}")
    finally:
        game.close()
    status.state = "UNSUPPORTED_VERSION" if any("version" in f for f in failures) else "PARTIAL"
    status.notes += failures[:3]


def detect(key, extra=(), override="", validated=False):
    """Locate one game. `override` is a user-chosen game folder."""
    info = GAMES[key]
    status = GameStatus(key)
    candidates = []  # (game root, manifest or None)
    if override:
        candidates.append((Path(override).expanduser(), None))
    for library in libraries(extra):
        data = manifest(library, info["appid"])
        folder = data.get("installdir", info["folder"]) if data else info["folder"]
        root = library / "steamapps" / "common" / folder
        downloading = library / "steamapps" / "downloading" / info["appid"]
        if data or root.is_dir() or downloading.is_dir():
            candidates.append((root, data))
        if downloading.is_dir() and not (root / info["cars"]).is_dir():
            status.state, status.root = "INSTALLING", str(root)
            status.notes.append("Steam is still downloading the game; refresh when it has finished.")
    # prefer a candidate that actually has car data
    candidates.sort(key=lambda c: not (c[0] / info["cars"]).is_dir())
    for root, data in candidates:
        cars = root / info["cars"]
        try:
            flags = int(data.get("StateFlags", 0)) if data else FULLY_INSTALLED
        except ValueError:
            flags = 0
        status.root = str(root)
        status.build = data.get("buildid", "") if data else ""
        if not cars.is_dir():
            if not flags & FULLY_INSTALLED:
                status.state = "INSTALLING"
            elif status.state != "INSTALLING" and root.is_dir():
                status.state = "PARTIAL"
                status.notes.append(f"{cars} is missing.")
            continue
        status.cars_dir = str(cars)
        status.car_count = _count_cars(key, cars)
        status.state = "DETECTED"
        if not flags & FULLY_INSTALLED:
            status.state = "INSTALLING"
            status.notes.append("Steam reports an install or update in progress.")
        elif not status.car_count:
            status.state = "PARTIAL"
            status.notes.append("No car content found.")
        elif key == "FH6":
            _check_fh6(status, cars)
        else:
            status.state = "SUPPORTED"
        if status.state == "SUPPORTED" and validated:
            status.state = "VALIDATED"
        break
    return status


def locate_manual(key, path):
    """Accept a game folder, its cars folder or a single car folder/zip parent."""
    path = Path(path).expanduser()
    cars = Path(GAMES[key]["cars"])
    for candidate in (path, *path.parents[:3]):
        if (candidate / cars).is_dir():
            return str(candidate)
    return ""
