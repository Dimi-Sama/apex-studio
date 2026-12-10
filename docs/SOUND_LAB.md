# Sound Lab (0.2)

Bakes the sound of one or all rigged cars to WAV files and adds them to the
Sequencer. It reads the same state as the animation: rpm, throttle, load, gear
changes, wheel slip, window and door openness, and the backfire events the
flames use.

## Sources, and what they are
| Source | What you hear |
|---|---|
| Assetto Corsa bank | **Reconstructed**: the car's own recorded loops, mapped by their names. Not the game's mix. |
| Procedural preset | **Synthetic**: original synthesis shaped by cylinder layout. Not a replica of any car. |
| FH6 car | **Synthetic**, chosen from the car's layout and aspiration. The game's loops are encrypted and not used. |
| My recordings | Your files. |

*Best Available* uses the AC bank when it can be read and understood, otherwise a
procedural voice, and the stored profile note says why.

Turbo, tyre, transmission, door, window and starter sounds are synthetic.
Backfire and shift one-shots come from the bank or your files when present.

## Listener
Exterior (from the active camera), Interior, Driver, Exhaust, Engine Bay,
Roadside, Chase, Auto (interior when the camera is inside the car). Outside, a
moving listener gives distance loss, panning and Doppler. Inside, muffling
lessens continuously as windows or doors open.

## Output
48 kHz stereo 24 bit by default (44.1/96 kHz, 16 bit available). Stems: Engine,
Exhaust, Tyres, Turbo, Transmission, Mechanical, Master; one file per car when
several are baked. Frame rates such as 30000/1001 are honoured.

*Preview 4 s* bakes from the current frame into Blender's temporary folder.
*Bake Audio* writes into the output folder and keeps relative strip paths. Only
strips created by Apex Studio are replaced or removed. *Check Audio* writes a
text report: missing files, how bank samples were mapped, and whether the bake is
out of date.
