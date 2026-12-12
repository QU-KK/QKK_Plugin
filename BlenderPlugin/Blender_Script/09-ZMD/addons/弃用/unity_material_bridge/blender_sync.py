"""Apply a parameter plan to one copied Blender material. Never edits templates."""

import re

import bpy

from . import parameter_sync

#TEMPLATE_PREFIX = "BlenderMaterial_"
#TEMPLATE_PREFIX = ""


def sockets_of_group_node(node):
    tree = node.node_tree
    described = {}
    panel = ""
    for item in tree.interface.items_tree:
        if item.item_type == "PANEL":
            panel = item.name
            continue
        if getattr(item, "in_out", "") != "INPUT":
            continue
        described[item.identifier] = (
            panel,
            item.name,
            bool(getattr(item, "is_panel_toggle", False)),
        )
    sockets = []
    for sock in node.inputs:
        info = described.get(sock.identifier)
        if info is None:
            continue
        sockets.append(parameter_sync.SocketInfo(info[0], info[1], sock.identifier, sock.type, info[2]))
    return sockets


def _source(tree, socket):
    for link in tree.links:
        if link.to_socket == socket:
            return link.from_node
    return None


def _menu_choices(sock):
    """Valid menu strings. Node menu enums are dynamic, so read them from a rejected assignment."""
    try:
        sock.default_value = "\0"
    except TypeError as exc:
        return re.findall(r"'([^']*)'", str(exc))
    except ValueError:
        return []
    return []


def _set_menu(sock, candidates):
    """Return (ok, choices). choices are the menu strings Blender actually accepts."""
    before = sock.default_value
    choices = _menu_choices(sock)
    folded = {}
    for choice in choices:
        folded.setdefault(parameter_sync.normalize_label(choice).casefold(), choice)
    ordered = []
    seen = set()
    for candidate in candidates:
        mapped = folded.get(parameter_sync.normalize_label(candidate).casefold())
        for item in (mapped, candidate):
            if item and item not in seen:
                seen.add(item)
                ordered.append(item)
    for candidate in ordered:
        try:
            sock.default_value = candidate
        except (TypeError, ValueError):
            continue
        if str(sock.default_value) == str(candidate):
            return True, choices
    try:
        sock.default_value = before
    except (TypeError, ValueError):
        pass
    return False, choices


def _image_node(tree, closure_output):
    """Image Texture may sit behind the Fallback mix, so search the whole closure upstream."""
    incoming = {}
    for link in tree.links:
        incoming.setdefault(link.to_node, []).append(link.from_node)
    seen = set()
    pending = [closure_output]
    while pending:
        node = pending.pop(0)
        if node in seen:
            continue
        seen.add(node)
        if node.bl_idname == "ShaderNodeTexImage":
            return node
        pending.extend(incoming.get(node, ()))
    return None


def _assign_image(image_node, path, colorspace, warnings, label):
    try:
        image = bpy.data.images.load(path, check_existing=True)
    except RuntimeError as exc:
        warnings.append("%s：无法加载贴图 %s（%s）" % (label, path, exc))
        return False
    image.alpha_mode = "CHANNEL_PACKED"
    try:
        image.colorspace_settings.name = colorspace
    except (TypeError, ValueError):
        warnings.append("%s：无法设置色彩空间 %s" % (label, colorspace))
    image_node.image = image
    return True


def _set_texture_valid(by_id, action, loaded):
    if not action.valid_identifier:
        return
    sock = by_id.get(action.valid_identifier)
    if sock is None:
        return
    try:
        sock.default_value = bool(loaded)
    except (TypeError, ValueError):
        pass


def apply_actions(material, obj, actions, resolve_texture, shader_name):
    """Return warning strings. material must be a copied material, not a template."""
    warnings = []
    #if material is None or material.name.startswith('跳过'): #TEMPLATE_PREFIX
        #warnings.append("跳过模板材质")
        #return warnings
    tree = material.node_tree
    group = None
    if tree is not None:
        for node in tree.nodes:
            node_tree = getattr(node, "node_tree", None)
            if node.bl_idname == "ShaderNodeGroup" and node_tree and node_tree.name == 'ZMD_Lit_Two': #修改
                group = node
                break
    if group is None or tree is None:
        warnings.append("%s：找不到着色器节点组" % material.name)
        return warnings

    by_id = {sock.identifier: sock for sock in group.inputs}
    for action in actions:
        sock = by_id.get(action.identifier)
        if sock is None:
            continue
        label = "%s/%s" % (action.panel, action.name) if action.panel else action.name
        if action.kind == parameter_sync.VALUE:
            if action.menu_candidates:
                ok, choices = _set_menu(sock, action.menu_candidates)
                if not ok:
                    available = ("，当前选项 %s" % " / ".join(choices)) if choices else ""
                    warnings.append("%s：菜单没有选项 %s%s" % (label, " / ".join(action.menu_candidates), available))
            else:
                try:
                    if sock.type == "VECTOR":
                        values = tuple(action.value)
                        for index, component in enumerate(values[: len(sock.default_value)]):
                            sock.default_value[index] = component
                    else:
                        sock.default_value = action.value
                except (TypeError, ValueError, IndexError) as exc:
                    warnings.append("%s：无法写入（%s）" % (label, exc))
            continue
        if action.kind == parameter_sync.IMAGE:
            source = _source(tree, sock)
            image_node = _image_node(tree, source) if source and source.bl_idname == "NodeClosureOutput" else None
            loaded = False
            if image_node is None:
                warnings.append("%s：闭包里没有 Image Texture" % label)
            elif not action.guid:
                image_node.image = None
            else:
                path = resolve_texture(action.guid)
                if not path:
                    warnings.append("%s：找不到贴图 %s" % (label, action.guid))
                    image_node.image = None
                else:
                    loaded = _assign_image(image_node, path, action.colorspace, warnings, label)
            _set_texture_valid(by_id, action, loaded)
            continue
        if action.kind == parameter_sync.UV:
            mapping = _source(tree, sock)
            if mapping is None or mapping.bl_idname != "ShaderNodeMapping":
                warnings.append("%s：没有连接到 Mapping" % label)
                continue
            scale = mapping.inputs["Scale"].default_value
            location = mapping.inputs["Location"].default_value
            scale[0], scale[1] = action.scale
            location[0], location[1] = action.offset
            uv_node = _source(tree, mapping.inputs["Vector"])
            if uv_node is None or uv_node.bl_idname != "ShaderNodeUVMap":
                warnings.append("%s：Mapping 前面没有 UV Map" % label)
                continue
            layers = obj.data.uv_layers if obj and obj.data else []
            if action.uv_index >= len(layers):
                warnings.append("%s：网格没有 UV%d" % (label, action.uv_index))
                continue
            uv_node.uv_map = layers[action.uv_index].name
    return warnings
