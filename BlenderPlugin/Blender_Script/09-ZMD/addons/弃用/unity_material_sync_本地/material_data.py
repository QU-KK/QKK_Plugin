"""Map Unity material properties to the values expected by the Blender template.

The property names and enum translations come from the HGRP/Lit material
pipeline.  Keeping them in one module makes it possible to update the template
and the mapping independently of the project reader.
"""

from __future__ import annotations

import re

BLENDER_DUPLICATE_SUFFIX_RE = re.compile(r"\.\d{3}$")
LOD_SUFFIX_RE = re.compile(r"_lod\d+$", re.IGNORECASE)

SUPPORTED_SHADERS = {"HGRP/Lit"}
TEXTURE_SLOT_PROPERTIES = {
    "_BaseColorMap": "color",
    "_NormalMap": "nro",
    "_MaskMap": "mask",
    "_EmissiveMap": "emissive",
    "_MacroNormalMap": "macro_normal",
    "_DetailMap": "detail",
}
# Fallback aliases used by common Unity shaders/templates.
TEXTURE_SLOT_ALIASES = {
    "_BaseMap": "color",
    "_MainTex": "color",
    "_BumpMap": "nro",
    "_MetallicGlossMap": "mask",
    "_EmissionMap": "emissive",
    "_DetailAlbedoMap": "detail",
}


def prefab_name_from_model_name(model_name: str) -> str:
    base_name = model_name_without_lod_suffix(model_name)
    if base_name.startswith("SK_"):
        return "P_" + base_name[3:]
    if base_name.startswith("S_"):
        return "P_" + base_name[2:]
    return base_name


def prefab_name_query_candidates(prefab_name: str) -> list[str]:
    candidates: list[str] = []
    for name in (prefab_name, _prefab_without_exported_instance_suffix(prefab_name)):
        if not name:
            continue
        _append_unique(candidates, name)
        plus_variant = _prefab_plus_variant(name)
        if plus_variant:
            _append_unique(candidates, plus_variant)
    return candidates


def validate_lod_model_name(model_name: str) -> None:
    base_name = BLENDER_DUPLICATE_SUFFIX_RE.sub("", str(model_name))
    if not LOD_SUFFIX_RE.search(base_name):
        raise ValueError(
            f"模型“{model_name}”不符合同步规则：名称需要以 _lod数字 结尾，例如 _lod0"
        )


def model_name_without_lod_suffix(model_name: str) -> str:
    value = BLENDER_DUPLICATE_SUFFIX_RE.sub("", str(model_name))
    return LOD_SUFFIX_RE.sub("", value)


def material_match_name(material_name: str) -> str:
    if not material_name:
        return ""
    without_duplicate_suffix = BLENDER_DUPLICATE_SUFFIX_RE.sub("", material_name)
    normalized = re.sub(r"[^0-9a-zA-Z\u4e00-\u9fff]+", "_", without_duplicate_suffix)
    return normalized.strip("_").lower()


def _prefab_plus_variant(prefab_name: str) -> str:
    if "+" in prefab_name:
        return ""
    match = re.match(r"^(.*?_[^_]+)_(\d)(_\d+_\d+.*)$", prefab_name)
    if not match:
        return ""
    return f"{match.group(1)}+{match.group(2)}{match.group(3)}"


def _prefab_without_exported_instance_suffix(prefab_name: str) -> str:
    stripped = re.sub(r"__\d+_$", "", prefab_name)
    if stripped == prefab_name:
        return ""
    return stripped


def _append_unique(values: list[str], value: str) -> None:
    if value and value not in values:
        values.append(value)


def extract_parameters(properties: list[dict]) -> dict:
    """Turn a flat material property list into the template's parameter groups."""
    if not isinstance(properties, list):
        return {}
    by_name = {
        prop.get("property"): prop.get("value")
        for prop in properties
        if isinstance(prop, dict)
    }
    trichannel_mode = _trichannel_pc_texture_name(
        by_name.get("_EnableTriChannelMask"), by_name.get("_SwitchTriChannelTexture")
    )
    return {
        "base_color": {
            "tiling": _first_vector2_value(
                by_name,
                ("_BaseColorMapTiling", "_BaseColorMapTilling", "_BaseColorTiling", "_BaseColorTilling"),
                _texture_scale_value(by_name.get("_BaseColorMap"), [1.0, 1.0]),
            ),
            "offset": _first_vector2_value(
                by_name,
                ("_BaseColorMapOffset", "_BaseColorOffset"),
                _texture_offset_value(by_name.get("_BaseColorMap"), [0.0, 0.0]),
            ),
            "uv_set": _uv_set_name(
                _first_existing_value(
                    by_name,
                    ("_BaseUVSet",),
                    _texture_uv_set_value(by_name.get("_BaseColorMap")),
                )
            ),
            "color": _color_value(by_name.get("_BaseColor"), [1.0, 1.0, 1.0, 1.0]),
            "tint_cover": _float_value(by_name.get("_BaseColorTintCover"), 0.0),
            "brighter_scale": _float_value(by_name.get("_BaseColorBrighterScale"), 1.0),
        },
        "nro": {
            "tiling": _first_vector2_value(
                by_name,
                ("_NormalMapTiling", "_NormalMapTilling", "_BasePbrMapTiling", "_BasePbrMapTilling"),
                _texture_scale_value(by_name.get("_NormalMap"), [1.0, 1.0]),
            ),
            "offset": _first_vector2_value(
                by_name,
                ("_NormalMapOffset", "_BasePbrMapOffset"),
                _texture_offset_value(by_name.get("_NormalMap"), [0.0, 0.0]),
            ),
            "uv_set": _uv_set_name(
                _first_existing_value(
                    by_name,
                    ("_BasePbrMapUVSet",),
                    _texture_uv_set_value(by_name.get("_NormalMap")),
                )
            ),
            "normal_scale": _float_value(by_name.get("_NormalScale"), 1.0),
            "use_macro_normal": _macro_normal_use_name(by_name.get("_UseMacroNormalMap")),
            "macro_normal_scale": _float_value(by_name.get("_MacroNormalMapScale"), 1.0),
            "macro_normal_ao_strength": _float_value(by_name.get("_MacroNormalMapAOStrength"), 0.0),
        },
        "pbr": {
            "shader_mode": "Two_无金属" if _float_value(by_name.get("_BaseTextureMapCount"), 1) == 2 else "Two_有金属",
            "metallic": _float_value(by_name.get("_Metallic"), 0.0),
            "specular": _float_value(by_name.get("_Specular"), 0.5),
            "roughness_min": _float_value(by_name.get("_RoughnessMin"), 0.0),
            "roughness_max": _float_value(by_name.get("_RoughnessMax"), 1.0),
            "occlusion_strength": _float_value(by_name.get("_OcclusionStrength"), 1.0),
        },
        "emissive": {
            "channel": _emissive_channel_name(
                by_name.get("_EnableEmissiveMap"),
                by_name.get("_EmissiveMaskChannel"),
            ),
            "uv_set": _uv_set_name(
                _first_existing_value(
                    by_name,
                    ("_EmissiveUVSet",),
                    _texture_uv_set_value(by_name.get("_EmissiveMap")),
                )
            ),
            "albedo_affect_emissive": _bool_value(by_name.get("_AlbedoAffectEmissive"), False),
            "color": _hdr_color_value(by_name.get("_EmissiveColor"), [1.0, 1.0, 1.0, 1.0]),
            "type": "Channel RGBA" if _float_value(by_name.get("_EmissiveType"), 0) == 1 else "Channel R",
            "color_g": _hdr_color_value(by_name.get("_EmissiveColorG"), [0.0, 0.0, 0.0, 1.0]),
            "color_b": _hdr_color_value(by_name.get("_EmissiveColorB"), [0.0, 0.0, 0.0, 1.0]),
            "color_a": _hdr_color_value(by_name.get("_EmissiveColorA"), [0.0, 0.0, 0.0, 1.0]),
        },
        "detail": {
            "mode": _detail_mode_name(by_name.get("_EnableDetailMap"), by_name.get("_DetailMode")),
            "tiling": _texture_scale_value(by_name.get("_DetailMap"), [1.0, 1.0]),
            "offset": _texture_offset_value(by_name.get("_DetailMap"), [0.0, 0.0]),
            "uv_set": _uv_set_name(_first_existing_value(
                by_name, ("_DetailUVSet",), _texture_uv_set_value(by_name.get("_DetailMap"))
            )),
            "mask": _detail_mask_name(by_name.get("_DetailMaskMode")) if _bool_value(by_name.get("_EnableDetailMap"), False) else "AllPass",
            "normal_intensity": _float_value(by_name.get("_DetailNormalIntensity"), 1.0),
            "pbr_intensity": _float_value(by_name.get("_DetailPBRIntensity"), 1.0),
        },
        "trichannel_blend": {
            "r_use_uv": trichannel_mode == "Off" and _bool_value(by_name.get("_UseMaskRUVSetAndTilingScale"), False),
            "r_tiling": _float_value(by_name.get("_MaskRTilingScale"), 1.0),
            "r_uv_set": _uv_set_name(by_name.get("_MaskRUVSet")),
            "mask_r_alpha": _color_value(by_name.get("_MaskAlbedoR"), [1.0, 0.0, 0.0, 1.0])[3],
            "mask_g_alpha": _color_value(by_name.get("_MaskAlbedoG"), [0.0, 1.0, 0.0, 1.0])[3],
            "mask_b_alpha": _color_value(by_name.get("_MaskAlbedoB"), [0.0, 0.0, 1.0, 1.0])[3],
            "tiling": _first_vector2_value(
                by_name,
                ("_MaskMapTiling", "_MaskMapTilling", "_MaskTiling", "_MaskTilling"),
                _texture_scale_value(by_name.get("_MaskMap"), [1.0, 1.0]),
            ),
            "offset": _first_vector2_value(
                by_name,
                ("_MaskMapOffset", "_MaskOffset"),
                _texture_offset_value(by_name.get("_MaskMap"), [0.0, 0.0]),
            ),
            "uv_set": _uv_set_name(
                _first_existing_value(
                    by_name,
                    ("_MaskUVSet",),
                    _texture_uv_set_value(by_name.get("_MaskMap")),
                )
            ),
            "pc_texture": trichannel_mode,
            "mask_r_color": _color_value(by_name.get("_MaskAlbedoR"), [1.0, 0.0, 0.0, 1.0]),
            "mask_r_scale": _float_value(by_name.get("_MaskRScale"), 0.0),
            "mask_r_offset": _float_value(by_name.get("_MaskROffset"), 0.0),
            "mask_r_roughness": _float_value(by_name.get("_MaskRoghnessR"), 0.0),
            "mask_r_metallic": _float_value(by_name.get("_MaskMetallicR"), 0.0),
            "mask_g_color": _color_value(by_name.get("_MaskAlbedoG"), [0.0, 1.0, 0.0, 1.0]),
            "mask_g_scale": _float_value(by_name.get("_MaskGScale"), 0.0),
            "mask_g_offset": _float_value(by_name.get("_MaskGOffset"), 0.0),
            "mask_g_roughness": _float_value(by_name.get("_MaskRoghnessG"), 0.25),
            "mask_g_metallic": _float_value(by_name.get("_MaskMetallicG"), 0.0),
            "mask_b_color": _color_value(by_name.get("_MaskAlbedoB"), [0.0, 0.0, 1.0, 1.0]),
            "mask_b_scale": _float_value(by_name.get("_MaskBScale"), 0.0),
            "mask_b_offset": _float_value(by_name.get("_MaskBOffset"), 0.0),
            "mask_b_roughness": _float_value(by_name.get("_MaskRoghnessB"), 0.25),
            "mask_b_metallic": _float_value(by_name.get("_MaskMetallicB"), 0.0),
        },
        "alpha_test": {
            "channel": _alpha_test_channel_name(
                by_name.get("_EnableAlphaTest"),
                by_name.get("_AlphaMaskChannel"),
            ),
            "clip_threshold": _float_value(by_name.get("_AlphaClipThreshold"), 0.5),
        },
    }


def _vector2_value(value, default):
    if isinstance(value, dict):
        x = value.get("x", value.get("r", default[0]))
        y = value.get("y", value.get("g", default[1]))
        return [_float_value(x, default[0]), _float_value(y, default[1])]
    if isinstance(value, (list, tuple)) and len(value) >= 2:
        return [_float_value(value[0], default[0]), _float_value(value[1], default[1])]
    return list(default)


def _first_vector2_value(by_name, names, default):
    for name in names:
        if name in by_name:
            return _vector2_value(by_name.get(name), default)
    return list(default)


def _first_existing_value(by_name, names, default):
    for name in names:
        if name in by_name and by_name.get(name) is not None:
            return by_name.get(name)
    return default


def _texture_scale_value(texture_value, default):
    if isinstance(texture_value, dict):
        return _vector2_value(texture_value.get("m_Scale"), default)
    return list(default)


def _texture_offset_value(texture_value, default):
    if isinstance(texture_value, dict):
        return _vector2_value(texture_value.get("m_Offset"), default)
    return list(default)


def _texture_uv_set_value(texture_value):
    if isinstance(texture_value, dict):
        return texture_value.get("m_UVSetIndex")
    return None


def _color_value(value, default):
    if isinstance(value, dict):
        return [
            _srgb_to_linear(_float_value(value.get("r"), default[0])),
            _srgb_to_linear(_float_value(value.get("g"), default[1])),
            _srgb_to_linear(_float_value(value.get("b"), default[2])),
            _float_value(value.get("a"), default[3]),
        ]
    if isinstance(value, (list, tuple)) and len(value) >= 4:
        return [
            _srgb_to_linear(_float_value(value[0], default[0])),
            _srgb_to_linear(_float_value(value[1], default[1])),
            _srgb_to_linear(_float_value(value[2], default[2])),
            _float_value(value[3], default[3]),
        ]
    return [
        _srgb_to_linear(default[0]),
        _srgb_to_linear(default[1]),
        _srgb_to_linear(default[2]),
        default[3],
    ]


def _hdr_color_value(value, default):
    if isinstance(value, dict):
        return [
            _float_value(value.get("r"), default[0]),
            _float_value(value.get("g"), default[1]),
            _float_value(value.get("b"), default[2]),
            _float_value(value.get("a"), default[3]),
        ]
    if isinstance(value, (list, tuple)) and len(value) >= 4:
        return [
            _float_value(value[0], default[0]),
            _float_value(value[1], default[1]),
            _float_value(value[2], default[2]),
            _float_value(value[3], default[3]),
        ]
    return list(default)


def _srgb_to_linear(value):
    value = max(0.0, min(1.0, value))
    if value <= 0.04045:
        return value / 12.92
    return ((value + 0.055) / 1.055) ** 2.4


def _uv_set_name(value):
    try:
        return f"UV{int(value)}"
    except (TypeError, ValueError):
        return "UV0"


def _detail_mode_name(enabled, mode):
    if not _bool_value(enabled, False):
        return "不启用"
    return "Normal_Roughness_AO" if _float_value(mode, 0) == 1 else "Normal_Roughness_AlbedoTint"


def _detail_mask_name(mode):
    return {
        0: "AllPass", 1: "DetaimMap A", 2: "Base Color A",
        3: "Normal Map B", 4: "Normal Map A", 5: "MRO A",
    }.get(_float_value(mode, 0), "AllPass")


def _emissive_channel_name(enable_emissive_map, emissive_mask_channel):
    if not _bool_value(enable_emissive_map, False):
        return "不启用"
    try:
        channel = int(emissive_mask_channel)
    except (TypeError, ValueError):
        channel = 0
    if channel == 0:
        return "Emissive Map"
    if channel == 1:
        return "Base Color A"
    if channel == 2:
        return "Normal Map B"
    if channel == 3:
        return "Normal Map A"
    return "不启用"


def _trichannel_pc_texture_name(enable_trichannel_mask, switch_value):
    if enable_trichannel_mask is None and switch_value is None:
        return "不启用"
    if enable_trichannel_mask is not None and not _bool_value(enable_trichannel_mask, False):
        return "不启用"

    try:
        mode = int(switch_value)
    except (TypeError, ValueError):
        mode = 0
    return {
        1: "Legacy",
        2: "G With Normal",
    }.get(mode, "Off")


def _macro_normal_use_name(value):
    if _bool_value(value, False):
        return "开启本体法线"
    return "关闭本体法线"


def _alpha_test_channel_name(enable_alpha_test, alpha_mask_channel):
    if not _bool_value(enable_alpha_test, False):
        return "不启用"
    try:
        channel = int(alpha_mask_channel)
    except (TypeError, ValueError):
        channel = 0
    return "NRO_A" if channel == 1 else "Base Color_A"


def _float_value(value, default):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _bool_value(value, default):
    if value is None:
        return default
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "on"}
    return bool(value)
