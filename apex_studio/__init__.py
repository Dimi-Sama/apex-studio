# SPDX-License-Identifier: GPL-3.0-or-later
"""Apex Studio: automotive creation suite for Blender.

Importing this package does not require bpy, so the parsers stay unit-testable.
"""
__version__ = "0.3.0"


def _no_outline_update(obj, context):
    obj["apx_nooutline"] = obj.apex_no_outline
    modifier = obj.modifiers.get("APX_Outline")
    if modifier is not None:
        modifier.show_viewport = modifier.show_render = not obj.apex_no_outline


def register():
    import bpy

    from .ui import ops_driver, ops_garage, ops_motion, ops_path, ops_sound, ops_vehicle, panels, properties, state

    state.register()
    bpy.utils.register_class(state.ApexPreferences)
    properties.register()
    bpy.types.Object.apex_no_outline = bpy.props.BoolProperty(
        name="No Outline on This Part", update=_no_outline_update)
    for module in (ops_garage, ops_vehicle, ops_motion, panels, ops_sound, ops_driver, ops_path):
        for cls in module.CLASSES:
            bpy.utils.register_class(cls)
    bpy.types.Scene.apex_driver = bpy.props.PointerProperty(type=ops_driver.ApexDriver)
    bpy.types.Scene.apex_path = bpy.props.PointerProperty(type=ops_path.ApexPath)


def unregister():
    import bpy

    from .ui import ops_driver, ops_garage, ops_motion, ops_path, ops_sound, ops_vehicle, panels, properties, state

    ops_motion.stop_capture()
    del bpy.types.Scene.apex_path
    del bpy.types.Scene.apex_driver
    for module in (ops_path, ops_driver, ops_sound, panels, ops_motion, ops_vehicle, ops_garage):
        for cls in reversed(module.CLASSES):
            bpy.utils.unregister_class(cls)
    del bpy.types.Object.apex_no_outline
    properties.unregister()
    bpy.utils.unregister_class(state.ApexPreferences)
    state.unregister()
