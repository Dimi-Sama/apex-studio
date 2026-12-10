# Visual tests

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
