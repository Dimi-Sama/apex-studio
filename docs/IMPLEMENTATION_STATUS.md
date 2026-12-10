# Implementation status (0.1.0, 2026-12-10)

States: NOT_STARTED, IN_PROGRESS, IMPLEMENTED (no automated or recorded check),
TESTED_SYNTHETIC, TESTED_REAL_ASSET, BLOCKED, FAILED.

"Real asset" means run on cars from the installed games. Nothing here has been
tried by clicking in the Blender window.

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
| Pedals, gear lever, windows, pop-up lights, custom hinges | NOT_STARTED | |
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

## Commands and results

| Command | Result |
|---|---|
| `python3 -m unittest discover -s tests/unit -t .` | 28 passed |
| `blender -b --factory-startup --python-exit-code 1 --python tests/blender/integration.py` | 15/15 passed |
| `blender -b ... --python tests/blender/real_assets.py` | 13/13 cars clean |
| `uvx ruff check .` | passed |
| `python3 tools/build.py` | package built and validated |

"Clean" means: imports, validates, every image loads, rigs without errors, and
runs a preset, particles, flames, style and restore. It does not mean every
detail matches the game.

## Measured performance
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
