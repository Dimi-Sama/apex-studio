# Apex Studio

A Blender extension that imports cars from games you have installed
(**Assetto Corsa**, **Forza Horizon 6**), rigs them, animates them, adds smoke
and flames, and switches between realistic and cel-shaded rendering.

Developed and tested on Blender 5.3.1, Linux
([status](docs/IMPLEMENTATION_STATUS.md), [visual tests](docs/VISUAL_TESTS.md)). See
[known limitations](docs/KNOWN_LIMITATIONS.md) before relying on it.

## Install

Build (or use) `dist/apex_studio-0.1.0.zip`, then in Blender:
**Edit > Preferences > Get Extensions > ⌄ > Install from Disk…**

Open the 3D viewport sidebar (`N`) and pick the **Apex Studio** tab.

## First car in five steps

1. **Garage** > choose the game > **Refresh**.
2. Search, select a car, **Import Car** (it is rigged automatically).
3. **Drive** > pick a preset (for example *Drift*) > **Apply Animation Preset**.
4. **VFX** > **Generate Tyre Effect**, **Generate Flames**.
5. **Style Lab** > pick a style > **Apply Style**.

Full guide: [docs/USER_GUIDE.md](docs/USER_GUIDE.md).

## Develop

```sh
python3 -m unittest discover -s tests/unit -t .      # no Blender needed (needs numpy)
blender -b --factory-startup --python-exit-code 1 --python tests/blender/integration.py
blender -b --factory-startup --python-exit-code 1 --python tests/blender/real_assets.py
uvx ruff check .
python3 tools/build.py                               # builds and checks the zip
```

## Your game files

Apex Studio reads game files and never writes to them. It does not open
`data.acd`, break any protection, inject into a game or touch anti-cheat.
Imported models and textures belong to their owners: do not redistribute them,
including renders or `.blend` files where the game's terms forbid it.

Licence: GPL-3.0-or-later. Third-party credits:
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
