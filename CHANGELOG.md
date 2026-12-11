# Changelog

## 0.4.0 - World Studio (in testing, not released)
* World Studio: browse Assetto Corsa tracks and layouts (search, favourites,
  thumbnails), import with modes, areas, texture limits, estimate, progress and
  cancel into an `Apex World` collection that can be removed on its own.
* World materials, five sky presets, wet road, a bounded number of real lamps,
  environment styles.
* Driving on roads: Road Snap (slopes, banking, bridges, tunnels), AI racing
  line and pit lane import, spawn points.
* Real vehicle lights (low, high, position, fog, brake, reverse, indicators)
  with automatic brake and reverse, keyable switches and per-model corrections.
* Toon styles follow the real lights in Eevee (new *Automatic* default): sky
  preset, sun and cast shadows, street lamps, headlights, coloured light and
  hard glints on paint and wet road. Cycles and *Arrow* lighting are tinted by
  the sky preset only.
* Much faster Eevee renders on large tracks: opaque surfaces no longer cast
  "transparent" shadows, flat blended decals cast none, and cut-out shadows are
  simplified at night. On one C1 night shot: 7.2 s to 1.8 s per frame (720p,
  24 samples, RTX 5080), with no visible difference.
* Mark **Accelerate**, **Brake**, **Drift**, **Stop** and **Set Speed** parts by
  clicking on the path. Accelerate can reach its speed in a chosen time.
* Changed: a speed now holds until another part changes it, instead of ramping
  slowly to the next speed point; a short braking part brakes inside itself.
* Fixed: Draw Path ignored clicks when it was started from the sidebar.
* **Continue Path** chains more driving after the end of a path; events stay
  where they were.
* Much faster Preview Drive and baking on large tracks (meshes and lights are
  hidden while the rig is sampled). One 1157 m C1 drive: 160 s to 10 s, same
  keys.
* Fixed: a car that was moved or turned, or had Apply Transforms used on it,
  was driven offset from its path.
* Fixed: after Apply Transforms, or when a car's parts were moved without its
  rig, a seated character landed where the car used to be.
* Fixed: *Create / Rebuild Rig* put a moved car back at the origin.
* Fixed: the engine shake of the gear stick counted as shifting, so the driver
  kept a hand on it and leaned sideways for the whole drive.\n* Fixed: FH6 cars whose steering wheel sits in the column's file (Civic Type R
  1997 and 2007) had no wheel, so nobody could be seated.
* Fixed: *Create / Rebuild Rig* detached the car from its driving path.
* Fixed: parts named after another corner ("Tyre_RF" under `WHEEL_LR`) were
  attached to the wrong wheel. About 100 of 597 installed cars had such names.
* Fixed: tyre smoke and skid marks assumed ground at height 0.
* Fixed: manual gear keys were interpolated between gears.
* Fixed: static cameras were placed at height 0 on elevated roads.
* Fixed: protected tracks (decoy geometry) are detected and refused.

## 0.3.1
* Steering: hand-over-hand regrip, fingers close around the rim, grip lowered
  and seat slid further when the wheel is out of reach.
* Driver corrections per limb, saved per car; switch reach targets.
* Driving Studio: draw/edit/reverse paths, speed, drift, braking and stop
  events, Preview Drive, Bake Everything.
* Car gallery, on-demand previews, paint shop, engine audition, Basic/Advanced.
* Fixed: paint colour did nothing on texture-coloured paint.

## 0.3.0
* Driver Studio: import and map characters, seat drivers and passengers, drive
  hands, feet, torso and head from the car, bake or release.
* Mods with scrambled (protected) geometry are now refused. 0.1 and 0.2 listed
  three such mods (nohesi G80, bksy R34, M2 G87) as working; they were not.

## 0.2.0
* Moving interior: gear lever (H pattern, sequential, automatic) with boot,
  pedals, handbrake, side windows, pop-up lamps; driver attach points.
* Automatic shifts with clutch and throttle; one resolved vehicle state with
  explicit manual/generated priority.
* Sound Lab: AC bank reconstruction, procedural engines, your own loops, turbo,
  tyres, backfires shared with the flames, perspectives and Doppler, stems,
  Sequencer integration.
* Upgrade operator for 0.1 scenes.

## 0.1.0
First version: Assetto Corsa and Forza Horizon 6 importers, generic adoption,
vehicle browser, automatic rig, driving assistant and presets, Style Lab,
effects, telemetry capture, cameras and studio.
