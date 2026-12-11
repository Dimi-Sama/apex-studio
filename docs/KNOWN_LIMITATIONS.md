# Known limitations (0.4.0)

## Tracks and roads
* Assetto Corsa only. Encrypted (CSP KN5ENC) tracks are refused.
* CSP extensions, `ext_config.ini`, dynamic objects and track animations are not
  imported. Materials are an approximation of the game's shaders.
* Categories are guesses from physics names, shaders and mesh names.
* An area import keeps any large mesh that reaches into the area, and its edge
  shows nothing beyond. There is no streaming and no automatic decimation.
* A full GTA-size map (about 50 M triangles) does not fit comfortably in 32 GB.
* Driving is kinematic: no collisions with barriers or buildings, no physical
  suspension, and the car does not leave the ground over crests.
* Road Snap follows the level it starts on. Where two roads overlap at the same
  height the result may need *Selected Meshes Only*.

## Lights
* Spot cones, not a real low-beam pattern: the road just ahead can burn out in
  dusk scenes. Lower the power under *Corrections*.
* Positions are estimated when a car has no recognisable lamp mesh.
* Track lamps are only created on request.

Characters: see [DRIVER_STUDIO.md](DRIVER_STUDIO.md#limits). Mods with scrambled
geometry are refused.

## Not validated
* **No audio has been listened to.** Only numeric checks.
* In a real window, with simulated input, only the Garage, path drawing, event
  list, Preview Drive and Bake Everything were exercised. **Nobody has clicked
  through the interface by hand.**
* **Telemetry has only been tested with synthetic packets.** No game was run.
  The FH6 packet layout comes from a third-party description.
* The modal track import (Esc, progress bar) and drawing a path onto a road were
  not exercised in a real window.
* Cycles was only checked with one CPU still.
* **Windows** and **Blender 4.5 LTS / 5.0-5.2** are untested. Only Blender 5.3.1
  on Linux has been used.

## Interior
* Detection depends on how the car was modelled. In the 16 cars tested:
  several AC cars have no separate pedal meshes (Miata, AE86, Supra, R34, G80);
  FH6 F40 has no clutch pedal mesh; no lever was found on Quattroporte, the
  modded R34, Panamera and RS 6; no windows on the modded R34 and G80. Use the
  manual assignment tools.
* Transmission type comes from tags or audio settings; the gear count is
  estimated (6, or 5 for FH6 cars before 2000). Change it in the panel.
* Boot deformation is a simple weighting; some boots show a small gap.
* Lowered glass of some doors can show slightly through the lower skin.
* Pedal travel, lever throw and window travel are estimates.
* Paddles, sunroof, wipers and instrument needles are not animated.

## Gear, rpm, load
Estimated from motion. Not a drivetrain, clutch or tyre simulation. AC telemetry
clutch is not recorded (its meaning in the packet is unconfirmed).

## Sound
* FH6 engine recordings are encrypted: FH6 cars always sound synthetic.
* AC reconstruction guesses layers from names; banks without speeds in names or
  with Vorbis audio fall back to synthesis. Interior recordings are used only
  when a bank labels them.
* Procedural voices are artificial and not specific to a car model.
* One surface per bake; no echo, reverb, wind or rain; no occlusion by scenery.
* Doppler ignores the movement of the sound within the car.
* Audio must be baked again after changing the animation (*Check Audio* says so).
* Loop points are edited in the profile file, not in the UI.

## Forza Horizon 6
* Tyre radius and width are estimated from wheel arches and ride height.
* Stock configuration and factory paint only. Material channels are heuristic.
* A game update can change formats; the importer then reports an error.
* BMW E46 M3: no steering wheel is found, one gauge texture is missing.

## Assetto Corsa
* `data.acd` is never opened. CSP extensions are not read.
* Cars without an exhaust mesh name get a default flame position.

## Rig, style, effects
* Suspension is visual only. Ground following uses one ray per wheel.
* In daylight, fence and foliage shadows keep their holes, which makes Eevee
  redraw shadows at every sample: expect renders several times slower than at
  night on a large track. A track imported before this change must be imported
  again to get the faster shadows.
* *Arrow* toon lighting (and so toon in Cycles) ignores lamps, headlights and
  shadows; only the sky preset tints it. Halftone is screen-space.
* *Scene Lights* toon thresholds were tuned on the five sky presets; very strong
  or very weak custom lighting may need lamp power adjusted.
* Smoke is not a fluid simulation; skid marks are flat; effects must be
  regenerated after the animation changes. Flames are artistic.

## Garage, paint, previews
* FH6 has no readable thumbnails (0 of 705 entries): render them one at a time.
  596 of 599 AC entries have their own picture.
* Paint swatches are illustrations. *Render This Car* shows the real result.
* *Cover Skin* hides painted decals; untick it to tint and keep them. Cars
  imported before 0.3.1 need *Restore Original* once.
* The car preview cache is limited to 200 MB.

## Setup Wizard / Gacha Setup
Its 3.9.4 updater module fails on Python 3.14 (`KeyError: '__annotations__'`),
with or without Apex Studio. With that file fixed, both add-ons enable in either
order, twice, without errors (isolated profile).
