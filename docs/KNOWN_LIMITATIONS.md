# Known limitations (0.1.0)

## Not validated
* **Telemetry has only been tested with synthetic packets.** No game was run.
  The FH6 packet layout comes from a third-party description.
* **Windows** and **Blender 4.5 LTS / 5.0–5.2** are untested. Only Blender 5.3.1
  on Linux has been used.
* The panels were exercised in background mode (operators run, draw code runs,
  icon names checked) but **not clicked through in the Blender window**.
* Viewport playback speed has not been measured.

## Forza Horizon 6
* Tyre radius and width are estimated from wheel arches and ride height;
  expect errors of a few centimetres.
* Only the stock configuration. No upgrade-part or tuning selection.
* Factory paint only: game liveries and user designs are not applied.
* Material channels are interpreted heuristically (RMAO as roughness, metallic,
  occlusion). Some shaders will not match the game.
* A game update can change formats; the importer then reports an error.
* No thumbnails.
* BMW E46 M3: no steering wheel is found (only the column), and one gauge
  texture is reported missing.

## Assetto Corsa
* `data.acd` is never opened.
* CSP extensions and `.ksanim` animations are not read.
* Pop-up headlights, windows, wipers, pedals and gear levers are not rigged.
* Cars without an exhaust mesh name get a default flame position.

## Rig
* Pedals, gear lever, windows, retractable lights and arbitrary extra hinges are
  not supported (spec items).
* Suspension is visual: no physical simulation, no linkage geometry.
* Ground following uses one ray per wheel against one chosen mesh.

## Style Lab
* *Arrow* lighting has no cast shadows; *Scene Lights* is Eevee only.
* Halftone is screen-space, so it slides over moving objects.
* Outlines are geometry-based: they add render cost on heavy cars and can show
  small artefacts on thin parts.

## Effects
* Smoke is not a fluid simulation and does not collide with objects.
* No brake heat distortion.
* Skid marks are flat strips at *Ground Height*; they do not drape over terrain.
* Density settings apply to all selected wheels together.
* Effects must be regenerated after the animation changes.
* Flames are an artistic effect, not combustion physics.
