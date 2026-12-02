import os
import re


TEMPLATE_BLEND_FILENAME = "ZMD_Lit_Two.blend"
BLENDER_DUPLICATE_SUFFIX_RE = re.compile(r"\.\d{3}$")
TEMPLATE_SOURCE = "unity_material_sync_template_source"


class TemplateMaterialError(RuntimeError):
    pass


def template_blend_path():
    return os.path.join(os.path.dirname(__file__), TEMPLATE_BLEND_FILENAME)


def ensure_template_material_for_slot(slot, material_loader=None, bpy_module=None):
    bpy = bpy_module or _import_bpy()
    material = getattr(slot, "material", None)
    if material is None:
        raise TemplateMaterialError("材质槽没有原始材质")
    if not material.is_editable:
        raise TemplateMaterialError(f"材质不可编辑：{material.name}")

    loader = material_loader or load_template_material
    template = loader()
    if template is None:
        raise TemplateMaterialError("模板材质加载失败")
    replaced_node_groups = _reuse_template_node_groups(template, bpy)
    try:
        material.use_nodes = True
        _copy_template_nodes(template.node_tree, material.node_tree)
    finally:
        _remove_material_if_unused(template, bpy)
        for node_group in replaced_node_groups:
            _remove_node_group_if_unused(node_group, bpy)
    return material


def _copy_template_nodes(source, target):
    target.nodes.clear()
    nodes = {}
    for original in source.nodes:
        node = target.nodes.new(original.bl_idname)
        nodes[original] = node
        for prop in original.bl_rna.properties:
            name = prop.identifier
            if prop.is_readonly or name.startswith("bl_") or name in {"parent", "location", "location_absolute"}:
                continue
            setattr(node, name, getattr(original, name))
        if original.bl_idname == "NodeClosureOutput":
            for name in ("input_items", "output_items"):
                items = getattr(node, name)
                items.clear()
                for item in getattr(original, name):
                    items.new(item.socket_type, item.name)

    for original, node in nodes.items():
        if original.bl_idname == "NodeClosureInput" and original.paired_output is not None:
            node.pair_with_output(nodes[original.paired_output])
        node.parent = nodes.get(original.parent)
        node.location = original.location
        for name in ("inputs", "outputs"):
            for old_socket, socket in zip(getattr(original, name), getattr(node, name)):
                if hasattr(old_socket, "default_value"):
                    socket.default_value = old_socket.default_value
                socket.hide = old_socket.hide
    for link in source.links:
        from_index = list(link.from_node.outputs).index(link.from_socket)
        to_index = list(link.to_node.inputs).index(link.to_socket)
        target.links.new(nodes[link.from_node].outputs[from_index], nodes[link.to_node].inputs[to_index])
    if source.nodes.active is not None:
        target.nodes.active = nodes[source.nodes.active]


def load_template_material(bpy_module=None, blend_path=None, material_name=None):
    blend_path = blend_path or template_blend_path()
    if not os.path.exists(blend_path):
        raise TemplateMaterialError(f"模板材质文件不存在：{blend_path}")

    bpy = bpy_module or _import_bpy()
    return _append_template_material(bpy, blend_path, material_name)


def _import_bpy():
    try:
        import bpy
    except ImportError as exc:
        raise TemplateMaterialError("当前环境无法访问 Blender bpy 模块") from exc
    return bpy


def _append_template_material(bpy, blend_path, material_name):
    with bpy.data.libraries.load(blend_path, link=False) as (data_from, data_to):
        available_materials = list(data_from.materials)
        if not available_materials:
            raise TemplateMaterialError(f"模板材质文件中没有材质：{blend_path}")

        selected_material_name = material_name or available_materials[0]
        if selected_material_name not in available_materials:
            raise TemplateMaterialError(
                f"模板材质文件中找不到材质“{selected_material_name}”：{blend_path}"
            )

        data_to.materials = [selected_material_name]

    material = data_to.materials[0] if data_to.materials else None
    if material is None:
        raise TemplateMaterialError(f"模板材质加载失败：{blend_path}")

    stat = os.stat(blend_path)
    source = f"{os.path.abspath(blend_path)}:{stat.st_mtime_ns}:{stat.st_size}"
    for node in _iter_group_nodes(material):
        node.node_tree[TEMPLATE_SOURCE] = source
    return material


def _remove_material_if_unused(material, bpy):
    if material is None:
        return
    if getattr(material, "users", 0) > 0:
        return

    materials = getattr(getattr(bpy, "data", None), "materials", None)
    remove = getattr(materials, "remove", None)
    if remove is None:
        return

    try:
        remove(material)
    except (ReferenceError, RuntimeError):
        return


def _reuse_template_node_groups(material, bpy):
    replaced_node_groups = []
    for node in _iter_group_nodes(material):
        current = getattr(node, "node_tree", None)
        if current is None:
            continue

        reusable = _find_reusable_node_group(bpy, current)
        if reusable is not None and reusable is not current:
            replaced_node_groups.append(current)
            node.node_tree = reusable
        else:
            _restore_node_group_base_name_if_available(bpy, current)

    return replaced_node_groups


def _iter_group_nodes(material):
    node_tree = getattr(material, "node_tree", None)
    nodes = getattr(node_tree, "nodes", [])
    for node in nodes:
        if getattr(node, "type", None) != "GROUP":
            continue
        if getattr(node, "node_tree", None) is not None:
            yield node


def _find_reusable_node_group(bpy, current):
    node_groups = getattr(getattr(bpy, "data", None), "node_groups", None)
    if node_groups is None:
        return None

    base_name = _node_group_base_name(getattr(current, "name", ""))
    exact_match = None
    fallback_match = None

    for node_group in node_groups:
        if node_group is current:
            continue
        if not _node_group_has_same_identity(node_group, base_name, current):
            continue
        if getattr(node_group, "name", None) == base_name:
            exact_match = node_group
            break
        if fallback_match is None:
            fallback_match = node_group
    return exact_match or fallback_match


def _restore_node_group_base_name_if_available(bpy, node_group):
    base_name = _node_group_base_name(getattr(node_group, "name", ""))
    if not base_name or getattr(node_group, "name", None) == base_name:
        return
    if _find_node_group_with_name(bpy, base_name) is not None:
        return
    node_group.name = base_name


def _find_node_group_with_name(bpy, name):
    node_groups = getattr(getattr(bpy, "data", None), "node_groups", None)
    if node_groups is None:
        return None
    get = getattr(node_groups, "get", None)
    if get is not None:
        return get(name)

    for node_group in node_groups:
        if getattr(node_group, "name", None) == name:
            return node_group
    return None


def _node_group_has_same_identity(node_group, base_name, current):
    if _node_group_base_name(getattr(node_group, "name", "")) != base_name:
        return False
    return (
        _node_group_type_key(node_group) == _node_group_type_key(current)
        and node_group.get(TEMPLATE_SOURCE) == current.get(TEMPLATE_SOURCE)
    )


def _node_group_base_name(name):
    return BLENDER_DUPLICATE_SUFFIX_RE.sub("", str(name))


def _node_group_type_key(node_group):
    return (
        getattr(node_group, "type", None),
        getattr(node_group, "bl_idname", None),
    )


def _remove_node_group_if_unused(node_group, bpy):
    if node_group is None:
        return
    if getattr(node_group, "users", 0) > 0:
        return

    node_groups = getattr(getattr(bpy, "data", None), "node_groups", None)
    remove = getattr(node_groups, "remove", None)
    if remove is None:
        return

    try:
        remove(node_group)
    except (ReferenceError, RuntimeError):
        return
