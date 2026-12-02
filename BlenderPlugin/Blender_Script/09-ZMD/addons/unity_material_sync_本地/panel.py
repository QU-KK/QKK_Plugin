"""N-panel and 3D View header entry points."""

import os

import bpy

from . import documentation
from .operators import (
    UMS_OT_copy_report,
    UMS_OT_rebuild_index,
    UMS_OT_show_report,
    UMS_OT_sync_scene,
    UMS_OT_sync_selected,
)
from .preferences import current_scan_scope
from .project import index_cache_path, normalize_project_root, peek_cached_index
from .sync_service import REPORT_TEXT_NAME


def _index_hint(settings, context) -> tuple[str, str]:
    scope = current_scan_scope(context)
    root = bpy.path.abspath(settings.project_root) if settings.project_root else ""
    if root:
        try:
            normalized = normalize_project_root(root)
            cached = peek_cached_index(normalized, scope)
            if cached is not None:
                return cached.status_text(), "CHECKMARK"
            if os.path.isfile(index_cache_path(normalized, scope)):
                return "已找到索引缓存，执行同步时会自动载入", "FILE_FOLDER"
        except Exception:
            pass
    if settings.index_scope and settings.index_scope != scope:
        return "扫描范围已更改，请重新建立索引", "INFO"
    if settings.index_status and settings.index_scope == scope:
        return settings.index_status, "CHECKMARK"
    return "尚未建立 GUID 索引", "INFO"


class UMS_PT_main(bpy.types.Panel):
    bl_label = "同步"
    bl_idname = "UMS_PT_main"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Unity 材质"

    def draw(self, context):
        layout = self.layout
        settings = context.scene.ums_settings

        project_row = layout.row()
        project_split = project_row.split(factor=0.22)
        project_split.label(text="工程:")
        project_split.prop(settings, "project_root", text="")

        stats_box = layout.box()
        region_width = getattr(getattr(context, "region", None), "width", 0)
        if region_width >= 520:
            top = stats_box.split(factor=0.86)
            left = top.column()
            left_row = left.row(align=True)
            left_row.label(text=f"构建数量：{settings.index_build_count}个")
            left_row.label(text=settings.index_time or "未构建")
            right = top.column()
            right.alignment = "RIGHT"
            right.operator(UMS_OT_rebuild_index.bl_idname, text="", icon="FILE_REFRESH")
        else:
            top = stats_box.row(align=True)
            top.label(text=f"构建数量：{settings.index_build_count}个")
            top.operator(UMS_OT_rebuild_index.bl_idname, text="", icon="FILE_REFRESH")
            date_row = stats_box.row()
            date_row.label(text=settings.index_time or "未构建")

        counts = stats_box.row()
        count_split = counts.split(factor=0.36)
        count_split.column().label(text=f"Prefab: {settings.index_prefab_count}个")
        count_right = count_split.column()
        count_right_split = count_right.split(factor=0.5)
        count_right_split.column().label(text=f"材质: {settings.index_material_count}个")
        count_right_split.column().label(text=f"贴图: {settings.index_texture_count}个")

        if not settings.index_build_count:
            hint, icon = _index_hint(settings, context)
            layout.label(text=hint, icon=icon)

        button_col = layout.column()
        button_col.scale_y = 1.35
        button_col.operator(UMS_OT_sync_selected.bl_idname, text="同步选中材质")


class UMS_PT_more(bpy.types.Panel):
    bl_label = "更多"
    bl_idname = "UMS_PT_more"
    bl_parent_id = "UMS_PT_main"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Unity 材质"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        layout = self.layout
        settings = context.scene.ums_settings

        layout.operator(UMS_OT_sync_scene.bl_idname, icon="SCENE_DATA")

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

        layout.operator(
            documentation.WM_OT_open_unity_material_sync_docs.bl_idname,
            text="打开使用文档",
            icon="HELP",
        )
        if bpy.data.texts.get(REPORT_TEXT_NAME):
            layout.label(text=f"报告：{REPORT_TEXT_NAME}", icon="TEXT")


def draw_header(self, context):
    settings = getattr(context.scene, "ums_settings", None)
    if settings is None or not settings.project_root:
        return
    row = self.layout.row(align=True)
    row.operator(UMS_OT_sync_selected.bl_idname, text="同步材质", icon="MATERIAL")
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
