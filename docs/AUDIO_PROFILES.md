# Sound profiles and your own recordings

A profile stores settings and file paths, never audio. Saved profiles are small
JSON files in Apex Studio's user cache (`sound_profiles/`); a vehicle also keeps
its profile inside the `.blend`. Save under a new name to duplicate one.

## Folder of recordings
Name WAV, OGG or FLAC files with the engine speed they were recorded at:

    idle_900.wav  3000_on.wav  3000_off.wav  6000_on.wav  intake_4000_on.wav
    backfire_1.wav  shift.wav

`off`, `decel` or `coast` marks an off-throttle loop; `intake`, `engine` or
`bay` puts the loop in the Engine stem. At least two or three on-load speeds
are needed for a usable result. *Write Demo Loops* makes an original synthetic
set to try the path.

Choose *My Recordings*, the folder, then *Use This Sound*; *Save Profile* keeps
it.

## Loop points
Not editable in the UI. In the saved JSON each layer accepts `loop_start` and
`loop_end` (seconds, 0 = end), `crossfade` (seconds) and `gain`. Loops are
levelled and crossfaded automatically.

Only use recordings you have the right to use.
