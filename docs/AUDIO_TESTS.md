# Audio tests

**Nobody has listened to this audio.** The checks below are numeric; they find
broken output, not bad sound. How realistic it sounds needs your ears.

## Automated
`tests/unit/test_sound.py`: WAV 16/24 round trip, limiter ceiling, loop
continuity, firing frequency per layout, determinism, silence when the engine is
off, sample pitch and crossfade, backfire timing, tyre slip gating, blow-off on
lift, cabin opening, Doppler frequency (matches the formula within 6 Hz),
duration at fractional frame rates, stems summing to the master, profiles,
missing files, AC name rules.

## Scenarios (`tests/blender/audio_scenarios.py`, real cars)
All six had the exact expected duration, peak 0.89 (-1 dBFS), no clipped
samples, DC under 0.01.

| | Scenario | Check | Result |
|---|---|---|---|
| A | stationary revving, Supra bank | each visible flame has a burst at that time | 5 of 5 |
| B | acceleration, E30 bank | same, plus gear changes | 7 of 7; changes 0-1-2-3-4-5 |
| C | drift, AE86 bank | numeric only | pass |
| D | roadside pass, procedural | level rises then falls | 0.04 0.08 0.25 0.21 0.07 0.04 |
| E | interior, window opens | energy above 2 kHz closed / open | 0.0032 / 0.0110 |
| F | Miata bank + Countach procedural | master and per-car files | pass |

Preview videos use the Workbench renderer: they are for checking timing.

## Level choice
Tyre noise was 1.5 times the engine during a burnout and was roughly halved.
This is a guess pending listening.
