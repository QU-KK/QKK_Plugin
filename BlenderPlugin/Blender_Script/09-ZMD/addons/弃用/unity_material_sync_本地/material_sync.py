import os
from dataclasses import dataclass, field
from functools import partial


TEMPLATE_TEXTURE_SLOTS = {
    "color": ("color", "basecolor", "base_color"),
    "nro": ("nro", "normalroughnessocclusion"),
    "mask": ("mask", "三通道mask"),
    "emissive": ("自发光", "emissive"),
    "macro_normal": ("本体法线", "macronormal"),
    "detail": ("细节贴图", "detail"),
}
REQUIRED_TEMPLATE_TEXTURE_SLOTS = {"color", "nro"}


@dataclass
class MaterialSyncResult:
    updated_textures: list = field(default_factory=list)
    warnings: list = field(default_factory=list)


class MaterialSyncError(RuntimeError):
    pass


def apply_material_data(material, data, image_loader=None):
    result = MaterialSyncResult()
    textures = data.get("textures", {})
    result.warnings.extend(data.get("warnings", []) or [])
    if not _has_template_texture_nodes(material):
        raise MaterialSyncError("模板材质缺少贴图节点：Color、NRO 或 Mask")

    _apply_template_textures(material, textures, image_loader, result)
    _apply_shader_parameters(material, data.get("parameters", {}), result.warnings)
    return result


def _has_template_texture_nodes(material):
    return any(
        _find_template_texture_nodes(material, slot_name)
        for slot_name in TEMPLATE_TEXTURE_SLOTS
    )


def _apply_template_textures(material, textures, image_loader, result):
    for slot_name in TEMPLATE_TEXTURE_SLOTS:
        nodes = _find_template_texture_nodes(material, slot_name)
        if not nodes:
            if slot_name in REQUIRED_TEMPLATE_TEXTURE_SLOTS:
                raise MaterialSyncError(f"模板材质缺少贴图节点：{slot_name}")
            continue

        texture_path = textures.get(slot_name)
        if not texture_path:
            for node in nodes:
                node.image = None
            if slot_name in REQUIRED_TEMPLATE_TEXTURE_SLOTS:
                result.warnings.append(f"Unity 材质缺少必需贴图：{slot_name}")
            continue

        if not os.path.exists(texture_path):
            for node in nodes:
                node.image = None
            result.warnings.append(f"贴图不存在：{texture_path}")
            continue

        try:
            image = _load_image(texture_path, image_loader, slot_name)
            if image is None:
                raise MaterialSyncError("图片加载失败")
        except Exception as exc:
            for node in nodes:
                node.image = None
            result.warnings.append(f"贴图加载失败：{texture_path}（{exc}）")
            continue

        for node in nodes:
            node.image = image
            _set_channel_packed_alpha(image)
            if slot_name in {"nro", "mask", "macro_normal", "detail"}:
                _set_non_color_space(image)
            else:
                _set_color_space(image, "sRGB")
        result.updated_textures.append(slot_name)


def _find_template_texture_nodes(material, slot_name):
    aliases = TEMPLATE_TEXTURE_SLOTS[slot_name]
    nodes = []
    for node in material.node_tree.nodes:
        if not _is_image_texture_node(node):
            continue

        node_names = (
            getattr(node, "name", ""),
            getattr(node, "label", ""),
        )
        normalized_names = tuple(_normalize_node_name(name) for name in node_names)
        if any(alias in normalized_names for alias in aliases):
            nodes.append(node)

    return nodes


def _is_image_texture_node(node):
    return getattr(node, "type", None) in {"TEX_IMAGE", "ShaderNodeTexImage"}


def _normalize_node_name(name):
    return "".join(ch for ch in str(name).lower() if ch.isalnum())


def _apply_shader_parameters(material, parameters, warnings=None):
    set_input = partial(_set_input_value, warnings=warnings)
    base_color = parameters.get("base_color", {}) if isinstance(parameters, dict) else {}
    nro = parameters.get("nro", {}) if isinstance(parameters, dict) else {}
    pbr = parameters.get("pbr", {}) if isinstance(parameters, dict) else {}
    emissive = parameters.get("emissive", {}) if isinstance(parameters, dict) else {}
    trichannel_blend = parameters.get("trichannel_blend", {}) if isinstance(parameters, dict) else {}
    alpha_test = parameters.get("alpha_test", {}) if isinstance(parameters, dict) else {}
    detail = parameters.get("detail", {}) if isinstance(parameters, dict) else {}
    if not any((base_color, nro, pbr, emissive, trichannel_blend, alpha_test, detail)):
        return

    for shader_node in _find_shader_nodes(material):
        if base_color:
            set_input(shader_node, "Color_Tiling", base_color.get("tiling"))
            set_input(shader_node, "Color_Offset", base_color.get("offset"))
            set_input(shader_node, "Color_UV通道", base_color.get("uv_set"))
            set_input(shader_node, "Color_底色", base_color.get("color"))
            set_input(shader_node, "Color_底色覆盖贴图颜色", base_color.get("tint_cover"))
            set_input(shader_node, "Color_固有色变亮", base_color.get("brighter_scale"))

        if nro:
            set_input(shader_node, "NRO_Tiling", nro.get("tiling"))
            set_input(shader_node, "NRO_Offset", nro.get("offset"))
            set_input(shader_node, "NRO_UV通道", nro.get("uv_set"))
            set_input(shader_node, "NRO_法线贴图强度", nro.get("normal_scale"))
            set_input(shader_node, "本体法线_开关", nro.get("use_macro_normal"))
            set_input(shader_node, "本体法线_贴图强度", nro.get("macro_normal_scale"))
            set_input(shader_node, "本体法线_AO强度", nro.get("macro_normal_ao_strength"))

        if pbr:
            set_input(shader_node, "Shader模式", pbr.get("shader_mode"))
            set_input(shader_node, "PBR_金属度", pbr.get("metallic"))
            set_input(shader_node, "PBR_Specular(Default 0.5)", pbr.get("specular"))
            set_input(shader_node, "PBR_最小粗糙度", pbr.get("roughness_min"))
            set_input(shader_node, "PBR_最大粗糙度", pbr.get("roughness_max"))
            set_input(shader_node, "PBR_AO强度", pbr.get("occlusion_strength"))

        if emissive:
            set_input(shader_node, "自发光_通道", emissive.get("channel"))
            set_input(shader_node, "自发光_UV", emissive.get("uv_set"))
            set_input(shader_node, "自发光_亮度", 1.0)
            set_input(shader_node, "自发光_单/四通道", emissive.get("type"))
            set_input(shader_node, "自发光_不受固有色影响", emissive.get("albedo_affect_emissive"))
            set_input(shader_node, "自发光_颜色", emissive.get("color"))
            set_input(shader_node, "自发光_颜色(R通道)", emissive.get("color"))
            for channel in "GBA":
                set_input(shader_node, f"自发光_颜色({channel}通道)", emissive.get("color_" + channel.lower()))

        if detail:
            set_input(shader_node, "细节_混合模式", detail.get("mode"))
            set_input(shader_node, "细节_Tiling", detail.get("tiling"))
            set_input(shader_node, "细节_Offset", detail.get("offset"))
            set_input(shader_node, "细节_UV 通道", detail.get("uv_set"))
            set_input(shader_node, "细节_蒙版通道", detail.get("mask"))
            set_input(shader_node, "细节_法线强度", detail.get("normal_intensity"))
            set_input(shader_node, "细节_PBR 属性覆盖程度", detail.get("pbr_intensity"))

        if trichannel_blend:
            set_input(shader_node, "混合_R通道单独选UV和Tiling", trichannel_blend.get("r_use_uv"))
            set_input(shader_node, "混合_Mask R Tiling Scale", trichannel_blend.get("r_tiling"))
            set_input(shader_node, "混合_Mask R UV通道", trichannel_blend.get("r_uv_set"))
            for channel in "RGB":
                set_input(shader_node, f"混合_Mask {channel} 透明", trichannel_blend.get(f"mask_{channel.lower()}_alpha"))
            set_input(shader_node, "混合_Tiling", trichannel_blend.get("tiling"))
            set_input(shader_node, "混合_Offset", trichannel_blend.get("offset"))
            set_input(shader_node, "混合_UV通道", trichannel_blend.get("uv_set"))
            set_input(shader_node, "混合_三通道Mask贴图 - 仅PC", trichannel_blend.get("pc_texture"))
            set_input(shader_node, "混合_Mask R Color", trichannel_blend.get("mask_r_color"))
            set_input(shader_node, "混合_Mask R Scale", trichannel_blend.get("mask_r_scale"))
            set_input(shader_node, "混合_Mask R Offset", trichannel_blend.get("mask_r_offset"))
            set_input(shader_node, "混合_Mask R Roughness", trichannel_blend.get("mask_r_roughness"))
            set_input(shader_node, "混合_Mask R Metallic", trichannel_blend.get("mask_r_metallic"))
            set_input(shader_node, "混合_Mask G Color", trichannel_blend.get("mask_g_color"))
            set_input(shader_node, "混合_Mask G Scale", trichannel_blend.get("mask_g_scale"))
            set_input(shader_node, "混合_Mask G Offset", trichannel_blend.get("mask_g_offset"))
            set_input(shader_node, "混合_Mask G Roughness", trichannel_blend.get("mask_g_roughness"))
            set_input(shader_node, "混合_Mask G Metallic", trichannel_blend.get("mask_g_metallic"))
            set_input(shader_node, "混合_Mask B Color", trichannel_blend.get("mask_b_color"))
            set_input(shader_node, "混合_Mask B Scale", trichannel_blend.get("mask_b_scale"))
            set_input(shader_node, "混合_Mask B Offset", trichannel_blend.get("mask_b_offset"))
            set_input(shader_node, "混合_Mask B Roughness", trichannel_blend.get("mask_b_roughness"))
            set_input(shader_node, "混合_Mask B Metallic", trichannel_blend.get("mask_b_metallic"))

        if alpha_test:
            set_input(shader_node, "透贴_通道", alpha_test.get("channel"))
            set_input(shader_node, "透贴_Clip Threshold", alpha_test.get("clip_threshold"))


def _find_shader_nodes(material):
    nodes = []
    for node in material.node_tree.nodes:
        node_names = (
            getattr(node, "name", ""),
            getattr(node, "label", ""),
        )
        normalized_names = tuple(_normalize_node_name(name) for name in node_names)
        if "shader" in normalized_names:
            nodes.append(node)
    return nodes


def _input_value(socket, value):
    if getattr(socket, "type", None) == "RGBA" and isinstance(value, (list, tuple)) and len(value) == 4:
        return (*value[:3], 1.0)
    return value


def _set_input_value(node, input_name, value, warnings=None):
    if value is None:
        return

    socket = _get_input_socket(node, input_name)
    if socket is None:
        if warnings is not None:
            warnings.append(f"模板缺少参数，已跳过：{input_name}")
        return

    value = _input_value(socket, value)
    try:
        try:
            socket.default_value = value
        except TypeError:
            if not isinstance(value, tuple):
                raise
            socket.default_value = list(value)
    except (TypeError, ValueError):
        if warnings is not None:
            warnings.append(f"模板参数不支持此值，已跳过并保留默认值：{input_name} = {value}")


def _get_input_socket(node, input_name):
    inputs = getattr(node, "inputs", {})
    if hasattr(inputs, "get"):
        return inputs.get(input_name)
    try:
        return inputs[input_name]
    except (KeyError, TypeError):
        return None


def _load_image(texture_path, image_loader, slot_name="color"):
    if image_loader is not None:
        return image_loader(texture_path, slot_name)

    try:
        import bpy
    except ImportError:
        return None

    path = os.path.normcase(os.path.abspath(texture_path))
    for image in bpy.data.images:
        if not image.filepath or image.packed_file:
            continue
        if os.path.normcase(os.path.abspath(
            bpy.path.abspath(image.filepath, library=image.library)
        )) == path:
            return image
    return bpy.data.images.load(texture_path, check_existing=True)


def _set_non_color_space(image):
    _set_color_space(image, "Non-Color")


def _set_channel_packed_alpha(image):
    if image is not None and hasattr(image, "alpha_mode"):
        image.alpha_mode = "CHANNEL_PACKED"


def _set_color_space(image, color_space):
    colorspace_settings = getattr(image, "colorspace_settings", None)
    if colorspace_settings is not None and hasattr(colorspace_settings, "name"):
        try:
            colorspace_settings.name = color_space
        except (TypeError, ValueError):
            pass


