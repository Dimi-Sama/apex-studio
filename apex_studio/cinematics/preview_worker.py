# SPDX-License-Identifier: GPL-3.0-or-later
"""Child Blender process: import one car and render its preview.

    blender -b --factory-startup --disable-autoexec --python preview_worker.py -- \
        GAME CARS_DIR CAR_ID SKIN PAINT OUT.png
"""
import importlib
import sys
from pathlib import Path

import bpy

PACKAGE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PACKAGE.parent))


def main():
    game, cars, car, skin, paint, out = sys.argv[sys.argv.index("--") + 1:]
    apex = importlib.import_module(PACKAGE.name)
    apex.register()
    bpy.ops.wm.read_homefile(use_empty=True, use_factory_startup=True)
    builder = importlib.import_module(f"{PACKAGE.name}.importers.builder")
    preview = importlib.import_module(f"{PACKAGE.name}.cinematics.preview")
    if game == "AC":
        ac = importlib.import_module(f"{PACKAGE.name}.importers.assetto_corsa.importer")
        asset = ac.load(Path(cars) / car, skin=skin, lod=0)
    else:
        fh = importlib.import_module(f"{PACKAGE.name}.importers.forza_horizon_6.importer")
        asset = fh.load(Path(cars).parent, car, paint=int(paint), max_texture=1024)
    col = builder.build(asset, bpy.context)
    preview.render(bpy.context, col, out)


main()
