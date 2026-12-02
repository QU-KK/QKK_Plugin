"""N-panel and 3D View header entry points."""

import os

import bpy

from . import documentation, ui_icons
from .operators import (
    UMS_OT_copy_report,
    UMS_OT_rebuild_index,
    UMS_OT_refresh_material_stat,
    UMS_OT_show_report,
    UMS_OT_start_material_stats,
    UMS_OT_sync_existing,
    UMS_OT_sync_selected,
)
from .preferences import current_scan_scope
from .project import index_cache_path, normalize_project_root
from .sync_service import REPORT_TEXT_NAME


def _region_width(context) -> int:
    region = getattr(context, "region", None)
    return int(getattr(region, "width", 0) or 0)


def _index_hint(settings, context) -> tuple[str, str]:
    scope = current_scan_scope(context)
    root = bpy.path.abspath(settings.project_root) if settings.project_root else ""
    if root:
        try:
            normalized = normalize_project_root(root)
            if os.path.isfile(index_cache_path(normalized, scope)):
                return "已有索引缓存，点击“开始统计”会自动载入", "FILE_FOLDER"
        except Exception:
            pass
    if settings.index_scope and settings.index_scope != scope:
        return "扫描范围已更改，请点击右上角刷新索引", "INFO"
    return "点击右上角刷新按钮建立索引", "INFO"


def _draw_project_row(layout, settings) -> None:
    row = layout.row(align=True)
    split = row.split(factor=0.18)
    split.label(text="工程:")
    split.prop(settings, "project_root", text="")


def _draw_index_box(layout, settings, context) -> None:
    box = layout.box()
    region_width = _region_width(context)

    if 0 < region_width < 340:
        top = box.row(align=True)
        top.label(text=f"构建数量: {settings.index_build_count}个")
        top.operator(UMS_OT_rebuild_index.bl_idname, text="", icon="FILE_REFRESH")
        box.label(text=settings.index_time or "未构建")
    else:
        row = box.row(align=True)
        split = row.split(factor=0.88)
        left = split.row(align=True)
        left.label(
            text=(
                f"构建数量: {settings.index_build_count}个   "
                f"{settings.index_time or '未构建'}"
            )
        )
        right = split.row(align=True)
        right.alignment = "RIGHT"
        right.operator(UMS_OT_rebuild_index.bl_idname, text="", icon="FILE_REFRESH")

    counts = box.row(align=True)
    outer = counts.split(factor=0.50)
    material_col = outer.column()
    material_col.label(text=f"材质: {settings.index_material_count}个")
    texture_col = outer.column()
    texture_col.label(text=f"贴图: {settings.index_texture_count}个")

    if not settings.index_build_count:
        hint, icon = _index_hint(settings, context)
        layout.label(text=hint, icon=icon)


def _draw_actions(layout) -> None:
    column = layout.column()
    column.scale_y = 1.45
    column.operator(
        UMS_OT_start_material_stats.bl_idname,
        text="开始统计",
        icon="FILE_REFRESH",
    )

    layout.separator(factor=0.45)

    column = layout.column()
    column.scale_y = 1.45
    column.operator(
        UMS_OT_sync_existing.bl_idname,
        text="同步存在材质",
        icon="MATERIAL",
    )


def _draw_material_stats(layout, settings) -> None:
    total = int(settings.stats_total)
    if total <= 0:
        return

    layout.separator(factor=0.45)
    row = layout.row(align=True)
    outer = row.split(factor=0.18)
    total_col = outer.column()
    total_col.label(text=f"共: {total}")
    rest_col = outer.column()
    inner = rest_col.split(factor=0.30)
    existing_col = inner.column()
    existing_col.label(text=f"存在: {settings.stats_existing}")
    missing_col = inner.column()
    missing_col.label(text=f"不存在: {settings.stats_missing}")

    layout.template_list(
        UMS_UL_material_stats.bl_idname,
        "",
        settings,
        "material_stats",
        settings,
        "material_stats_index",
        rows=min(6, max(3, total)),
    )


class UMS_UL_material_stats(bpy.types.UIList):
    bl_idname = "UMS_UL_material_stats"

    def draw_item(
        self,
        context,
        layout,
        data,
        item,
        icon,
        active_data,
        active_propname,
        index,
    ):
        exists = bool(item.exists)
        outer = layout.split(factor=0.47)
        name_col = outer.row(align=True)
        name_col.label(text=f"材质: {item.material_name}")
        rest_col = outer.row(align=True)
        inner = rest_col.split(factor=0.84)
        status_col = inner.row(align=True)
        dot = ui_icons.icon_id("exists" if exists else "missing")
        if dot:
            status_col.label(
                text="引擎内存在" if exists else "引擎内不存在",
                icon_value=dot,
            )
        else:
            status_col.label(
                text="引擎内存在" if exists else "引擎内不存在",
                icon="CHECKMARK" if exists else "ERROR",
            )
        button_col = inner.row(align=True)
        button_col.alignment = "RIGHT"
        operator = button_col.operator(
            UMS_OT_refresh_material_stat.bl_idname,
            text="",
            icon="FILE_REFRESH",
        )
        operator.index = index


class UMS_PT_main(bpy.types.Panel):
    bl_label = "同步"
    bl_idname = "UMS_PT_main"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Unity 材质"

    def draw(self, context):
        layout = self.layout
        settings = context.scene.ums_settings

        _draw_project_row(layout, settings)
        _draw_index_box(layout, settings, context)
        _draw_actions(layout)
        _draw_material_stats(layout, settings)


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
    row.operator(UMS_OT_sync_selected.bl_idname, text="同步材质", icon="MATERIAL")
    row.operator(
        documentation.WM_OT_open_unity_material_sync_docs.bl_idname,
        text="",
        icon="HELP",
    )


classes = (UMS_UL_material_stats, UMS_PT_main, UMS_PT_more)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.VIEW3D_HT_header.append(draw_header)


def unregister():
    bpy.types.VIEW3D_HT_header.remove(draw_header)
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
