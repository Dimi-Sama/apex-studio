# Architecture

```
importers/            game files -> VehicleAsset (numpy, no bpy)
  assetto_corsa/      KN5 reader, ini/json metadata
  forza_horizon_6/    zip access, Grub bundles, modelbin, carbin, materials
  generic.py          adopt meshes already in the scene (bpy)
  builder.py          VehicleAsset -> collections, objects, materials
core/                 data model, Steam discovery, catalogue, scene storage
materials/pbr.py      MaterialSpec -> Principled node trees, controls
rigging/              armature + drivers, manual mapping
animation/            pure motion solver, paths, bake, presets
style_lab/            toon node group, outline geometry nodes
vfx/                  geometry-node particles, flames, heat
telemetry/            UDP decoding, .apxrec, apply
cinematics/           cameras, studio
ui/                   preferences, properties, operators, panels
```

## Rules
* Parsers, solver, catalogue and telemetry do not import `bpy`, so they are unit
  tested without Blender.
* **Vehicle space:** metres, Z up, forward -Y, left +X, ground Z = 0.
  AC (Y up, +Z forward): `(x, y, z) -> (x, -z, y)`.
  FH6 (left-handed): `(x, y, z) -> (-x, -z, y)`, winding flipped.
* Everything a saved file needs is native: collections, ID properties, drivers
  using only Blender's *simple expressions*, node groups. A `.blend` plays
  without the add-on and without script auto-run.
* Solved motion lives in `*_auto` channels; manual channels and control bones
  are additive.
* Nothing runs in threads or handlers. One timer exists only while recording.

## Rig hierarchy
```
CTRL_Master > CTRL_Drift > MCH_Drift
  CTRL_Body > MCH_Body > hinged parts, lamps
  CTRL_Suspension_w > MCH_Steer_w (hub, caliper)
                        CTRL_Wheel_w > MCH_Spin_w (tyre, rim, disc)
```

## World Studio
* `world_studio/{tracks,classify,ai_line,roadline,textures,index}.py` are pure:
  library scan, categories, AI splines, projection of a path on road hits, and a
  geometry-free index of every KN5 of a layout (read through `mmap`).
* `world_studio/{materials,build,lighting,roads,thumbnails}.py` touch `bpy`.
  `build.build` is a generator so the modal operator can report progress and
  cancel; everything it makes carries `apx_world`.
* A path is projected once and stays a normal curve; bank is the point tilt.
  `curve["apx_unsnapped"]` keeps the drawn points.
* `rigging/lights.py` holds one rule table for emissive lamps and real lights,
  so both switch together. Light power is a driver on `apx_power`.

## Effects
Emission is sampled once into a point mesh (birth frame, origin, velocity).
Geometry nodes evaluate each particle from the current frame, which makes
scrubbing and out-of-order rendering exact.

## 0.2
* `importers/parts.py`, `*/interior.py`: find moving interior parts (no bpy).
* `rigging/interior.py`: their bones and drivers, and the `*_res` channels.
* `animation/{gearbox,drivetrain,state}.py`: pure shift, rpm and event logic;
  `animation/sync.py` samples the rig into `VehicleState`.
* `sound_lab/`: numpy-only rendering; `sound_lab/bake.py` is the only module
  that touches `bpy`.
* `core/upgrade.py`: 0.1 scene migration.
