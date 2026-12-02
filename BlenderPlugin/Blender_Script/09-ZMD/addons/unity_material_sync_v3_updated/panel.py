"""N-panel and 3D View header entry points."""

import os

import bpy

from . import documentation
from .material_data import material_lookup_name
from .operators import (
    UMS_OT_copy_report,
    UMS_OT_rebuild_index,
    UMS_OT_show_report,
    UMS_OT_statistics,
    UMS_OT_sync_existing,
    UMS_OT_sync_material,
)
from .preferences import current_scan_scope
from .project import (
    UnityProject,
    index_cache_path,
    normalize_project_root,
    peek_cached_index,
)
from .sync_service import REPORT_TEXT_NAME


def _current_index(settings, context):
    if not settings.project_root:
        return None
    try:
        root = normalize_project_root(bpy.path.abspath(settings.project_root))
        scope = current_scan_scope(context)
        cached = peek_cached_index(root, scope)
        if cached is not None:
            return cached
        # Loading the small JSON cache here keeps the panel useful after Blender
        # restarts without rebuilding the project index.
        return UnityProject(root, scan_scope=scope).ensure_index()
    except Exception:
        return None


def _index_hint(settings, context) -> tuple[str, str]:
    scope = current_scan_scope(context)
    root = bpy.path.abspath(settings.project_root) if settings.project_root else ""
    if root:
        try:
            normalized = normalize_project_root(root)
            cached = peek_cached_index(normalized, scope)
            if cached is not None:
                return "索引已就绪", "CHECKMARK"
            if os.path.isfile(index_cache_path(normalized, scope)):
                return "已找到索引缓存", "FILE_FOLDER"
        except Exception:
            pass
    if settings.index_scope and settings.index_scope != scope:
        return "扫描范围已更改，请刷新索引", "INFO"
    if settings.index_status and settings.index_scope == scope:
        return settings.index_status, "CHECKMARK"
    return "尚未建立索引，统计时会自动扫描", "INFO"


def _scene_materials(context):
    """Unique materials assigned to Mesh objects in the current scene."""
    found = {}
    for obj in context.scene.objects:
        if getattr(obj, "type", None) != "MESH":
            continue
        for slot in getattr(obj, "material_slots", []):
            material = getattr(slot, "material", None)
            if material is not None:
                found.setdefault(material.name, material)
    return [found[name] for name in sorted(found, key=str.casefold)]


def draw_material_statistics(layout, context, index):
    settings = context.scene.ums_settings
    if not settings.show_statistics:
        return

    box = layout.box()
    box.label(text="材质统计", icon="MATERIAL")
    if index is None:
        box.label(text="Unity 索引完成后会显示统计结果", icon="INFO")
        return

    materials = _scene_materials(context)
    matched = []
    for material in materials:
        lookup_name = material_lookup_name(material.name)
        exists = bool(index.find_materials([lookup_name]))
        matched.append((material.name, exists))

    existing_count = sum(1 for _name, exists in matched if exists)
    row = box.row(align=True)
    row.label(text=f"共：{len(matched)}")
    row.label(text=f"存在：{existing_count}", icon="CHECKMARK")
    row.label(text=f"不存在：{len(matched) - existing_count}", icon="ERROR")

    if not matched:
        box.label(text="当前场景没有已分配材质的 Mesh", icon="INFO")
        return

    for name, exists in matched:
        row = box.row(align=True)
        row.label(text=f"材质：{name}", icon="MATERIAL")
        row.label(
            text="引擎内存在" if exists else "引擎内不存在",
            icon="CHECKMARK" if exists else "ERROR",
        )
        sync_row = row.row(align=True)
        sync_row.enabled = exists
        op = sync_row.operator(
            UMS_OT_sync_material.bl_idname,
            text="",
            icon="FILE_REFRESH",
        )
        op.material_name = name


class UMS_PT_main(bpy.types.Panel):
    bl_label = "同步"
    bl_idname = "UMS_PT_main"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "同步"

    def draw(self, context):
        layout = self.layout
        settings = context.scene.ums_settings

        layout.label(text="工程：")
        row = layout.row(align=True)
        row.prop(settings, "project_root", text="")

        index = _current_index(settings, context)
        summary = layout.box()
        if index is not None:
            row = summary.row(align=True)
            row.label(text=f"构建数量：{index.asset_count:,} 个")
            row.label(text=index.built_at[:16].replace("T", " "))
            row.operator(
                UMS_OT_rebuild_index.bl_idname,
                text="",
                icon="FILE_REFRESH",
            )
            row = summary.row(align=True)
            row.label(text=f"材质：{index.material_count:,} 个")
            row.label(text=f"贴图：{index.texture_count:,} 个")
        else:
            row = summary.row(align=True)
            hint, icon = _index_hint(settings, context)
            row.label(text=hint, icon=icon)
            row.operator(
                UMS_OT_rebuild_index.bl_idname,
                text="",
                icon="FILE_REFRESH",
            )

        stats_col = layout.column(align=True)
        stats_col.scale_y = 1.15
        stats_col.operator(
            UMS_OT_statistics.bl_idname,
            text="开始统计",
            icon="FILE_REFRESH",
        )

        sync_box = layout.box()
        sync_col = sync_box.column(align=True)
        sync_col.scale_y = 1.2
        sync_col.operator(
            UMS_OT_sync_existing.bl_idname,
            text="同步存在材质",
            icon="FILE_REFRESH",
        )
        draw_material_statistics(sync_box, context, index)


class UMS_PT_more(bpy.types.Panel):
    bl_label = "更多"
    bl_idname = "UMS_PT_more"
    bl_parent_id = "UMS_PT_main"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "同步"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        layout = self.layout
        settings = context.scene.ums_settings

        if settings.last_summary:
            result_box = layout.box()
            result_box.label(text="最近一次同步", icon="CHECKMARK")
            result_box.label(text=settings.last_summary)
            row = result_box.row(align=True)
            row.label(text=f"成功 {settings.last_success}")
            row.label(text=f"失败 {settings.last_failed}")
            row.label(text=f"警告 {settings.last_warnings}")
            if settings.last_time:
                result_box.label(text=settings.last_time)
            row = result_box.row(align=True)
            row.operator(UMS_OT_show_report.bl_idname, icon="TEXT")
            row.operator(UMS_OT_copy_report.bl_idname, text="", icon="COPYDOWN")

        help_box = layout.box()
        help_box.label(text="帮助", icon="QUESTION")
        help_box.label(text="不依赖 Flow / Unity 客户端")
        help_box.operator(
            documentation.WM_OT_open_unity_material_sync_docs.bl_idname,
            text="打开使用文档",
            icon="HELP",
        )
        if bpy.data.texts.get(REPORT_TEXT_NAME):
            help_box.label(text=f"报告：{REPORT_TEXT_NAME}", icon="TEXT")


def draw_header(self, context):
    settings = getattr(context.scene, "ums_settings", None)
    if settings is None or not settings.project_root:
        return
    row = self.layout.row(align=True)
    row.operator(UMS_OT_sync_existing.bl_idname, text="同步材质", icon="MATERIAL")
    row.operator(
        documentation.WM_OT_open_unity_material_sync_docs.bl_idname,
        text="",
        icon="HELP",
    )


classes = (UMS_PT_main, UMS_PT_more)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.VIEW3D_HT_header.append(draw_header)


def unregister():
    bpy.types.VIEW3D_HT_header.remove(draw_header)
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
