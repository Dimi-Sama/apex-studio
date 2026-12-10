# Technical research

Facts established while building, on the installed games (FH6 build 26910878,
AC build 14923034).

## Environment
Blender 5.3.1 (Python 3.14, numpy bundled), CachyOS, Ryzen 7 7800X3D, RTX 5080.

## Assetto Corsa
* 599 car folders; 576 have packed `data.acd`, 103 an unpacked `data/` folder.
* `data.acd` is deliberately left alone. Wheel size and position come from the
  `WHEEL_*` nodes and tyre geometry.
* KN5 v1–6 is parsed by an independent reader. `txNormal` on damage shaders is
  the crumple map and must not be applied to an intact car.

## Forza Horizon 6
* 705 car archives in `media/Cars`, ordinary deflate ZIPs; shared data in
  `Cars/_library`.
* Assets are 'Grub' bundles: Mesh 1.12, Model 1.4, VertexLayout 1.1, carbin
  version 7 (all 705 car carbins parse).
* The carbin matrices are the reliable part placement. Skeleton wheel bones are
  placeholders on some cars. Doors contain both sides keyed to separate bones,
  and right-side parts are often mirrored left files, so side is decided from
  where geometry ends up.
* Material parameter names are hashes; mostly, not always, CRC32 of the name, so
  an explicit table is used.
* BC4/BC5 **signed** textures are converted to unsigned blocks for Blender.
* The game database (tyre sizes and more) is encrypted and is not touched.

## Telemetry
* AC: Kunos UDP remote telemetry, port 9996, `RTCarInfo` 328 bytes.
* FH6 *Data Out*: 324 bytes assumed, from a third-party description
  (the official page could not be read). Unverified against the game.

## Design choices
| Choice | Why |
|---|---|
| Armature with simple-expression drivers | scrub-safe, saves without scripts |
| Analytic particles instead of simulation | exact at any frame, no cache files |
| Toon as material copies | lossless restore |
| Inverted-hull geometry nodes for outlines | works in Eevee and Cycles |

## References consulted
See [../THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md). `LKOLA/blender-kn5-addon`
and `PrintYourVehicle/forzatech-wrapper` carry no licence; none of their code is
used.
