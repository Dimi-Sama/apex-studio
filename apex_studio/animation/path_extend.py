# SPDX-License-Identifier: GPL-3.0-or-later
"""Drive on after the end of a path: more points, events staying in place."""
from . import path_tools


def begin(curve):
    """What is needed to add to `curve`, and to put it back."""
    path_tools.check(curve)
    spline = curve.data.splines[0]
    if spline.type != "BEZIER":
        raise ValueError("Only Bezier paths can be continued.")
    if spline.use_cyclic_u:
        raise ValueError("A closed loop has no end to continue from.")
    world = curve.matrix_world
    return {"points": [world @ p.co for p in spline.bezier_points],
            "tilts": [p.tilt for p in spline.bezier_points],
            "length": path_tools.length_of(curve),
            "events": path_tools.events_of(curve),
            "unsnapped": list(curve["apx_unsnapped"]) if "apx_unsnapped" in curve else None}


def show(curve, old, added):
    """The old points with `added` after them."""
    path_tools.set_points(curve, [*old["points"], *added])
    for point, tilt in zip(curve.data.splines[0].bezier_points, old["tilts"]):
        point.tilt = tilt


def restore(context, curve, old):
    show(curve, old, [])
    if old["unsnapped"] is None:
        curve.pop("apx_unsnapped", None)
    else:
        curve["apx_unsnapped"] = old["unsnapped"]
    context.view_layer.update()
    path_tools.refresh_markers(context, curve)


def keep_events(context, curve, old):
    """Events are stored as fractions of the length: keep their distance."""
    context.view_layer.update()
    ratio = old["length"] / max(path_tools.length_of(curve), 1e-6)
    events = [{**e, "at": min(1.0, e["at"] * ratio), **({"end": min(1.0, e["end"] * ratio)} if "end" in e else {})}
              for e in old["events"]]
    path_tools.store_events(curve, events)
    path_tools.refresh_markers(context, curve)
