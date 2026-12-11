# Implementation status (0.4.0)

States: NOT_STARTED, IN_PROGRESS, IMPLEMENTED (no automated or recorded check),
TESTED_SYNTHETIC, TESTED_REAL_ASSET, BLOCKED, FAILED.

## Added in 0.4
| Area | State | Notes |
|---|---|---|
| Track browser, layouts, estimate | TESTED_REAL_ASSET | 47 tracks, 108 layouts scanned |
| Track import, materials, remove | TESTED_REAL_ASSET | seven tracks; looks judged on renders |
| Modal import: progress and Esc | IMPLEMENTED | the cancel path of the builder is tested, not the key |
| Large-map options | TESTED_REAL_ASSET | see the test report |
| Road Snap | TESTED_REAL_ASSET | slopes, banking, stacked expressway |
| AI line and pit lane | TESTED_REAL_ASSET | 130 lines read, 2 empty ones refused |
| Spawn points | TESTED_REAL_ASSET | |
| Sky presets, wet road, lamps | TESTED_SYNTHETIC | presets seen on real tracks |
| Environment styles | TESTED_REAL_ASSET | |
| Vehicle lights | TESTED_REAL_ASSET | indicators not checked by eye |
| Cycles | IMPLEMENTED | one CPU still |

## Added in 0.3 and 0.3.1
| Area | State | Notes |
|---|---|---|
| Driver and passengers | TESTED_REAL_ASSET | six characters |
| Hand-over-hand, finger wrap, corrections | TESTED_REAL_ASSET | fingers checked on one model |
| Switch reach target | TESTED_SYNTHETIC | |
| Path drawing (modal) | TESTED_SYNTHETIC | simulated clicks in a window |
| Path events, preview, Bake Everything | TESTED_REAL_ASSET | |
| Car gallery and previews | TESTED_REAL_ASSET | |
| Paint shop | TESTED_REAL_ASSET | |
| Engine audition | TESTED_REAL_ASSET | file written; not listened to |
| Style and preset thumbnails, character thumbnails | NOT_STARTED | |
| Audio quality changes | NOT_STARTED | no listening feedback yet |
| Clipping markers and hair/cloth correction | NOT_STARTED | estimate only |

## Earlier areas
Rows below date from 0.2.

| Area | State | Notes |
|---|---|---|
| Steam / game detection | TESTED_REAL_ASSET | AC and FH6 on this machine |
| Vehicle catalogue and browser | TESTED_REAL_ASSET | data layer; UI run headless only |
| AC importer | TESTED_REAL_ASSET | 6 cars |
| FH6 importer (stock cars) | TESTED_REAL_ASSET | 7 cars |
| FH6 upgrade parts, liveries | NOT_STARTED | |
| Adopting other meshes | TESTED_SYNTHETIC | |
| Realistic materials and controls | TESTED_REAL_ASSET | |
| Automatic rig, manual fixes, mapping presets | TESTED_REAL_ASSET | manual fixes: synthetic |
| Gear lever, pedals, handbrake, windows, pop-ups | TESTED_REAL_ASSET | 16 cars, detection varies per car |
| Gearbox layouts, shift generation, manual priority | TESTED_SYNTHETIC | seen on real cars |
| Manual part assignment, pivot and travel | TESTED_SYNTHETIC | |
| Driver attach points | TESTED_SYNTHETIC | |
| Upgrade of 0.1 scenes | TESTED_REAL_ASSET | scene made by 0.1.0 |
| AC bank reconstruction | TESTED_REAL_ASSET | numeric, not listened to |
| FH6 game recordings | BLOCKED | encrypted |
| FH6 effect banks (Vorbis) | NOT_STARTED | |
| Procedural engines, turbo, tyres, transmission | TESTED_SYNTHETIC | not listened to |
| Own recordings | TESTED_SYNTHETIC | WAV; OGG/FLAC path not run |
| Perspectives, Doppler, cabin, stems, Sequencer | TESTED_SYNTHETIC | and real-car scenarios |
| Paddles, sunroof, wipers, cluster, reverb | NOT_STARTED | |
| Solver, paths, presets, bake, NLA | TESTED_SYNTHETIC | presets and path also on real cars |
| Vehicle duplication, several vehicles | TESTED_SYNTHETIC | two real cars rendered together |
| Style Lab and outlines | TESTED_REAL_ASSET | Eevee and one Cycles render |
| Tyre particles, flames, brake glow, beams, speed lines | TESTED_REAL_ASSET | |
| Heat distortion | NOT_STARTED | |
| Camera presets and studio | TESTED_REAL_ASSET | 6 of 13 presets looked at |
| User HDRI | IMPLEMENTED | |
| AC telemetry capture | TESTED_SYNTHETIC | no running game |
| FH6 Data Out capture | TESTED_SYNTHETIC | packet layout unverified |
| Applying recordings | TESTED_SYNTHETIC | |
| UI panels and operators | IMPLEMENTED | run headless, never clicked |
| Windows | NOT_STARTED | untested |
| Blender 4.5 LTS / 5.0-5.2 | NOT_STARTED | untested |

## Commands and results (0.3.1)

| Command | Result |
|---|---|
| `python3 -m unittest discover -s tests/unit -t .` | 97 passed |
| `... integration.py` / `interior.py` | 15/15, 20/20 |
| `... driver.py` / `studio.py` | 21/21, 11/11 |
| `... real_assets.py` | 13/13 as expected (2 protected mods refused) |
| `... cars_v02.py -- OUT` | 10/10 |
| `... audio_scenarios.py -- OUT` | 6/6 numeric checks |
| `... migration.py`, `migration_v02.py` | OK; a 0.3 scene opens and animates |
| ZIP installed in an empty profile | gallery, preview, import, paint, audition, re-enable |

## Interior and audio per car

| Car | Side | Gearbox | Lever | Pedals | Windows | Handbrake | Pop-ups | Doors | Audio |
|---|---|---|---|---|---|---|---|---|---|
| AC `ks_mazda_miata` | LHD | manual 6 | yes | 0 | FL FR | yes | 1 | 2 | AC bank |
| AC `ks_toyota_ae86_drift` | RHD | manual 6 | yes | 0 | FL FR | - | 2 | 2 | AC bank |
| AC `bmw_m3_e30` | LHD | manual 6 | yes | 3 | FL FR | - | 0 | 2 | AC bank |
| AC `bmw_m3_gt2` | LHD | sequential 6 | yes | 3 | FL FR | - | 0 | 2 | AC bank |
| AC `ks_toyota_supra_mkiv` | RHD | manual 6 | yes | 0 | FL FR | - | 0 | 2 | AC bank |
| AC `ks_maserati_quattroporte` | LHD | sequential 6 | no | 3 | FL FR | - | 0 | 2 | procedural |
| AC `nohesi_bmw_m3_g80` | LHD | automatic 6 | yes | 0 | - | - | 0 | 0 | procedural |
| AC `bksy_nissan_skyline_r34_vspec` | RHD | manual 6 | no | 0 | - | - | 0 | 0 | AC bank |
| FH6 `MAZ_Miata_94` | LHD | manual 5 | yes | 3 | FL FR | yes | 2 | 2 | procedural |
| FH6 `FER_F40_87` | LHD | manual 5 | yes | 2 | FL FR | - | 2 | 2 | procedural |
| FH6 `AUD_RS6Avant_21` | LHD | sequential 6 | no | 3 | FL FR RL RR | - | 0 | 4 | procedural |
| AC `ks_nissan_skyline_r34` | RHD | manual 6 | yes | 0 | FL FR | - | 0 | 2 | procedural |
| AC `ks_porsche_panamera` | LHD | sequential 6 | no | 0 | FL FR | - | 0 | 2 | AC bank |
| FH6 `JEE_Wrangler_12` | LHD | manual 6 | yes | 3 | FL FR | yes | 0 | 2 | procedural |
| FH6 `TOY_SupraRZ_98` | RHD | manual 5 | yes | 3 | FL FR | - | 0 | 2 | procedural |
| FH6 `LAM_Countach_88` | LHD | manual 5 | yes | 3 | FL FR | yes | 2 | 2 | procedural |

## 0.2 performance
Same machine. Procedural audio: 10 / 30 / 60 s in 0.19 / 0.80 / 1.55 s. AC bank
bake with stems from a 4-car scene: 0.74 / 1.67 / 3.08 s. Four cars mixed, 10 s:
3.0 s. Shift generation for 60 s: 0.9 s. Frame evaluation with four rigged cars:
about 1200 fps headless (no drawing).

## 0.1 import performance
Ryzen 7 7800X3D, RTX 5080, Blender 5.3.1, background mode.

| Game | Car | Meshes | Triangles | Parse s | Build s | Rig s | Style s | Smoke s | Flames s |
|---|---|---|---|---|---|---|---|---|---|
| AC | ks_mazda_miata | 153 | 197,414 | 0.06 | 0.58 | 0.02 | 0.13 | 0.12 | 0.89 |
| AC | bmw_m3_e30 | 167 | 117,947 | 0.04 | 0.39 | 0.02 | 0.13 | 0.12 | 0.86 |
| AC | ks_toyota_ae86_drift | 152 | 206,910 | 0.05 | 0.53 | 0.02 | 0.13 | 0.11 | 0.86 |
| AC | bksy_nissan_skyline_r34_vspec | 204 | 756,596 | 0.14 | 1.46 | 0.02 | 0.23 | 0.12 | 0.88 |
| AC | bmw_m2_g87_mlz | 240 | 551,414 | 0.13 | 1.21 | 0.02 | 0.18 | 0.13 | 0.88 |
| AC | bmw_m3_gt2 | 209 | 114,963 | 0.04 | 0.43 | 0.02 | 0.14 | 0.12 | 0.87 |
| FH6 | MAZ_Miata_94 | 355 | 238,252 | 0.31 | 1.33 | 0.04 | 0.29 | 0.15 | 0.90 |
| FH6 | ACU_Integra_23 | 562 | 287,416 | 0.46 | 2.36 | 0.07 | 0.52 | 0.18 | 0.95 |
| FH6 | TOY_34_SupraMkIV_95 | 542 | 319,649 | 0.45 | 2.44 | 0.07 | 0.52 | 0.18 | 0.94 |
| FH6 | BMW_E46M3_05 | 420 | 202,081 | 0.38 | 1.60 | 0.05 | 0.37 | 0.16 | 0.91 |
| FH6 | FER_F40_87 | 420 | 282,671 | 0.37 | 1.82 | 0.05 | 0.40 | 0.15 | 0.92 |
| FH6 | JEE_Wrangler_12 | 464 | 259,458 | 0.41 | 2.02 | 0.05 | 0.45 | 0.17 | 0.93 |
| FH6 | LAM_Countach_88 | 397 | 199,398 | 0.35 | 1.61 | 0.05 | 0.38 | 0.15 | 0.92 |

Eevee still of one FH6 car at 1920x1080: 3.7 s for the first render, 0.8 s for
the next. Viewport playback speed was not measured.
