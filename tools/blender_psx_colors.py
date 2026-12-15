"""
Blender helper: make imported ff8rip stages show their polygon colours the way the PS1
does, including the brightening above 1.0 that glTF can't store directly.

ff8rip stages carry two colour sets: COLOR_0 (capped at 1.0, what Blender's glTF
importer multiplies the texture by out of the box) and COLOR_1 (the same colours at half
scale, uncapped). The PS1 shows texture x colour / 128, up to about 2x brighter; this
script rewires every material that uses the first set to use texture x COLOR_1 x 2,
clamped like the PS1.

Use: import the .gltf, then run this script from Blender's Scripting tab (or
`blender file.blend --python blender_psx_colors.py`). Running it twice does no harm.
"""
import bpy


def second_color_set():
    """Name Blender gave COLOR_1 on the imported meshes ("Color.001" usually)."""
    for ob in bpy.data.objects:
        if ob.type == "MESH" and len(ob.data.color_attributes) >= 2:
            return ob.data.color_attributes[0].name, ob.data.color_attributes[1].name
    return None, None


def fix_material(mat, first, second):
    if mat.node_tree is None:
        return False
    nt = mat.node_tree
    done = False
    for node in list(nt.nodes):
        if node.type != "ATTRIBUTE" or node.attribute_name != first:
            continue
        for link in list(node.outputs["Color"].links):
            target = link.to_socket
            if link.to_node.type != "MIX":
                continue
            node.attribute_name = second
            scale = nt.nodes.new("ShaderNodeVectorMath")
            scale.operation = "SCALE"
            scale.inputs["Scale"].default_value = 2.0
            scale.location = (node.location.x + 150, node.location.y - 120)
            scale.label = "PS1 colour x2"
            nt.links.remove(link)
            nt.links.new(node.outputs["Color"], scale.inputs[0])
            nt.links.new(scale.outputs["Vector"], target)
            link_node = target.node
            if hasattr(link_node, "clamp_result"):
                link_node.clamp_result = True
            done = True
    return done


def main():
    first, second = second_color_set()
    if second is None:
        print("no mesh with two colour sets: import an ff8rip stage first")
        return
    n = sum(fix_material(m, first, second) for m in bpy.data.materials)
    print(f"PS1 colours: {n} materials now use {second} x 2")


main()
