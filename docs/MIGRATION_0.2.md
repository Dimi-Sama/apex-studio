# Updating a 0.1 scene

1. Install 0.2 and open the file. Existing animation and looks work unchanged.
2. Select a car, open **Interior and Gearbox**, click **Upgrade Vehicle**.

The upgrade rebuilds the rig and keeps meshes, materials, styles, effects and
animation curves. If the source game is installed, its files are read again to
find lever, pedals, windows and handbrake. Without them only windows and pedals
recognisable from the scene are added.

Parts that 0.2 cuts out of a shared mesh at import (for example E30 pedals) do
not exist separately in a 0.1 scene: reimport the car to get them. Keyed gear,
rpm, brake and throttle keep priority over generated values.

Tested with a scene saved by the real 0.1.0 code (`tests/blender/migration.py`):
two cars, body moved less than 0.1 mm, no curve, material or modifier lost.
