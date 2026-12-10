# SPDX-License-Identifier: GPL-3.0-or-later
"""Apex Studio: automotive creation suite for Blender.

Importing this package does not require bpy, so the parsers stay unit-testable.
"""
__version__ = "0.3.1"


def _no_outline_update(obj, context):
    obj["apx_nooutline"] = obj.apex_no_outline
    modifier = obj.modifiers.get("APX_Outline")
    if modifier is not None:
        modifier.show_viewport = modifier.show_render = not obj.apex_no_outline


# top level panels from first to last; those in ADVANCED hide in the basic view
ORDER = ("APEX_PT_garage", "APEX_PT_paint", "APEX_PT_style", "APEX_PT_materials", "APEX_PT_vehicle", "APEX_PT_rig",
         "APEX_PT_interior", "APEX_PT_path", "APEX_PT_drive", "APEX_PT_driver", "APEX_PT_vfx", "APEX_PT_sound",
         "APEX_PT_cinematic", "APEX_PT_capture", "APEX_PT_diagnostics")
ADVANCED = {"APEX_PT_materials", "APEX_PT_vehicle", "APEX_PT_drive", "APEX_PT_capture", "APEX_PT_diagnostics",
            "APEX_PT_driver_diag", "APEX_PT_path_options"}


def _advanced_only(cls, context):
    return context.scene.apex_look.advanced


def _arrange(cls):
    name = getattr(cls, "bl_idname", "")
    if name in ORDER:
        cls.bl_order = ORDER.index(name)
    if name in ADVANCED:
        cls.poll = classmethod(_advanced_only)


def register():
    import bpy

    from .ui import (
        ops_driver,
        ops_garage,
        ops_look,
        ops_motion,
        ops_path,
        ops_sound,
        ops_vehicle,
        panels,
        properties,
        state,
    )

    state.register()
    bpy.utils.register_class(state.ApexPreferences)
    properties.register()
    bpy.types.Object.apex_no_outline = bpy.props.BoolProperty(
        name="No Outline on This Part", update=_no_outline_update)
    for module in (ops_garage, ops_vehicle, ops_motion, panels, ops_sound, ops_driver, ops_path, ops_look):
        for cls in module.CLASSES:
            _arrange(cls)
            bpy.utils.register_class(cls)
    bpy.types.Scene.apex_driver = bpy.props.PointerProperty(type=ops_driver.ApexDriver)
    bpy.types.Scene.apex_path = bpy.props.PointerProperty(type=ops_path.ApexPath)
    bpy.types.Scene.apex_look = bpy.props.PointerProperty(type=ops_look.ApexLook)
    ops_look.register_icons()


def unregister():
    import bpy

    from .ui import (
        ops_driver,
        ops_garage,
        ops_look,
        ops_motion,
        ops_path,
        ops_sound,
        ops_vehicle,
        panels,
        properties,
        state,
    )

    ops_motion.stop_capture()
    ops_look.unregister_icons()
    del bpy.types.Scene.apex_look
    del bpy.types.Scene.apex_path
    del bpy.types.Scene.apex_driver
    for module in (ops_look, ops_path, ops_driver, ops_sound, panels, ops_motion, ops_vehicle, ops_garage):
        for cls in reversed(module.CLASSES):
            bpy.utils.unregister_class(cls)
    del bpy.types.Object.apex_no_outline
    properties.unregister()
    bpy.utils.unregister_class(state.ApexPreferences)
    state.unregister()
