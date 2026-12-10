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

## Rigs and formats
Rigify rigs are driven through their controls. Other humanoids get IK on their
deform bones (tested with a Mixamo-named fixture only; MMD names are mapped but
no PMX model was tried). `.blend` is tested; FBX and glTF use Blender's
importers and PMX needs MMD Tools, none of the three tried here. Scripts inside
character files are never run.

## Results with the supplied models (E30, 24 fps, 4 s manual drive)
Kafka (HSR), Soldier 11 (ZZZ), Lynae (WuWa), Perlica (Endfield), Lucia (PGR),
FemaleMc (NTE): all map automatically, hands and feet within about 1 cm of
their targets, bake equal to live. Perlica was also seated in AE86 and Supra
(right hand drive), FH6 Miata, RS 6, Countach and Wrangler; in the two
right-hand-drive cars the shifting hand misses by up to 2 cm.

## Limits
* No hand-over-hand steering: past the hand turn limit the rim slides.
* Hair, coats and skirts do not collide or hang under gravity (Kafka's coat
  sleeves stay stiff). The clipping figure is a rough estimate; feet and legs
  often read as 10-30%.
* Some characters lean forward noticeably to reach the wheel.
* No entry/exit, seatbelt, window or engine-start actions, no paddles.
* Cars without pedal meshes use virtual foot targets.
* Re-seating discards hand edits to helper objects. A duplicated car does not
  duplicate its occupants. Update the animation after changing the car's.
* Four characters: about 16 s to animate 5 s of motion, 31 fps evaluation.
* Panels were run headless, never clicked.
