# World Studio

Imports Assetto Corsa tracks for animation. The game folder is only read.

## What is read
| Source | Use |
|---|---|
| `ui/ui_track.json` (per layout) | name, country, length, preview, outline |
| `models.ini`, `models_<layout>.ini` | KN5 files with position and rotation |
| KN5 | meshes, transforms, materials, embedded textures |
| `data/surfaces.ini` + physics mesh names | drivable road and terrain |
| `AC_START_n`, `AC_PIT_n`, `AC_HOTLAP_START_n` | spawn points |
| `ai/fast_lane.ai`, `ai/pit_lane.ai` | editable curves |

Not read: `data.acd`, `ext_config.ini`, dynamic objects, animations. A file
carrying the CSP encryption marker holds decoy geometry and is refused.

## Memory
The index parses every file through `mmap` without geometry, so *Estimate* is
cheap. Import modes, the area filter and unticked files skip meshes before they
are read. Repeated meshes with the same material are instanced. Textures above
the limit lose their top mip levels. Nothing is decimated.

## Road Snap
The curve is resampled and each sample casts down on the road meshes, keeping
the hit nearest the previous height, so a bridge overhead or a road below is
ignored. Side probes give the bank, stored as curve tilt. *Undo Snap* restores
the drawn points.

## Lights
*Create Vehicle Lights* adds spot, area and point lights parented to the rig.
Their power is `apx_power` times the same rule that lights the lamp meshes.
Corrections are saved per car model in the extension's user folder.
