"""A tiny car with a moving interior, built in code (no game data).

Vehicle space: metres, Z up, forward -Y, left +X. Left hand drive.
"""
import numpy as np

from apex_studio.core.vehicle import MaterialSpec, MeshData, MovablePart, VehicleAsset, WheelDef
from apex_studio.importers import parts

TRIS = np.array([[0, 1, 3], [0, 3, 2], [4, 6, 7], [4, 7, 5], [0, 4, 5], [0, 5, 1],
                 [2, 3, 7], [2, 7, 6], [0, 2, 6], [0, 6, 4], [1, 5, 7], [1, 7, 3]])


def box(centre, size):
    c, s = np.array(centre, float), np.array(size, float) / 2
    verts = np.array([[x, y, z] for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)]) * s + c
    return verts, TRIS.copy()


def mesh(name, shape, role="body", movable="", material="paint", wheel="", weights=None):
    return MeshData(name, shape[0], shape[1], material, role=role, movable=movable, wheel=wheel,
                    weights=weights)


def asset():
    a = VehicleAsset("AC", "synthetic", "Synthetic Interior")
    a.materials["paint"] = MaterialSpec("paint", "paint")
    a.materials["glass"] = MaterialSpec("glass", "glass")
    a.meshes += [
        mesh("body", box((0, 0, 0.55), (1.5, 3.6, 0.3))),
        mesh("windscreen", box((0, -0.55, 1.1), (1.3, 0.04, 0.4)), "window", material="glass"),
    ]
    for key, x in (("FL", 0.75), ("FR", -0.75), ("RL", 0.75), ("RR", -0.75)):
        y = -1.25 if key[0] == "F" else 1.25
        a.wheels[key] = WheelDef(key, (x, y, 0.31), 0.31, 0.2)
        a.meshes.append(mesh(f"tyre_{key}", box((x, y, 0.31), (0.2, 0.6, 0.6)), "tyre", wheel=key))
    for door, window, x in (("door_L", "window_FL", 0.76), ("door_R", "window_FR", -0.76)):
        panel = box((x, 0.0, 0.62), (0.06, 1.0, 0.56))
        glass = box((x, 0.05, 1.1), (0.015, 0.8, 0.36))
        a.meshes.append(mesh(door, panel, "door", door))
        a.meshes.append(mesh(window, glass, "window", window, "glass"))
        a.movables[door] = MovablePart(door, (x, -0.5, 0.62), (0, 0, 1), -1.1 if x > 0 else 1.1)
        a.movables[window] = parts.window_part(window, glass[0], panel[0], door)
    for key, x in (("pedal_clutch", 0.50), ("pedal_brake", 0.38), ("pedal_throttle", 0.25)):
        pad = box((x, -0.8, 0.5), (0.07, 0.03, 0.09))
        a.meshes.append(mesh(key, pad, "pedal", key))
        a.movables[key] = parts.pedal_part(key, pad[0], pivot=(x, -0.8, 0.75))
    # lever: a stick with several rings of vertices so the boot can deform
    levels = [box((0, 0.0, z), (0.03, 0.03, 0.02)) for z in (0.50, 0.56, 0.62, 0.70)]
    points = np.vstack([v for v, _t in levels])
    tris = np.vstack([t + 8 * i for i, (_v, t) in enumerate(levels)])
    a.meshes.append(mesh("shifter", (points, tris), "shifter", "shifter",
                         weights=parts.lever_weights(points, 0.50, 0.70)))
    a.movables["shifter"] = parts.lever_part((0.0, 0.0, 0.70), 0.50, "synthetic", 1.0)
    a.meshes.append(mesh("handbrake", box((-0.1, 0.2, 0.56), (0.04, 0.28, 0.04)), "handbrake", "handbrake"))
    a.movables["handbrake"] = MovablePart("handbrake", (-0.1, 0.34, 0.55), (1, 0, 0), parts.HANDBRAKE_ANGLE)
    for key, x in (("popup_L", 0.55), ("popup_R", -0.55)):
        a.meshes.append(mesh(key, box((x, -1.6, 0.74), (0.3, 0.25, 0.08)), "light", key))
        a.movables[key] = MovablePart(key, (x, -1.48, 0.70), (1, 0, 0), parts.POPUP_ANGLE)
    a.transmission = {"type": "manual", "gears": 6, "source": "synthetic"}
    a.engine = {"layout": "I4", "aspiration": "natural", "source": "synthetic"}
    return a
