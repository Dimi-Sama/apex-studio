# Test and performance report, 0.4.0

Machine: Ryzen 7 7800X3D, RTX 5080 16 GB, 32 GB RAM, CachyOS Linux (KDE),
Blender 5.3.1. No other machine, system or Blender version was tested.

## Automated suites
Run before any change (0.3.1) and again on the final code. No regression.

| Suite | Result |
|---|---|
| unit | 121 / 121 |
| integration | 15 / 15 |
| interior | 20 / 20 |
| driver | 21 / 21 |
| studio | 17 / 17 |
| world (new) | 20 / 20 |
| real_assets | 13 / 13 as expected (2 protected mods refused) |
| cars_v02 | 10 / 10 |
| audio_scenarios | 6 / 6 numeric checks |
| visual | ran without error |
| ruff | clean |

Package: built, validated, installed from the ZIP into an isolated profile,
117 files, no game asset inside. Disable and re-enable covered by `world.py`.
A scene made with the 0.3.1 ZIP opens in 0.4.0 with the car at the same place,
before and after rebuilding its rig.

Path tools were also run in a hidden window with simulated clicks, started from
the sidebar region: draw a path, mark Accelerate, Brake and Drift parts on it,
the settings dialog opens, Preview Drive runs.

## Real tracks
* Library: 47 tracks, 108 layouts, scanned in 0.04 s.
* AI lines: 130 read, 2 refused (empty files of a drift mod).
* Imported and looked at: Barcelona, Trento-Bondone, Imola, Black Cat County,
  Vallelunga, Nordschleife, LA Canyons, GTA V (mod), c1-midnight.
* Refused as protected: meihan_2020, shuto_revival_project_beta. One protected
  file of sunrise_circuit is left out with a note.

## Road driving
| Check | Result |
|---|---|
| Synthetic slope and bank | pitch 5.7 for 5.7 degrees, bank 8.0 for 8.0, worst height error 9 cm at the bank transition |
| Trento-Bondone climb (39 m) | worst height error 2.6 cm |
| Barcelona, Imola, Black Cat, Vallelunga | worst height error 4 to 6 mm |
| c1-midnight AI lap, tunnels and stacked roads | 13,020 frames, never off the road |
| Flattened c1 lines snapped again, compared with the game's heights | 0 samples missed, median 1.3 cm, worst 51 cm, none over 1 m |

## Large maps
One process per case, 1920 x 1080 display not involved, Eevee first still at
960 x 540.

| Case | Objects | Triangles | Textures | Import | First still | Peak RAM | .blend |
|---|---|---|---|---|---|---|---|
| LA Canyons east, original textures | 2536 | 11.7 M | 1132 MB | 23.5 s | 3.5 s | 8.8 GB | 550 MB |
| LA Canyons east, Road Only | 484 | 2.4 M | 12 MB | 3.4 s | 1.4 s | 2.9 GB | 84 MB |
| Nordschleife, 1024 | 3304 | 6.4 M | 575 MB | 14.7 s | 2.9 s | 5.9 GB | 262 MB |
| Nordschleife, 500 m around the grid | 376 | 0.7 M | 143 MB | 2.4 s | 1.9 s | 3.0 GB | 43 MB |
| GTA V mod, 700 m, 512 | 4609 | 22.8 M | 1878 MB | 60 s | 5.5 s | 15.1 GB | 981 MB |
| GTA V mod, 300 m, 512 | 2095 | 11.3 M | 882 MB | 29 s | 3.0 s | 8.5 GB | 485 MB |

The whole GTA V mod is estimated (3 s) at 50.8 M triangles, 10,287 materials and
12 GB; it was not imported. Viewport frame rate was not measured.

## Demonstrations (`test_output/v040`, not in git)
| File | Shows |
|---|---|
| A_track_import | Barcelona from the air |
| B_road_following | mountain road, AI line, chase camera |
| C_ai_racing_line | Imola, braking, speed, drift with smoke |
| D_night_driving | headlights lighting the road at night |
| E_braking_reverse | stop lamps, then reverse lamps |
| F_anime | stylised car, track and driver |
| G_*.png | large-map cases |
| H_complete_workflow | map, car, driver and passenger, drawn path, snap, bake |
| T_tunnels | stacked expressway |

Each has the `.blend` that made it. Videos are 5 to 8 s at 24 fps, 960 x 540,
about 0.2 to 1.2 s per frame in Eevee. They were checked from sampled frames,
not watched in motion.

## Screenshots
Real Blender windows in a headless `gamescope` display, with the installed ZIP,
driven by `tools/screenshots.py`. Unrelated panels are unregistered during each
shot. Clicks on the sidebar tab are simulated.

## State of the requested items
Implemented and tested: track browser, import, categories, import options,
remove and reimport, materials, five sky presets, wet road, lamps, environment
styles, Road Snap, AI lines, spawn points, vehicle lights, save and reopen.

Partial:
* Estimate gives memory, not import time.
* Lamps are found by mesh name only; tunnel lighting uses *Along Path*.
* Sound Lab is not run by *Bake Everything* unless ticked.
* Cycles: one CPU still. GPU rendering not tried.

Not tested:
* Esc and progress bar of the modal import, and drawing a path onto a road, in a
  real window. Their underlying code is tested.
* Nobody has clicked through the interface by hand.
* Sound was not listened to. Indicators and pop-up lamps were not checked by eye.
* Telemetry capture with a running game.

Limitations: see [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md).

Remaining optimisations: split large meshes for tighter area imports, stream or
proxy far scenery, share materials that differ only by name, a real low-beam
light pattern.
