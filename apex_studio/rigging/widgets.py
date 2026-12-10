# SPDX-License-Identifier: GPL-3.0-or-later
"""Custom bone shapes. Bones use world-aligned rest axes, so shapes are in car space."""
import math

import bpy


def _circle(radius, plane, steps=32, offset=0):
    a, b = {"XY": (0, 1), "YZ": (1, 2), "XZ": (0, 2)}[plane]
    verts = []
    for i in range(steps):
        t = 2 * math.pi * i / steps
        v = [0.0, 0.0, 0.0]
        v[a], v[b] = radius * math.cos(t), radius * math.sin(t)
        verts.append(tuple(v))
    return verts, [(offset + i, offset + (i + 1) % steps) for i in range(steps)]


def _lines(points, closed=True):
    n = len(points)
    return list(points), [(i, (i + 1) % n) for i in range(n if closed else n - 1)]


def _merge(*parts):
    verts, edges = [], []
    for v, e in parts:
        n = len(verts)
        verts += v
        edges += [(a + n, b + n) for a, b in e]
    return verts, edges


def _shape(kind, sx, sy):
    if kind == "master":
        corners = [(-sx, -sy, 0), (-sx * 0.3, -sy, 0), (0, -sy * 1.18, 0), (sx * 0.3, -sy, 0), (sx, -sy, 0),
                   (sx, sy, 0), (-sx, sy, 0)]
        return _lines(corners)
    if kind == "yaw":
        return _lines([(sx * math.cos(t), sy * math.sin(t), 0) for t in
                       (2 * math.pi * i / 40 for i in range(40))])
    if kind == "box":
        return _lines([(-sx, -sy, 0), (sx, -sy, 0), (sx, sy, 0), (-sx, sy, 0)])
    if kind == "wheel":  # in the wheel plane, with a spoke so spin is visible
        return _merge(_circle(sx, "YZ"), _lines([(0, 0, 0), (0, 0, sx)], False))
    if kind == "updown":
        return _lines([(0, 0, sx * 1.4), (0, sx * 0.6, sx * 0.5), (0, 0, sx * 0.8), (0, -sx * 0.6, sx * 0.5)])
    if kind == "steer":
        return _merge(_circle(sx, "XY"), _lines([(0, 0, 0), (0, -sx * 1.5, 0)], False))
    if kind == "slider":
        return _merge(_lines([(-sx, 0, 0), (0, 0, sx), (sx, 0, 0), (0, 0, -sx)]),
                      _circle(sx * 0.25, "XZ", 8))
    if kind == "lamp":
        return _merge(_circle(sx, "XZ", 16), *[_lines([(sx * 1.3 * c, 0, sx * 1.3 * s),
                                                       (sx * 1.8 * c, 0, sx * 1.8 * s)], False)
                                              for c, s in ((1, 0), (0, 1), (-1, 0), (0, -1))])
    # hinge: small diamond around the pivot
    return _merge(_circle(sx * 0.5, "XY", 4), _circle(sx * 0.5, "XZ", 4), _circle(sx * 0.5, "YZ", 4))


class Library:
    def __init__(self, scene):
        self.scene = scene

    def get(self, kind, size):
        sx, sy = size
        name = f"WGT_APX_{kind}_{sx:.3f}_{sy:.3f}"
        obj = bpy.data.objects.get(name)
        if obj is None:
            verts, edges = _shape(kind, sx, sy)
            mesh = bpy.data.meshes.new(name)
            mesh.from_pydata(verts, edges, [])
            obj = bpy.data.objects.new(name, mesh)
            obj["apx_widget"] = True
            obj.use_fake_user = True
        return obj

    def assign(self, pose_bone, kind, size):
        pose_bone.custom_shape = self.get(kind, size)
        # shapes are authored in metres, independent of the bone length
        pose_bone.use_custom_shape_bone_size = False
