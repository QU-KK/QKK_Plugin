"""Read Unity prefab and material assets into a small renderer/material model."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from typing import Any, Iterable

from . import material_data, project as project_module, yaml_parser


GAMEOBJECT_CLASS = 1
TRANSFORM_CLASS = 4
MESH_RENDERER_CLASS = 23
SKINNED_RENDERER_CLASS = 137
PREFAB_INSTANCE_CLASS = 1001
RECT_TRANSFORM_CLASS = 224
MATERIAL_CLASS = 21
PREFAB_CLASS_IDS = {
    GAMEOBJECT_CLASS,
    TRANSFORM_CLASS,
    MESH_RENDERER_CLASS,
    SKINNED_RENDERER_CLASS,
    PREFAB_INSTANCE_CLASS,
    RECT_TRANSFORM_CLASS,
}
_MATERIAL_ARRAY_RE = re.compile(r"^m_Materials\.Array\.data\[(\d+)\]$")


class AssetError(RuntimeError):
    """A prefab/material/texture reference cannot be resolved."""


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
class RendererEntry:
    name: str
    path: tuple[str, ...]
    path_ids: tuple[int, ...]
    component_id: int
    materials: tuple[MaterialRef | None, ...]
    enabled: bool = True
    source: str = ""
    synthetic: bool = False

    @property
    def signature(self) -> tuple:
        return tuple(
            None if ref is None else ref.key for ref in self.materials
        )

    @property
    def display_path(self) -> str:
        return "/".join(part for part in self.path if part) or self.name

    @property
    def material_count(self) -> int:
        return len(self.materials)


@dataclass
class PrefabModel:
    path: str
    renderers: list[RendererEntry] = field(default_factory=list)
    fallback_renderers: list[RendererEntry] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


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


def load_prefab_model(project: project_module.UnityProject, path: str) -> PrefabModel:
    return _load_prefab(project, path, ())


def _load_prefab(
    project: project_module.UnityProject, path: str, stack: tuple[str, ...]
) -> PrefabModel:
    path = os.path.normpath(path)
    key = os.path.normcase(path)
    cached = project._prefab_models.get(key)
    if cached is not None:
        return cached  # type: ignore[return-value]
    if any(os.path.normcase(item) == key for item in stack):
        return PrefabModel(path=path, warnings=[f"Prefab 嵌套自身，已跳过：{project.relpath(path)}"])
    if not os.path.isfile(path):
        raise AssetError(f"Prefab 文件不存在：{path}")

    try:
        docs = yaml_parser.parse_file(path, class_ids=PREFAB_CLASS_IDS)
    except yaml_parser.YamlError as exc:
        raise AssetError(f"Prefab 解析失败：{project.relpath(path)}：{exc}") from exc

    gameobjects: dict[int, dict] = {}
    transforms_by_id: dict[int, dict] = {}
    renderer_docs: list[yaml_parser.Document] = []
    prefab_instances: list[yaml_parser.Document] = []
    for doc in docs:
        if doc.class_id == GAMEOBJECT_CLASS:
            gameobjects[doc.file_id] = doc.body
        elif doc.class_id in (TRANSFORM_CLASS, RECT_TRANSFORM_CLASS):
            transforms_by_id[doc.file_id] = doc.body
        elif doc.class_id in (MESH_RENDERER_CLASS, SKINNED_RENDERER_CLASS):
            renderer_docs.append(doc)
        elif doc.class_id == PREFAB_INSTANCE_CLASS:
            prefab_instances.append(doc)

    go_names = {
        file_id: str(body.get("m_Name", "") or "")
        for file_id, body in gameobjects.items()
    }
    transforms_by_go: dict[int, dict] = {}
    for body in transforms_by_id.values():
        go_id = _ref_file_id(body.get("m_GameObject"))
        if go_id:
            transforms_by_go[go_id] = body

    model = PrefabModel(path=path)
    model.renderers = _own_renderers(
        project, path, renderer_docs, go_names, transforms_by_id, transforms_by_go
    )

    for instance in prefab_instances:
        _expand_prefab_instance(
            project, model, instance, stack + (path,)
        )

    project._prefab_models[key] = model
    return model


def _own_renderers(
    project: project_module.UnityProject,
    path: str,
    renderer_docs: list[yaml_parser.Document],
    go_names: dict[int, str],
    transforms_by_id: dict[int, dict],
    transforms_by_go: dict[int, dict],
) -> list[RendererEntry]:
    entries: list[RendererEntry] = []
    for doc in renderer_docs:
        body = doc.body
        go_id = _ref_file_id(body.get("m_GameObject"))
        if not go_id:
            continue
        path_ids = _renderer_path_ids(go_id, transforms_by_id, transforms_by_go)
        names = tuple(go_names.get(item, "") for item in path_ids)
        name = go_names.get(go_id, "") or f"GameObject_{go_id}"
        materials = tuple(
            ref_from_mapping(item) for item in _as_list(body.get("m_Materials"))
        )
        enabled = bool(_int_value(body.get("m_Enabled"), 1))
        entries.append(
            RendererEntry(
                name=name,
                path=names,
                path_ids=tuple(path_ids),
                component_id=doc.file_id,
                materials=materials,
                enabled=enabled,
                source=project.relpath(path),
            )
        )
    return entries


def _expand_prefab_instance(
    project: project_module.UnityProject,
    model: PrefabModel,
    instance: yaml_parser.Document,
    stack: tuple[str, ...],
) -> None:
    body = instance.body
    modification = body.get("m_Modification") if isinstance(
        body.get("m_Modification"), dict
    ) else {}
    source_ref = ref_from_mapping(body.get("m_SourcePrefab"))
    source_path = ""
    if source_ref is not None and source_ref.guid:
        source_path = project.resolve_guid(source_ref.guid)
    if not source_ref or not source_ref.guid:
        return
    if not source_path:
        model.warnings.append(
            f"Prefab 引用的嵌套源不存在：guid={source_ref.guid}"
        )
        _append_fallback(project, model, modification, source_path, source_ref)
        return
    if not source_path.lower().endswith(".prefab"):
        model.warnings.append(
            f"嵌套源是模型文件，按材质覆盖列表推断：{project.relpath(source_path)}"
        )
        _append_fallback(project, model, modification, source_path, source_ref)
        return

    try:
        source_model = _load_prefab(project, source_path, stack)
    except Exception as exc:
        model.warnings.append(
            f"嵌套 Prefab 读取失败：{project.relpath(source_path)}：{exc}"
        )
        _append_fallback(project, model, modification, source_path, source_ref)
        return

    material_overrides, name_overrides, enabled_overrides = _read_modifications(
        modification
    )
    for warning in source_model.warnings:
        if warning not in model.warnings:
            model.warnings.append(warning)
    if not material_overrides and not name_overrides and not enabled_overrides:
        model.renderers.extend(_clone_entries(source_model.renderers, {}, {}, {}))
        return

    model.renderers.extend(
        _clone_entries(
            source_model.renderers,
            material_overrides,
            name_overrides,
            enabled_overrides,
        )
    )


def _read_modifications(modification: dict) -> tuple[dict, dict, dict]:
    material_overrides: dict[tuple[int, int], MaterialRef | None] = {}
    name_overrides: dict[int, str] = {}
    enabled_overrides: dict[int, bool] = {}
    for item in _as_list(modification.get("m_Modifications")):
        if not isinstance(item, dict):
            continue
        target_id = _ref_file_id(item.get("target"))
        if not target_id:
            continue
        prop = str(item.get("propertyPath") or "")
        match = _MATERIAL_ARRAY_RE.match(prop)
        if match:
            index = int(match.group(1))
            material_overrides[(target_id, index)] = ref_from_mapping(
                item.get("objectReference")
            )
        elif prop == "m_Name":
            value = item.get("value")
            if value not in (None, ""):
                name_overrides[target_id] = str(value)
        elif prop == "m_Enabled":
            value = item.get("value")
            if value not in (None, ""):
                enabled_overrides[target_id] = bool(_int_value(value, 1))
    return material_overrides, name_overrides, enabled_overrides


def _clone_entries(
    entries: Iterable[RendererEntry],
    material_overrides: dict[tuple[int, int], MaterialRef | None],
    name_overrides: dict[int, str],
    enabled_overrides: dict[int, bool],
) -> list[RendererEntry]:
    cloned: list[RendererEntry] = []
    for entry in entries:
        path_names = tuple(
            name_overrides.get(go_id, default)
            for go_id, default in zip(entry.path_ids, entry.path)
        )
        name = path_names[-1] if path_names else entry.name
        count = len(entry.materials)
        if material_overrides:
            count = max(
                count,
                max(
                    (index + 1 for (component, index) in material_overrides
                     if component == entry.component_id),
                    default=0,
                ),
            )
        materials: list[MaterialRef | None] = list(entry.materials) + [None] * (
            count - len(entry.materials)
        )
        for (component, index), ref in material_overrides.items():
            if component == entry.component_id and index < len(materials):
                materials[index] = ref
        cloned.append(
            RendererEntry(
                name=name,
                path=path_names,
                path_ids=entry.path_ids,
                component_id=entry.component_id,
                materials=tuple(materials),
                enabled=enabled_overrides.get(entry.component_id, entry.enabled),
                source=entry.source,
                synthetic=entry.synthetic,
            )
        )
    return cloned


def _append_fallback(
    project: project_module.UnityProject,
    model: PrefabModel,
    modification: dict,
    source_path: str,
    source_ref: MaterialRef,
) -> None:
    """Model prefabs store material overrides but not the renderer graph.

    Group the override entries by target component.  A single group is enough to
    synchronize a single-renderer model prefab, which is the common case for
    imported props.
    """
    groups: dict[int, dict[int, MaterialRef | None]] = {}
    names: dict[int, str] = {}
    for item in _as_list(modification.get("m_Modifications")):
        if not isinstance(item, dict):
            continue
        target_id = _ref_file_id(item.get("target"))
        if not target_id:
            continue
        prop = str(item.get("propertyPath") or "")
        match = _MATERIAL_ARRAY_RE.match(prop)
        if match:
            groups.setdefault(target_id, {})[int(match.group(1))] = ref_from_mapping(
                item.get("objectReference")
            )
        elif prop == "m_Name" and item.get("value") not in (None, ""):
            names[target_id] = str(item.get("value"))
    if not groups:
        return
    source_name = (
        os.path.splitext(os.path.basename(source_path))[0]
        if source_path else f"Model_{source_ref.guid[:8]}"
    )
    for component_id, overrides in groups.items():
        count = max(overrides) + 1
        materials: list[MaterialRef | None] = [None] * count
        for index, ref in overrides.items():
            materials[index] = ref
        if not any(ref is not None for ref in materials):
            continue
        name = names.get(component_id, source_name)
        model.fallback_renderers.append(
            RendererEntry(
                name=name,
                path=(name,),
                path_ids=(),
                component_id=component_id,
                materials=tuple(materials),
                source=project.relpath(source_path) if source_path else source_ref.guid,
                synthetic=True,
            )
        )


def _renderer_path_ids(
    go_id: int, transforms_by_id: dict[int, dict], transforms_by_go: dict[int, dict]
) -> list[int]:
    path_ids: list[int] = []
    transform = transforms_by_go.get(go_id)
    visited: set[int] = set()
    while transform is not None:
        current_go = _ref_file_id(transform.get("m_GameObject"))
        if not current_go or current_go in visited:
            break
        visited.add(current_go)
        path_ids.append(current_go)
        father_id = _ref_file_id(transform.get("m_Father"))
        if not father_id:
            break
        transform = transforms_by_id.get(father_id)
    if not path_ids:
        path_ids = [go_id]
    path_ids.reverse()
    return path_ids


def select_renderer(
    model: PrefabModel, object_name: str, slot_count: int
) -> RendererEntry:
    """Pick the renderer that belongs to a Blender object.

    Renderer names are GameObject names.  Imported duplicates such as
    ``Name.001`` and Unity export suffixes are normalized before comparison.
    """
    entries = [entry for entry in model.renderers if entry.enabled]
    if not entries:
        entries = model.renderers
    result = _match_entries(entries, object_name, slot_count)
    if result is not None:
        return result

    fallback = [entry for entry in model.fallback_renderers if entry.enabled]
    result = _match_entries(fallback, object_name, slot_count)
    if result is not None:
        return result
    if fallback:
        count_matches = [
            entry for entry in fallback if entry.material_count == slot_count
        ]
        if len(count_matches) == 1:
            return count_matches[0]

    candidates = model.renderers + model.fallback_renderers
    if len(candidates) == 1:
        return candidates[0]

    names = "、".join(
        dict.fromkeys(entry.display_path for entry in candidates[:10])
    ) or "（没有 Renderer）"
    detail = f"；Prefab 中的 Renderer：{names}"
    if len(candidates) > 10:
        detail += f" 等 {len(candidates)} 个"
    raise AssetError(
        f"无法在 Prefab 中唯一定位对象“{object_name}”的 Renderer{detail}"
    )


def _match_entries(
    entries: list[RendererEntry], object_name: str, slot_count: int
) -> RendererEntry | None:
    if not entries:
        return None
    names = _object_name_candidates(object_name)
    tiers = (
        lambda entry: entry.name in names,
        lambda entry: entry.display_path in names,
        lambda entry: any(
            entry.display_path.endswith("/" + name) for name in names
        ),
        lambda entry: _normalize_name(entry.name)
        in {_normalize_name(name) for name in names},
    )
    for predicate in tiers:
        matches = [entry for entry in entries if predicate(entry)]
        if not matches:
            continue
        unique_signatures = {entry.signature for entry in matches}
        if len(unique_signatures) == 1:
            return matches[0]
        count_matches = [
            entry for entry in matches if entry.material_count == slot_count
        ]
        if len(count_matches) == 1:
            return count_matches[0]
        if count_matches and len({entry.signature for entry in count_matches}) == 1:
            return count_matches[0]
        names_text = "、".join(
            dict.fromkeys(entry.display_path for entry in matches[:8])
        )
        raise AssetError(
            f"对象“{object_name}”匹配到多个 Renderer：{names_text}，"
            "请检查 Blender 对象名或 Prefab 结构"
        )
    return None


def _object_name_candidates(name: str) -> set[str]:
    raw = str(name or "")
    cleaned = material_data.BLENDER_DUPLICATE_SUFFIX_RE.sub("", raw)
    without_instance = re.sub(r"__\d+_$", "", cleaned)
    values = {raw, cleaned, without_instance}
    return {value for value in values if value}


def _normalize_name(name: str) -> str:
    return "".join(char for char in str(name).lower() if char.isalnum())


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


def _ref_file_id(value: Any) -> int:
    if not isinstance(value, dict):
        return 0
    try:
        return int(value.get("fileID") or 0)
    except (TypeError, ValueError):
        return 0


def _int_value(value: Any, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _float_value(value: Any, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default
