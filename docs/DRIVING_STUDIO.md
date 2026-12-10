# Driving Studio

1. Rig the car. **Draw Driving Path**, then click points in a 3D view. The path
   starts at the car. *Backspace* removes the last point, *Enter* or right click
   finishes, *Esc* cancels. Points go on the **Ground** object if one is set in
   Bake Options, else on a flat plane at the car's height.
2. **Edit Path** toggles curve edit mode; press it again to refresh markers.
   **Reverse Direction** reverses travel (not reverse gear): events stay at the
   same places and left drifts become right drifts.
3. Add events at a percentage of the path length. Editing the curve keeps the
   percentages. Click an event in the list to change or move it.
   * *Speed Point*: target km/h; interpolated between points, limited by the
     acceleration and braking values.
   * *Drift Zone*: signed angle (+ left), entry/exit length, smoke, handbrake.
     Where zones overlap the higher priority, then the later one, wins.
   * *Braking Zone*: progressive slow-down to an exit speed.
   * *Stop Point*: stand still for the hold time, then drive on or end there.
4. **Preview Drive** keys the car and seated characters and plays it (no effects
   or sound). It uses the same solver as the final bake.
5. **Bake Everything**: vehicle motion, interior, characters, effects, sound, as
   ticked in Bake Options. Sound is off by default. *Esc* stops between stages;
   a failing stage is named and finished stages are kept. Repeating it does not
   duplicate anything.

The path sets the end frame. Your previous `CTRL_Master` animation is copied to
an action ending in `_BeforePath`. A `drift_angle`, `handbrake` or `smoke`
channel you keyed yourself is not overwritten.

Limits: speeds are a kinematic profile, not vehicle physics. Terrain following
uses the existing ground rays and was not tested on hilly roads. Closed loops
drive one lap. Reverse gear along a path is not provided.
