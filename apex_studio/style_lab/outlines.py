# SPDX-License-Identifier: GPL-3.0-or-later
"""Ink outlines as a Geometry Nodes modifier: an inverted hull for silhouettes
and part edges, optionally plus thin tubes along hard creases."""
import bpy

from . import styles

MODIFIER = "APX_Outline"
SKIP_CATEGORIES = {"glass", "glass_tint", "lens", "livery", "display"}
MIN_SIZE = 0.06  # metres; smaller parts would turn into ink blobs


def _material(vid, color):
    name = f"APX_Ink.{vid}"
    material = bpy.data.materials.get(name)
    if material is None:
        material = bpy.data.materials.new(name)
        material.use_nodes = True
        tree = material.node_tree
        tree.nodes.clear()
        out = tree.nodes.new("ShaderNodeOutputMaterial")
        emission = tree.nodes.new("ShaderNodeEmission")
        emission.name = "APX_InkColor"
        clear = tree.nodes.new("ShaderNodeBsdfTransparent")
        mix = tree.nodes.new("ShaderNodeMixShader")
        geo = tree.nodes.new("ShaderNodeNewGeometry")
        path = tree.nodes.new("ShaderNodeLightPath")
        front = tree.nodes.new("ShaderNodeMath")
        front.operation = "SUBTRACT"
        front.inputs[0].default_value = 1.0
        both = tree.nodes.new("ShaderNodeMath")
        both.operation = "MULTIPLY"
        tree.links.new(geo.outputs["Backfacing"], front.inputs[1])
        tree.links.new(front.outputs[0], both.inputs[0])
        tree.links.new(path.outputs["Is Camera Ray"], both.inputs[1])
        tree.links.new(both.outputs[0], mix.inputs[0])
        tree.links.new(clear.outputs[0], mix.inputs[1])
        tree.links.new(emission.outputs[0], mix.inputs[2])
        tree.links.new(mix.outputs[0], out.inputs[0])
        material.use_backface_culling = True
        if hasattr(material, "use_backface_culling_shadow"):
            material.use_backface_culling_shadow = True
        material["apx_ink"] = True
    material.node_tree.nodes["APX_InkColor"].inputs[0].default_value = (*color, 1.0)
    return material


def _node_group(vid, preset):
    name = f"APX_OutlineGN.{vid}"
    old = bpy.data.node_groups.get(name)
    if old is not None:
        bpy.data.node_groups.remove(old)
    tree = bpy.data.node_groups.new(name, "GeometryNodeTree")
    tree.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    tree.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    nodes, link = tree.nodes, tree.links.new

    def add(kind, **props):
        node = nodes.new(kind)
        for k, v in props.items():
            setattr(node, k, v)
        node.location = (len(nodes) * 90, -(len(nodes) % 4) * 120)
        return node

    def math(op, a, b=None):
        node = add("ShaderNodeMath", operation=op)
        for i, v in enumerate((a, b)):
            if v is None:
                continue
            if isinstance(v, (int, float)):
                node.inputs[i].default_value = v
            else:
                link(v, node.inputs[i])
        return node.outputs[0]

    source = add("NodeGroupInput").outputs[0]
    sink = add("NodeGroupOutput")
    ink = _material(vid, preset["color"])

    # width grows with camera distance so lines stay readable
    camera = add("GeometryNodeInputActiveCamera")
    cam_info = add("GeometryNodeObjectInfo", transform_space="RELATIVE")
    link(camera.outputs[0], cam_info.inputs[0])
    position = add("GeometryNodeInputPosition")
    distance = add("ShaderNodeVectorMath", operation="DISTANCE")
    link(position.outputs[0], distance.inputs[0])
    link(cam_info.outputs["Location"], distance.inputs[1])
    factor = math("MINIMUM", math("MAXIMUM", math("DIVIDE", distance.outputs["Value"], 6.0), 0.35), 4.0)
    width_value = add("ShaderNodeValue")
    width_value.name = width_value.label = "APX_Width"
    width_value.outputs[0].default_value = preset["width"]
    width = math("MULTIPLY", width_value.outputs[0], factor)

    # hull: weld split vertices first so it does not crack at UV seams
    weld = add("GeometryNodeMergeByDistance")
    link(source, weld.inputs[0])
    weld.inputs["Distance"].default_value = 0.0004
    normal = add("GeometryNodeInputNormal")
    offset = add("ShaderNodeVectorMath", operation="SCALE")
    link(normal.outputs[0], offset.inputs[0])
    link(width, offset.inputs["Scale"])
    push = add("GeometryNodeSetPosition")
    link(weld.outputs[0], push.inputs["Geometry"])
    link(offset.outputs[0], push.inputs["Offset"])
    flip = add("GeometryNodeFlipFaces")
    link(push.outputs[0], flip.inputs[0])
    paint = add("GeometryNodeSetMaterial")
    link(flip.outputs[0], paint.inputs[0])
    paint.inputs["Material"].default_value = ink

    join = add("GeometryNodeJoinGeometry")
    link(paint.outputs[0], join.inputs[0])

    if preset.get("crease"):
        angle = add("GeometryNodeInputMeshEdgeAngle")
        sharp = add("FunctionNodeCompare", data_type="FLOAT", operation="GREATER_THAN")
        link(angle.outputs["Unsigned Angle"], sharp.inputs[0])
        sharp.inputs[1].default_value = preset["crease"]
        to_curve = add("GeometryNodeMeshToCurve")
        link(weld.outputs[0], to_curve.inputs[0])
        link(sharp.outputs[0], to_curve.inputs["Selection"])
        radius = add("GeometryNodeSetCurveRadius")
        link(to_curve.outputs[0], radius.inputs["Curve"])
        link(math("MULTIPLY", width, 0.35), radius.inputs["Radius"])
        circle = add("GeometryNodeCurvePrimitiveCircle")
        circle.inputs["Resolution"].default_value = 3
        circle.inputs["Radius"].default_value = 1.0
        tube = add("GeometryNodeCurveToMesh")
        link(radius.outputs[0], tube.inputs["Curve"])
        link(circle.outputs[0], tube.inputs["Profile Curve"])
        if "Scale" in tube.inputs:  # 5.x scales the profile explicitly
            link(add("GeometryNodeInputRadius").outputs[0], tube.inputs["Scale"])
        ink_tube = add("GeometryNodeSetMaterial")
        link(tube.outputs[0], ink_tube.inputs[0])
        ink_tube.inputs["Material"].default_value = ink
        link(ink_tube.outputs[0], join.inputs[0])

    link(source, join.inputs[0])  # linked last so the original comes first
    link(join.outputs[0], sink.inputs[0])
    return tree


def eligible(obj):
    if obj.type != "MESH" or obj.get("apx_nooutline") or obj.hide_render:
        return False
    material = obj.active_material
    if material is not None:
        original = material.get("apx_original") or material
        if original.get("apx_category") in SKIP_CATEGORIES or original.get("apx_nooutline"):
            return False
    return max(obj.dimensions) >= MIN_SIZE and len(obj.data.polygons) > 4


def apply(vid, objects, name):
    """Set the outline preset on a vehicle's objects ("OFF" removes it)."""
    preset = styles.OUTLINES.get(name)
    remove(vid, objects)
    if preset is None:
        return 0
    tree = _node_group(vid, preset)
    count = 0
    for obj in objects:
        if eligible(obj):
            modifier = obj.modifiers.new(MODIFIER, "NODES")
            modifier.node_group = tree
            modifier.show_in_editmode = False
            count += 1
    return count


def remove(vid, objects):
    for obj in objects:
        for modifier in [m for m in obj.modifiers if m.name.startswith(MODIFIER)]:
            obj.modifiers.remove(modifier)
    tree = bpy.data.node_groups.get(f"APX_OutlineGN.{vid}")
    if tree is not None and tree.users == 0:
        bpy.data.node_groups.remove(tree)


def set_width(vid, width):
    tree = bpy.data.node_groups.get(f"APX_OutlineGN.{vid}")
    if tree is not None:
        tree.nodes["APX_Width"].outputs[0].default_value = width


def set_color(vid, color):
    if bpy.data.materials.get(f"APX_Ink.{vid}"):
        _material(vid, color)
