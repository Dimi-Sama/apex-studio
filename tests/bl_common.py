"""Helpers for scripts run inside `blender --background`."""
import importlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from apex_studio.core import steam  # noqa: E402

# the Steam library holding Assetto Corsa, found as the add-on itself would
LIBRARY = next((p for p in steam.libraries() if (p / "steamapps/common/assettocorsa").is_dir()),
               Path.home() / ".local/share/Steam")
STEAM = LIBRARY / "steamapps/common"
AC_CARS = STEAM / "assettocorsa/content/cars"
FH_MEDIA = STEAM / "ForzaHorizon6/media"


def module(name):
    return importlib.import_module(f"apex_studio.{name}")
