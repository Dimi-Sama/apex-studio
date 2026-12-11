# Apex Studio

Blender extension (GPL-3.0-or-later). Layout and invariants:
`docs/ARCHITECTURE.md`. Status: `docs/IMPLEMENTATION_STATUS.md`.

## Commands
```sh
python3 -m unittest discover -s tests/unit -t .
blender -b --factory-startup --python-exit-code 1 --python tests/blender/integration.py
blender -b --factory-startup --python-exit-code 1 --python tests/blender/interior.py
blender -b --factory-startup --python-exit-code 1 --python tests/blender/real_assets.py
blender -b --factory-startup --python-exit-code 1 --python tests/blender/cars_v02.py -- OUT
blender -b --factory-startup --python-exit-code 1 --python tests/blender/audio_scenarios.py -- OUT
blender -b --factory-startup --python-exit-code 1 --python tests/blender/visual.py -- test_output/visual
blender -b --factory-startup --python-exit-code 1 --python tests/blender/driver.py
blender -b --factory-startup --python-exit-code 1 --python tests/blender/studio.py
blender -b --factory-startup --python-exit-code 1 --python tests/blender/world.py
uvx ruff check .
python3 tools/build.py
python3 tools/build_docs.py
```
`tools/world_demo.py` renders the validation scenes from installed games and
`tools/screenshots.py` takes the tutorial pictures in a headless `gamescope`.

## Rules
* Never write to game folders, open `data.acd`, or work around protection.
* Never commit game assets, renders or audio made from them, or `.blend` files.
  One exception, chosen by the owner: `docs/media/apex-trailer.gif`.
* Parsers and solvers stay free of `bpy`. No threads touching `bpy`.
* Rig drivers must remain Blender "simple expressions".
* Manual against generated values is resolved in `*_res` (never `max`).
* Sound and flames use the same backfire events.
* Use relative imports inside `apex_studio` (it runs as `bl_ext.*`).
* Claim a feature works only with a test or a recorded check.
* Character files in `test_assets/` are read only and never committed.
* `docs/images/` shows game assets: never commit or package it.
* Test installs use a temporary `BLENDER_USER_RESOURCES`; never touch the
  real profile or other add-ons.
* Do not push or publish without the owner's permission.
