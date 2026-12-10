# Known limitations (0.3.0)

Characters: see [DRIVER_STUDIO.md](DRIVER_STUDIO.md#limits). Mods with scrambled
geometry are refused.

## Not validated
* **No audio has been listened to.** Only numeric checks.
* The panels were exercised in background mode (operators run) but **not clicked
  through in the Blender window**.
* **Telemetry has only been tested with synthetic packets.** No game was run.
  The FH6 packet layout comes from a third-party description.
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
* *Arrow* toon lighting has no cast shadows; halftone is screen-space.
* Smoke is not a fluid simulation; skid marks are flat; effects must be
  regenerated after the animation changes. Flames are artistic.
