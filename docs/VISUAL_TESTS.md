# Visual tests

## 0.3.1 (looked at)
| Check | Outcome |
|---|---|
| Hand on rim, close-up (Perlica, E30) | fingers wrap the rim; before: hovering outside it |
| Full lock sequence | hands stay near the rim, one lets go at a time |
| Seated side views, six characters | hands on the wheel; knees high with virtual pedals |
| Paint on E30 "jet black" | before: colour had no effect; after: red |
| FH6 and AC preview renders | pass |
| Window: gallery, collapsed panels, drawn path and markers | pass |

Rendered with `tests/blender/visual.py` (plus close-up variants) and looked at.
Images contain game content, so they stay out of the repository
(`test_output/` is ignored). Cars: AC `ks_mazda_miata`, FH6
`TOY_34_SupraMkIV_95`.

| Check | Outcome |
|---|---|
| Realistic studio, AC and FH6 | pass |
| Retro Cel, Anime (arrow light), Manga | pass |
| Manga in Cycles | pass; studio floor also reads as flat |
| Front wheels at full lock | pass |
| Suspension lowered / pitched | pass; extreme values push tyres into arches |
| Brake lamps off vs on | pass; the difference is modest in a bright studio |
| Brake disc glow | pass; pale under AgX |
| Burnout smoke | pass; soft, not a fluid simulation |
| Dust | weak: hard to see on a light floor |
| Exhaust flames | pass |
| Headlight beams (dark scene) | pass, subtle |
| Speed lines | pass |
| Curved path, three frames | pass: car follows the curve and heading |
| Two cars together | pass |
| Cameras: front rolling, wheel, orbit, driver, dashboard, interior | pass after fixes |

## Defects found this way and fixed
* AC damage normal map crumpled the paint.
* Wheel blur discs and opaque lenses on import.
* FH6 carbon bonnet looked plain grey; red rear lenses never lit.
* FH6 distance-only meshes were stacked inside the cabin, burying the Supra's
  steering wheel.
* Interior and driver cameras were placed inside trim.
* Cars went dark after driving away from the studio lights.
* Manga style turned red paint white; smoke and flames looked wrong.

## Not looked at
Rear/side/chase/low bumper/roadside/showroom/drift tracking cameras, volumetric
smoke, spray, gravel, sparks, wet floor, HDRI, Comic / Semi-Stylized / Stylized
Showcase styles, and any car other than those listed above and the Acura
Integra (import, doors, hood, lamps).

## 0.2 interior (2026-12-10)
`tests/blender/visual_interior.py` (E30, FH6 and AC Miata/Supra, AE86, M3 GT2,
Wrangler) and a flat-colour glass check (E30, FH6 Miata, RS 6).

* Lever reaches different gates; sequential lever rests in the centre.
* Fixed during the checks: E30 and Supra boots did not follow the stick;
  lowered AE86 glass showed through the door.
* Pedals move forward when pressed.
* Side glass only slides; windscreen and fixed quarter glass stay; 4-door rear
  windows work.
* Remaining: thin dark crescent beside the AC Supra boot; faint glass visible
  low on the AE86 door.
* Not looked at: RHD driver view, automatic selector, cel-shaded windows,
  pop-up lamps close up.
