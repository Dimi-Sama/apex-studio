# User guide

All panels are in the 3D viewport sidebar, tab **Apex Studio**.

## Game paths

Steam libraries are found automatically (native, Flatpak, `libraryfolders.vdf`,
`/mnt/*/SteamLibrary`, `/run/media/<you>/*/SteamLibrary`). If a game is not
found, set its folder in **Preferences > Add-ons > Apex Studio**.

The Garage shows one of: *Not detected, Installing / updating, Partial install,
Ready, Ready (import verified), Unsupported version*.

## Browsing

Search, filter by make, year, originals, mods, favorites or recent. The list is
cached; **Refresh** only re-reads cars that changed. `Esc` cancels a scan.
Browsing never loads meshes.

## Importing from Assetto Corsa

Pick a skin and LOD, then **Import Car**. Mods with packed `data.acd` import
normally; wheel sizes are then measured from the model. Encrypted or broken KN5
files are reported and skipped.

## Importing from Forza Horizon 6

Cars are read from `media/Cars/<car>.zip` and the shared `_library` archives.
**Factory Paint** selects the colour number; all factory colours are also
listed in the Materials panel after import. Only the stock configuration is
imported.

Tyre sizes are **estimated** (the game's database is encrypted). If a car looks
wrong, set *Front/Rear Tyre Radius* before importing, or adjust
**Rig > Wheel radius overrides** (rolling speed only).

## Other formats

Import FBX, OBJ or glTF with Blender, select the car's meshes, then
**Garage > Adopt Selected Meshes**. Choose which way the car faces.

## Rig

**Create / Rebuild Rig** keeps your animation. Controllers:

| Controller | Use |
|---|---|
| `CTRL_Master` | move the whole car |
| `CTRL_Drift` | extra yaw |
| `CTRL_Body` | heave, pitch, roll by hand |
| `CTRL_Suspension_*` | wheel travel |
| `CTRL_Wheel_*` | per-wheel offsets |
| `CTRL_Steering` | rotate to steer |
| `CTRL_Door_*`, `CTRL_Hood`, `CTRL_Trunk`, `CTRL_Spoiler` | only on cars that have them |
| `CTRL_Speed`, `CTRL_Throttle`, `CTRL_Braking`, `CTRL_Handbrake` | sliders |

Keyframeable values (steering, drift angle, ride height, lights, doors…) are in
the Rig panel.

### Fixing detection

Select meshes in the viewport, then in **Rig > Fix detection**:

* **Set Wheel** – attach meshes to FL/FR/RL/RR (wheel size is recalculated).
* **Set Hinged** – make them a door, hood, trunk, spoiler or steering wheel.
* **Set Part / Set Lamp / Set Material** – role, light group, material class.
* **Wheel to Cursor / Hinge to Cursor / Hinge axis** – move pivots.
* **Save / Load Preset** – reuse a mapping.

If wheels are missing or swapped, rigging is refused with the reason.

## Animation

**Manual:** key `CTRL_Master`, then **Drive > Solve Wheels + Suspension** for
the frame range. Solving computes wheel rotation, steering, pitch, roll and
braking into separate `*_auto` channels, so your own keys are never replaced.
Re-solve after changing the motion. Choose a *Ground* mesh for wheels to follow
it. *Handbrake* locks the rear wheels.

**Driving Studio:** mark parts of the path by clicking **Accelerate**, **Brake**,
**Drift**, **Stop** or **Set Speed**, then the path in the 3D view. A speed holds
until another part changes it. *Reach It In* sets a launch time; 0 reaches the
speed at the end of the part. **Draw Driving Path** starts at the car, **Continue Path**
adds more driving after its end (events keep their distance). While driving, the
path decides where the car is; moving or turning the rig and drawing again
starts the new path from there.

**Path:** create or pick a Bezier curve, set Start/End and easing, **Drive Along
Path**. Curve tilt banks the car. Drift is independent: key *Drift Angle*.

**Speed keys:** key *Speed Target* and *Steering*, then **Drive From Speed Keys**.

**Presets:** showcase, cruise, highway, hard acceleration, emergency brake,
burnout, rolling burnout, drift, donut, reverse parking, jump, suspension,
doors, engine start. They write ordinary keyframes.

**Bake** turns drivers and constraints into keys; **Push Down to NLA** lets you
layer more animation on top. Rebuild the rig to get live behaviour back.

## Materials

Paint colour and finish, wheels, calipers, interior, glass, carbon coat and
dirt. **Reset Materials** returns to the imported look. **Find Missing
Textures** relinks images from a folder.

## Style Lab

Choose a style and **Apply Style**; **Restore Realistic** switches back without
re-importing. Originals are never edited.

* **Automatic** (default) picks *Scene Lights* in Eevee and *Arrow* in Cycles.
* *Scene Lights* (**Eevee only**) keeps flat cel colours and multiplies them by
  the light each surface receives: sky, sun and cast shadows, lamps,
  headlights, with hard glints. Day, sunset, night and rain need no setting.
* *Arrow* lighting works in Eevee and Cycles; rotate `APX_ToonLight`. It ignores
  scene lights and shadows; a World Studio sky preset only tints it.
* A scene styled with an older version keeps its old materials: apply the style
  again.

Sliders control reflections, bands, shadows and rim light. Select a part to edit
its material's thresholds. Outlines: Clean, Arcade, Manga, Heavy Ink; exclude a
part with *No Outline on This Part*.

## Effects

Set Start/End, then generate. Effects are baked from the animation, so
**regenerate after changing it**. Any frame renders correctly without playing
from the start.

* Tyre effect: smoke, dust, spray, gravel, sparks. Triggers: burnout, drift,
  hard braking, driving, or the manual *Smoke* channel.
* Exhaust flames: backfires on throttle lift and gear changes, or the manual
  channel. Move the arrow empties (or **Add Exhaust at 3D Cursor**) to adjust.
* Brake heat, headlight beams, stylized speed lines.

## Cinematic

Camera presets (rolling, chase, bumper, wheel, interior, driver, dashboard,
orbit, roadside, showroom, drift tracking), shake, follow smoothing, and a
studio with optional wet floor or your own HDRI.

## Telemetry

Recording listens on `127.0.0.1` only while you record.

* **Assetto Corsa:** start a session, then **Start Recording** (UDP port 9996).
* **Forza Horizon 6:** in the game's settings enable *Data Out*, IP `127.0.0.1`,
  port `5606`, then **Start Recording**.

**Stop** saves an `.apxrec` file. **Apply Recording** writes editable keyframes
from the car's current position, with trim, speed, smoothing, rotation,
influence and key reduction.

> Not yet tried against a running game. See known limitations.

## Troubleshooting

* *Car is black or untextured:* viewport shading must be Material or Rendered.
* *Rig refused:* assign the wheel named in the message.
* *Wheels spin the wrong amount:* check the radius overrides, then re-solve.
* *No smoke:* nothing triggered it; use a burnout or drift preset.
* *Toon looks flat in Cycles:* use *Arrow* lighting.
* **Diagnostics > Write Report** lists detection, import results and the last
  error.

## Interior and gearbox
Open **Interior and Gearbox**. Click a gear button to key a manual gear, or use
*Generate Gear Changes* after animating the car. Windows have a slider each.
See [INTERIOR_RIG.md](INTERIOR_RIG.md).

## Sound
Open **Sound Lab**, choose a source if *Best Available* is not what you want,
set the listener, then *Preview 4 s* or *Bake Audio* (save the .blend first).
See [SOUND_LAB.md](SOUND_LAB.md).
