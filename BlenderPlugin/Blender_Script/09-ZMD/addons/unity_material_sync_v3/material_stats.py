"""Material existence statistics against the local Unity project index.

The statistics are a read-only pre-flight for synchronization: every Blender
material used by the current selection (or by the whole scene when nothing is
selected) is matched by name against the Unity ``.mat`` filename index.  The
result is stored in scene settings so the panel can draw the compact list
without rescanning on every redraw.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime

import bpy

from . import material_data
from . import project as project_module
from .preferences import current_scan_scope


class MaterialStatsError(RuntimeError):
    """A user-facing material statistics problem."""


@dataclass
class MaterialEntry:
    material_name: str
    lookup_name: str
    material: object | None = None


@dataclass
class MaterialCheck:
    exists: bool
    unity_path: str = ""
    duplicate_count: int = 0


def _settings(context):
    return context.scene.ums_settings


def _tagged_unity_path(material) -> str:
    if material is None:
        return ""
    try:
        value = material.get("ums_unity_path")
    except (AttributeError, TypeError):
        return ""
    return str(value or "").strip().replace("\\", "/")


def _same_relpath(left: str, right: str) -> bool:
    return (
        os.path.normcase(os.path.normpath(str(left).replace("/", os.sep)))
        == os.path.normcase(os.path.normpath(str(right).replace("/", os.sep)))
    )


def _is_shadow_proxy(obj) -> bool:
    name = material_data.BLENDER_DUPLICATE_SUFFIX_RE.sub("", str(obj.name))
    return name.lower().endswith("_shadowproxy")


def _iter_meshes(root_obj):
    seen: set[str] = set()

    def walk(obj):
        key = obj.name
        if key in seen:
            return
        seen.add(key)
        if getattr(obj, "type", None) == "MESH":
            yield obj
        for child in getattr(obj, "children", []):
            yield from walk(child)

    yield from walk(root_obj)


def _target_objects(context):
    selected = list(getattr(context, "selected_objects", []))
    active = getattr(context, "object", None)
    if active is not None and active not in selected:
        selected.append(active)
    if selected:
        return selected, "选中对象"

    scene = getattr(context, "scene", None)
    roots = list(getattr(scene, "objects", []))
    return roots, "场景全部对象"


def collect_material_entries(context) -> tuple[list[MaterialEntry], str]:
    """Collect unique materials used by the selection or the whole scene."""
    roots, scope = _target_objects(context)
    meshes = []
    for root in roots:
        if root is not None:
            meshes.extend(_iter_meshes(root))

    entries: dict[str, MaterialEntry] = {}
    for obj in meshes:
        if _is_shadow_proxy(obj):
            continue
        for slot in getattr(obj, "material_slots", []):
            material = getattr(slot, "material", None)
            if material is None:
                continue
            name = str(material.name)
            lookup = material_data.material_lookup_name(name)
            if not lookup:
                continue
            key = lookup.casefold()
            existing = entries.get(key)
            if existing is not None:
                # Prefer a material that already remembers its Unity path.
                if not _tagged_unity_path(existing.material) and _tagged_unity_path(
                    material
                ):
                    existing.material = material
                    existing.material_name = name
                continue
            entries[key] = MaterialEntry(
                material_name=name,
                lookup_name=lookup,
                material=material,
            )

    if not entries:
        raise MaterialStatsError(
            "没有可统计的材质。请选中带材质的 Mesh，或先给场景中的模型分配材质。"
        )
    return sorted(entries.values(), key=lambda item: item.material_name.casefold()), scope


def check_lookup(project, lookup_name: str, tagged_path: str = "") -> MaterialCheck:
    """Check one Unity material filename against the current index."""
    index = project.ensure_index()
    candidates = [
        relpath
        for relpath in index.find_materials([lookup_name])
        if os.path.isfile(project.abs_path(relpath))
    ]
    if not candidates:
        return MaterialCheck(False)
    chosen = candidates[0]
    if tagged_path:
        for relpath in candidates:
            if _same_relpath(relpath, tagged_path):
                chosen = relpath
                break
    return MaterialCheck(True, chosen, len(candidates))


def _apply_results(settings, entries, checks, scope: str) -> None:
    settings.material_stats.clear()
    for entry, check in zip(entries, checks):
        item = settings.material_stats.add()
        item.material_name = entry.material_name
        item.lookup_name = entry.lookup_name
        item.exists = check.exists
        item.unity_path = check.unity_path
        item.duplicate_count = check.duplicate_count
    settings.material_stats_index = -1
    settings.stats_scope = scope
    settings.stats_time = datetime.now().strftime("%H:%M")
    recount(settings)


def recount(settings) -> None:
    settings.stats_total = len(settings.material_stats)
    settings.stats_existing = sum(
        1 for item in settings.material_stats if item.exists
    )
    settings.stats_missing = settings.stats_total - settings.stats_existing


def summary_text(settings) -> str:
    return (
        f"材质统计：共 {settings.stats_total}，"
        f"存在 {settings.stats_existing}，不存在 {settings.stats_missing}"
    )


def run(context) -> str:
    """Scan the current target materials and store the statistics."""
    settings = getattr(getattr(context, "scene", None), "ums_settings", None)
    if settings is None:
        raise MaterialStatsError("当前场景没有 Unity 材质同步设置")
    if not settings.project_root:
        raise project_module.ProjectError("尚未指定 Unity 工程路径")

    root = bpy.path.abspath(settings.project_root)
    scope = current_scan_scope(context)
    project = project_module.UnityProject(root, scan_scope=scope)
    project.ensure_index()
    project_module.apply_index_stats(settings, project.index)

    entries, target_scope = collect_material_entries(context)
    checks = [
        check_lookup(project, entry.lookup_name, _tagged_unity_path(entry.material))
        for entry in entries
    ]
    _apply_results(settings, entries, checks, target_scope)
    return summary_text(settings)


def refresh_one(context, stat_index: int):
    """Re-check a single row without rebuilding the whole list."""
    settings = _settings(context)
    if stat_index < 0 or stat_index >= len(settings.material_stats):
        raise MaterialStatsError("材质统计记录已过期，请重新开始统计")
    if not settings.project_root:
        raise project_module.ProjectError("尚未指定 Unity 工程路径")

    item = settings.material_stats[stat_index]
    project = project_module.UnityProject(
        bpy.path.abspath(settings.project_root),
        scan_scope=current_scan_scope(context),
    )
    project.ensure_index()
    material = bpy.data.materials.get(item.material_name)
    tagged = _tagged_unity_path(material) or item.unity_path
    check = check_lookup(project, item.lookup_name, tagged)
    item.material_name = str(material.name) if material is not None else item.material_name
    item.exists = check.exists
    item.unity_path = check.unity_path
    item.duplicate_count = check.duplicate_count
    recount(settings)
    project_module.apply_index_stats(settings, project.index)
    return item


def refresh_after_index(context) -> None:
    """Update an existing statistics list after the GUID index was rebuilt."""
    settings = getattr(getattr(context, "scene", None), "ums_settings", None)
    if settings is None or not len(settings.material_stats):
        return
    if not settings.project_root:
        return
    project = project_module.UnityProject(
        bpy.path.abspath(settings.project_root),
        scan_scope=current_scan_scope(context),
    )
    project.ensure_index()
    for item in settings.material_stats:
        material = bpy.data.materials.get(item.material_name)
        tagged = _tagged_unity_path(material) or item.unity_path
        check = check_lookup(project, item.lookup_name, tagged)
        item.exists = check.exists
        item.unity_path = check.unity_path
        item.duplicate_count = check.duplicate_count
    recount(settings)
    project_module.apply_index_stats(settings, project.index)
