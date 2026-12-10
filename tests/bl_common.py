"""Helpers for scripts run inside `blender --background`."""
import importlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

STEAM = Path("/mnt/games-ssd/SteamLibrary/steamapps/common")
AC_CARS = STEAM / "assettocorsa/content/cars"
FH_MEDIA = STEAM / "ForzaHorizon6/media"


def module(name):
    return importlib.import_module(f"apex_studio.{name}")
