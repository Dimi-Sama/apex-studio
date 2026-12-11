# Apex Studio

A Blender extension to make car animations with **vehicles and tracks from games
you own**: import, rig, drive, seat a character, light, style and render.

> **Status: 0.4.0.** Download the ZIP from the
> [latest release](https://github.com/Dimi-Sama/apex-studio/releases/latest).
> Developed and tested on Blender 5.3.1 on Linux only. Windows and other Blender
> versions are untested.

![Trailer: a Civic Type R driving through the rain at night, cel-shaded](docs/media/apex-trailer.gif)

<sub>Rendered with Apex Studio in Eevee. The car (Forza Horizon 6), the track (an
Assetto Corsa mod) and the character (Lynae, Wuthering Waves) belong to their
owners and are not part of this project. The rain streaks and the acting were
added by hand for this clip.</sub>

## What it does

| | |
|---|---|
| **Cars** | Import from Assetto Corsa and Forza Horizon 6, automatic rig: wheels, suspension, steering wheel, gear lever, pedals, doors, windows, lights |
| **Tracks** | Import Assetto Corsa tracks, whole or around an area; day, sunset, overcast, night and wet-night presets |
| **Driving** | Draw a path or use the AI racing line; the car follows slopes, banking, bridges and tunnels; speed, drift, brake and stop events |
| **Characters** | Seat a Rigify or humanoid character; hands, feet and body follow the car |
| **Look** | Realistic or cel-shaded (anime, manga, retro) with ink outlines; in Eevee the styles follow sky, lamps and headlights |
| **Effects and sound** | Tyre smoke, skid marks, exhaust flames, brake heat, engine audio |

## Requirements

* Blender 5.3 or newer.
* Assetto Corsa and/or Forza Horizon 6 installed. No game content is included.
* A recent graphics card. Large tracks need a lot of memory: from 3 GB for a
  circuit road to 15 GB for a big open-world map area.

## Install

```sh
python3 tools/build.py        # writes dist/apex_studio-0.4.0.zip
```

In Blender: **Edit > Preferences > Get Extensions > ⌄ > Install from Disk…**,
pick the zip, then open the 3D viewport sidebar (`N`), tab **Apex Studio**.
Steam libraries are found automatically.

## First car in five steps

1. **Garage** > choose the game > **Refresh**.
2. Search, select a car, **Import Car** (it is rigged automatically).
3. **Drive** > pick a preset (for example *Drift*) > **Apply Animation Preset**.
4. **VFX** > **Generate Tyre Effect**, **Generate Flames**.
5. **Style Lab** > pick a style > **Apply Style**.

## Documentation

* Illustrated tutorial, in French: [TUTO_Apex_Studio.md](TUTO_Apex_Studio.md).
  Its pictures show game assets, so they are not in the repository; generate
  them with `tools/screenshots.py` and `tools/doc_images.py`.
* [User guide](docs/USER_GUIDE.md) · [tracks and roads](docs/WORLD_STUDIO.md) ·
  [paths and baking](docs/DRIVING_STUDIO.md) · [characters](docs/DRIVER_STUDIO.md) ·
  [interior rig](docs/INTERIOR_RIG.md) · [Sound Lab](docs/SOUND_LAB.md) ·
  [your own sounds](docs/AUDIO_PROFILES.md)
* [Known limitations](docs/KNOWN_LIMITATIONS.md) · [changelog](CHANGELOG.md) ·
  [test report](docs/TEST_REPORT_0.4.0.md) ·
  [manual checklist](MANUAL_TEST_CHECKLIST.md)

## Development

```sh
python3 -m unittest discover -s tests/unit -t .      # no Blender needed (needs numpy)
blender -b --factory-startup --python-exit-code 1 --python tests/blender/integration.py
blender -b --factory-startup --python-exit-code 1 --python tests/blender/interior.py
blender -b --factory-startup --python-exit-code 1 --python tests/blender/driver.py
blender -b --factory-startup --python-exit-code 1 --python tests/blender/studio.py
blender -b --factory-startup --python-exit-code 1 --python tests/blender/world.py
blender -b --factory-startup --python-exit-code 1 --python tests/blender/real_assets.py  # needs the games
uvx ruff check .
```

Layout and invariants: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).
Pull requests go to the `dev` branch: see [CONTRIBUTING.md](CONTRIBUTING.md).

## Your game files

Apex Studio reads game files and never writes to them. It does not open
`data.acd`, break any protection, inject into a game or touch anti-cheat.
Protected or encrypted mods are refused.

Models, textures, sounds and tracks belong to their owners. Use them within the
terms of the game or mod they come from, and do not share extracted assets.

This project is not affiliated with or endorsed by Kunos Simulazioni, Playground
Games, Microsoft or any car manufacturer.

## Licence

[GPL-3.0-or-later](LICENSE). Third-party code is listed in
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
