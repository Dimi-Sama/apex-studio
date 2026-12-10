# Driver Studio (0.3)

## Use
1. Import and rig a car (Garage, Rig).
2. Add-on preferences: set **Character Folder** and, if textures are missing,
   **Character Textures**. Nothing in those folders is modified.
3. **Driver Studio**: *Scan Character Folder* > *Import Character*, or pick one
   already in the scene.
4. **Seating**: choose seat and preset, *Seat Character*. Change offsets, then
   *Apply Seat Settings*.
5. **Driving Animation**: animate the car first, then *Animate from Car*.
6. *Bake* writes ordinary keys into a copy of the character's action.
   *Back to Live* undoes it. *Release* removes everything Apex added.

Set a hand, foot, torso or head influence to 0 to animate it yourself.
Helper objects (collection `APX_Drivers`) can be moved to fine-tune a grip.

## Steering, shifting, corrections
* **Hand over Hand** (default): hands follow the wheel up to the turn limit,
  then one lets go and takes it again, never both, never crossing. Needs
  *Animate from Car*; before that the hands follow up to the limit only.
  **Fixed Grip** lets the rim slide.
* The shifting hand reaches before the lever moves, on a small arc, and returns.
  Lead-in, hold, return and arc height are in Advanced Mode, as are grip
  position per hand, wrist roll and finger strength.
* *Hand and Foot Corrections*: show or pick a target, move it, **Save**. Saved
  per character, car model and seat in the character's data (save the .blend).
* **Left/Right Hand Reach** keys a hand to a target you place on a window switch
  or start button, around the current frame.

## Rigs and formats
Rigify rigs are driven through their controls. Other humanoids get IK on their
deform bones (tested with a Mixamo-named fixture only). Choose a character
already prepared by Setup Wizard or another tool with the eyedropper: no
re-import or re-rig is needed. `.blend` is tested; FBX and glTF use Blender's
importers and PMX needs MMD Tools, none tried here. Scripts inside character
files are never run.

## Results with the supplied models (0.3.1)
All six (HSR, ZZZ, WuWa, Endfield, PGR, NTE) map automatically. Largest gap
between a hand or foot and its target over a 6 s drive with full-lock steering:

| Character | Car | Side | Hands | Note |
|---|---|---|---|---|
| Kafka | AC BMW E30 | LHD manual | 0.01 cm | |
| Perlica | AC Supra | RHD manual | 0.9 cm | virtual pedals |
| ZZZ | AC AE86 | RHD manual | 1.7 cm | virtual pedals |
| Lucia | AC Panamera | LHD sequential | 1.3 cm | reported unreachable |
| FemaleMc | AC Miata | LHD manual | 0.01 cm | virtual pedals |
| Perlica | AC Audi TT Cup | LHD sequential | 0.01 cm | |
| FemaleMc | FH6 Countach | LHD manual | 0.01 cm | handbrake out of reach |
| Lynae | FH6 Miata | LHD manual | 0.01 cm | |
| Kafka | FH6 RS 6 Avant | LHD | 0.01 cm | no lever |
| ZZZ | FH6 Wrangler | LHD manual | 0.01 cm | handbrake out of reach |

Not usable for seating: FH6 `MAZ_00_MX5Cup_17` (rig fails: wheel sides) and
`AUD_RS6_15` (no steering wheel detected).

These figures are bone against target. Finger contact with the rim was measured
and looked at for Perlica on the E30; on other models fingers may sit slightly
off or into the rim.

## Limits
* Regrips use a smooth arc, not a crossing hand-over-hand.
* Hair, coats and skirts have no collision or gravity. The clipping figure is a
  rough estimate.
* Some characters lean forward (up to 26 degrees) to reach the wheel.
* No entry/exit (not wanted), seatbelt or paddles.
* Cars without pedal meshes use virtual foot targets.
* Four characters: 3.4 s to animate 5 s of motion, 3.1 s to bake, 40 fps playback.
* A scene seated with 0.3 keeps fixed grips until *Apply Seat Settings*.
