# SPDX-License-Identifier: GPL-3.0-or-later
"""Forza Horizon 6: pick a procedural voice from the car's plain-text audio setup.

The game's engine loops (media/Audio/EngineSynth) are encrypted and are not
read, so nothing here sounds like the game's own recording.
"""
from .. import profiles

LAYOUTS = {"I3": "I3", "I4": "I4", "I5": "I5", "I6": "I6", "V6": "V6", "V8": "V8", "V10": "V10", "V12": "V12",
           "F4": "F4", "F6": "F6", "F12": "V12", "W16": "V12"}


def profile(data):
    """A procedural Profile from a vehicle's stored engine and gearbox facts."""
    engine, box = data.get("engine", {}), data.get("transmission", {})
    layout = engine.get("layout", "")
    if layout.startswith("R"):
        layout = "ROTARY"
    elif layout == "electric":
        layout = "ELECTRIC"
    else:
        layout = LAYOUTS.get(layout, "I4")
    aspiration = engine.get("aspiration", "")
    base = {"V8": "MUSCLE", "V10": "RACE", "V12": "SPORT", "I6": "SMOOTH", "ROTARY": "RAW",
            "ELECTRIC": "SMOOTH", "I3": "SPORT", "F4": "SPORT", "F6": "SPORT"}.get(layout, "STOCK")
    known = bool(engine.get("layout"))
    out = profiles.Profile(
        name=f"Synthetic {layout}" + (" turbo" if aspiration == "turbo" else ""), layout=layout, voice=base,
        turbo=aspiration == "turbo", supercharger=aspiration == "supercharged",
        transmission_sound={"sequential": "SEQUENTIAL", "automatic": "AUTOMATIC"}.get(box.get("type"), "SYNCHRO"),
        notes=("Procedural voice chosen from the car's cylinder layout. Not the game's recording."
               if known else "Engine layout unknown: generic I4. Change the layout if needed."))
    if layout == "ELECTRIC":
        out.idle, out.redline, out.transmission_sound = 1.0, 14000.0, "SILENT"
    return out
