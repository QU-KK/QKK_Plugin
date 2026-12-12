"""Read Unity material assets and their serialized properties."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any

from . import material_data, project as project_module, yaml_parser


MATERIAL_CLASS = 21


class AssetError(RuntimeError):
    """A material/texture reference cannot be resolved."""


@dataclass(frozen=True)
class MaterialRef:
    guid: str = ""
    file_id: int = 0

    def __bool__(self) -> bool:
        return bool(self.guid) or bool(self.file_id)

    @property
    def key(self) -> str:
        return f"{self.guid}:{self.file_id}"


@dataclass
class MaterialAsset:
    path: str
    name: str
    shader_name: str
    shader_path: str
    properties: list[dict]
    warnings: list[str] = field(default_factory=list)


def ref_from_mapping(value: Any) -> MaterialRef | None:
    if not isinstance(value, dict):
        return None
    guid = str(value.get("guid") or "").strip().lower()
    try:
        file_id = int(value.get("fileID") or 0)
    except (TypeError, ValueError):
        file_id = 0
    if not guid and file_id == 0:
        return None
    return MaterialRef(guid=guid, file_id=file_id)


# ---------------------------------------------------------------------------
# Materials
# ---------------------------------------------------------------------------

def load_material_asset(
    project: project_module.UnityProject, ref: MaterialRef
) -> MaterialAsset:
    return _load_material(project, ref, ())


def _load_material(
    project: project_module.UnityProject,
    ref: MaterialRef,
    stack: tuple[str, ...],
) -> MaterialAsset:
    cache_key = ref.key
    cached = project._materials.get(cache_key)
    if cached is not None:
        return cached  # type: ignore[return-value]
    path = project.resolve_guid(ref.guid) if ref.guid else ""
    if not path:
        raise AssetError(
            f"材质 GUID 未在工程索引中找到：{ref.guid or '（空）'}"
        )
    if not path.lower().endswith(".mat"):
        raise AssetError(
            f"材质引用不是 .mat 资源：{project.relpath(path)}。"
            "如果是 FBX 内嵌材质，请先在 Unity 中提取为独立材质。"
        )
    if not os.path.isfile(path):
        raise AssetError(f"材质文件不存在：{path}")
    if any(os.path.normcase(item) == os.path.normcase(path) for item in stack):
        raise AssetError(f"材质变体循环引用：{project.relpath(path)}")

    try:
        docs = yaml_parser.parse_file(path, class_ids={MATERIAL_CLASS})
    except yaml_parser.YamlError as exc:
        raise AssetError(f"材质解析失败：{project.relpath(path)}：{exc}") from exc
    document = next((doc for doc in docs if doc.file_id == ref.file_id), None)
    if document is None and docs:
        document = docs[0]
    if document is None:
        raise AssetError(f"材质文件里没有 Material 文档：{project.relpath(path)}")

    body = document.body
    name = str(body.get("m_Name") or os.path.splitext(os.path.basename(path))[0])
    shader_ref = ref_from_mapping(body.get("m_Shader"))
    shader_name = project.shader_name(shader_ref)
    warnings: list[str] = []

    properties: dict[str, dict] = {}
    parent = ref_from_mapping(body.get("m_Parent"))
    if parent is not None:
        try:
            parent_asset = _load_material(project, parent, stack + (path,))
        except AssetError as exc:
            warnings.append(f"材质变体父级读取失败：{exc}")
        else:
            for prop in parent_asset.properties:
                properties[str(prop.get("property"))] = prop
            if not shader_name:
                shader_name = parent_asset.shader_name

    for prop in _material_properties(project, path, body, name, warnings):
        properties[str(prop.get("property"))] = prop

    asset = MaterialAsset(
        path=path,
        name=name,
        shader_name=shader_name,
        shader_path=project.resolve_guid(shader_ref.guid) if shader_ref and shader_ref.guid else "",
        properties=list(properties.values()),
        warnings=warnings,
    )
    project._materials[cache_key] = asset
    return asset


def _material_properties(
    project: project_module.UnityProject,
    path: str,
    body: dict,
    material_name: str,
    warnings: list[str],
) -> list[dict]:
    saved = body.get("m_SavedProperties") if isinstance(
        body.get("m_SavedProperties"), dict
    ) else {}
    properties: list[dict] = []

    for entry in _as_list(saved.get("m_TexEnvs")):
        if not isinstance(entry, dict) or not entry:
            continue
        name, value = _dictionary_entry(entry)
        if not name or not isinstance(value, dict):
            continue
        mapped_slot = (
            material_data.TEXTURE_SLOT_PROPERTIES.get(name)
            or material_data.TEXTURE_SLOT_ALIASES.get(name)
        )
        texture_ref = ref_from_mapping(value.get("m_Texture"))
        texture_path = ""
        if texture_ref is not None and texture_ref.file_id != 0:
            if mapped_slot:
                texture_path = _resolve_texture(
                    project, texture_ref, material_name, name, warnings
                )
            else:
                resolved = project.resolve_guid(texture_ref.guid) if texture_ref.guid else ""
                texture_path = resolved if resolved and project_module.is_image_path(resolved) else ""
        properties.append({
            "property": name,
            "property_type": "Texture",
            "value": {
                "texture_path": texture_path,
                "m_Scale": _vector_dict(value.get("m_Scale"), 1.0, 1.0),
                "m_Offset": _vector_dict(value.get("m_Offset"), 0.0, 0.0),
                "m_UVSetIndex": value.get("m_UVSetIndex"),
                "texture_guid": texture_ref.guid if texture_ref else "",
                "texture_file_id": texture_ref.file_id if texture_ref else 0,
            },
        })

    for source_key, property_type in (("m_Floats", "Float"), ("m_Ints", "Int")):
        for entry in _as_list(saved.get(source_key)):
            if not isinstance(entry, dict) or not entry:
                continue
            name, value = _dictionary_entry(entry)
            if name:
                properties.append({
                    "property": name,
                    "property_type": property_type,
                    "value": value,
                })

    for entry in _as_list(saved.get("m_Colors")):
        if not isinstance(entry, dict) or not entry:
            continue
        name, value = _dictionary_entry(entry)
        if name and isinstance(value, dict):
            properties.append({
                "property": name,
                "property_type": "Color",
                "value": value,
            })
    return properties


def _resolve_texture(
    project: project_module.UnityProject,
    texture_ref: MaterialRef,
    material_name: str,
    property_name: str,
    warnings: list[str],
) -> str:
    if not texture_ref.guid:
        return ""
    path = project.resolve_guid(texture_ref.guid)
    if not path:
        warnings.append(
            f"材质“{material_name}”的贴图 {property_name} 找不到 GUID："
            f"{texture_ref.guid}"
        )
        return ""
    if project_module.is_image_path(path):
        if os.path.isfile(path):
            return path
        warnings.append(f"贴图文件不存在：{project.relpath(path)}")
        return ""
    if project_module.is_model_path(path):
        warnings.append(
            f"贴图 {property_name} 是模型内嵌资源（{project.relpath(path)}），"
            "请在 Unity 中导出为独立贴图"
        )
        return ""
    warnings.append(
        f"贴图 {property_name} 的类型暂不支持：{project.relpath(path)}"
    )
    return ""


def _dictionary_entry(entry: dict) -> tuple[str, Any]:
    if "first" in entry and "second" in entry:
        first = entry.get("first")
        name = first.get("name") if isinstance(first, dict) else ""
        return str(name or ""), entry.get("second")
    name, value = next(iter(entry.items()))
    return str(name), value


def _vector_dict(value: Any, default_x: float, default_y: float) -> dict:
    if isinstance(value, dict):
        return {
            "x": _float_value(value.get("x"), default_x),
            "y": _float_value(value.get("y"), default_y),
        }
    if isinstance(value, (list, tuple)) and len(value) >= 2:
        return {
            "x": _float_value(value[0], default_x),
            "y": _float_value(value[1], default_y),
        }
    return {"x": default_x, "y": default_y}


def build_material_data(material: MaterialAsset, project) -> dict:
    textures: dict[str, str] = {}
    for prop in material.properties:
        if prop.get("property_type") != "Texture":
            continue
        name = str(prop.get("property") or "")
        slot = (
            material_data.TEXTURE_SLOT_PROPERTIES.get(name)
            or material_data.TEXTURE_SLOT_ALIASES.get(name)
        )
        if not slot:
            continue
        value = prop.get("value")
        path = value.get("texture_path") if isinstance(value, dict) else ""
        if path:
            textures[slot] = path
    return {
        "name": material.name,
        "shader": material.shader_name,
        "path": material.path,
        "textures": textures,
        "parameters": material_data.extract_parameters(material.properties),
        "warnings": list(material.warnings),
    }


def _as_list(value: Any) -> list:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def _float_value(value: Any, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default
