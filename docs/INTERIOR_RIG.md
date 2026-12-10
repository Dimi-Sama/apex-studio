# Interior rig (0.2)

All parts are driven by rig properties, so they can be keyed like any other
control. Drivers are Blender "simple expressions": no script needs to be trusted.

## Parts and channels

| Part | Channel | How it moves |
|---|---|---|
| Gear lever | `gear` (-1 R, 0 N, 1..7) | two bones (roll, pitch) around a pivot below the knob; boot meshes deform |
| Pedals | `throttle`, `brake`, `clutch` | hinge at the game's pedal bone (FH6) or estimated |
| Handbrake | `handbrake` | hinge |
| Side windows | `window_FL/FR/RL/RR` (0 closed, 1 open) | slide down their own plane, parented to the door |
| Frameless doors | `frameless_drop` | window drops while the door is open |
| Pop-up lamps | `headlights_up` | hinge |

A mesh is moved wholly or partly: parts cut from a shared mesh use vertex
weights (`apx_part`), nothing is deleted.

## Gearbox
Manual H pattern (4 to 7 speeds), sequential, or automatic (P R N D order).
Reverse can sit left of 1st, left of 2nd, below/right of the last gear or beyond
the top gear; optional push-down. Paths between gates always cross neutral.
`CTRL_Shifter` offsets the lever by hand.

## Generated shifts
*Generate Gear Changes* (also run by *Solve*) writes `gear_auto`, `clutch_auto`,
`throttle_auto`, `rpm_auto` and the lever path as normal keyframes. Gear and
rpm are an estimate from wheel motion, not a drivetrain simulation.

Order of a manual shift: throttle off, clutch in, neutral, new gear, clutch out,
throttle on, with an optional rev-match blip on downshifts. Styles: Casual,
Sport, Race, Missed Shift.

## Which value wins
For gear, rpm, throttle, brake and clutch:

    result = manual   if override_<name> is 1, or nothing was generated
    result = generated otherwise

(`engine_running` 0 forces rpm to 0.) This replaces the 0.1 "largest value"
rule, which could not express a downshift, neutral or reverse. Keyed manual rpm,
clutch and brake, and applied telemetry, set the override automatically. Keyed
manual gear and throttle are used as the *intent* for generation.

## Fixing detection
Interior and Gearbox panel: pick a part, then *Assign Meshes* (whole meshes),
*Move Selected Vertices With Part* (Edit Mode selection), *Pivot to Cursor*, or
the travel button next to a window.

## Driver attach points
*Add Driver Attach Points* creates empties for hands, knob, handbrake, feet,
seat and head. They follow the moving parts. They are targets for a character
rig; Apex Studio does not animate a driver.
