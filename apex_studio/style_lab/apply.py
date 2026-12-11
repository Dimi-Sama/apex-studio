# SPDX-License-Identifier: GPL-3.0-or-later
"""Switch a vehicle between realistic and stylized rendering."""
from ..core import scene as vscene
from . import outlines, styles, toon


def apply(context, col, style, mode="AUTO", outline="STYLE"):
    """`style` is "REALISTIC" or a key of styles.STYLES."""
    scene = context.scene
    vid = col["apx_id"]
    mode = toon.resolve_mode(mode, scene)
    objs = vscene.objects(col)
    if style == "REALISTIC":
        count = toon.restore(objs)
        outline = "OFF" if outline == "STYLE" else outline
    else:
        count = toon.convert(objs, style, mode, scene)
        if outline == "STYLE":
            outline = styles.STYLES[style]["outline"]
    outlines.apply(vid, objs, outline)
    col["apx_style"] = style
    col["apx_style_mode"] = mode
    col["apx_outline"] = outline
    _view_transform(scene)
    return count


def _view_transform(scene):
    """Flat colours need the Standard view; restore the user's when nothing is stylized."""
    stylized = any(c.get("apx_style", "REALISTIC") != "REALISTIC" for c in vscene.vehicle_collections(scene))
    view = scene.view_settings
    if stylized and "apx_view" not in scene:
        scene["apx_view"] = view.view_transform
        view.view_transform = "Standard"
    elif not stylized and "apx_view" in scene:
        view.view_transform = scene["apx_view"]
        del scene["apx_view"]
