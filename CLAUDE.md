# Apex Studio

Blender extension (GPL-3.0-or-later). Layout and invariants:
`docs/ARCHITECTURE.md`. Status: `docs/IMPLEMENTATION_STATUS.md`.

## Commands
```sh
python3 -m unittest discover -s tests/unit -t .
blender -b --factory-startup --python-exit-code 1 --python tests/blender/integration.py
blender -b --factory-startup --python-exit-code 1 --python tests/blender/real_assets.py
blender -b --factory-startup --python-exit-code 1 --python tests/blender/visual.py -- test_output/visual
uvx ruff check .
python3 tools/build.py
```

## Rules
* Never write to game folders, open `data.acd`, or work around protection.
* Never commit game assets, renders of them, or `.blend` files.
* Parsers and solvers stay free of `bpy`. No threads touching `bpy`.
* Rig drivers must remain Blender "simple expressions".
* Use relative imports inside `apex_studio` (it runs as `bl_ext.*`).
* Claim a feature works only with a test or a recorded check.
* Do not push or publish without the owner's permission.
