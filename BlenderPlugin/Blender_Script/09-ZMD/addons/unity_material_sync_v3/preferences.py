"""Add-on preferences: scan scope, cache location and documentation entry."""

import bpy
from bpy.props import EnumProperty
from bpy.types import AddonPreferences

from . import documentation
from .project import (
    DEFAULT_SCAN_SCOPE,
    SCAN_SCOPE_ALL,
    SCAN_SCOPE_BRIDGE,
    cache_directory,
)


def _scan_scope_changed(self, context):
    scene = getattr(context, "scene", None)
    settings = getattr(scene, "ums_settings", None)
    if settings is not None:
        # Keep index_scope so the panel can tell it is stale and ask for a rebuild.
        settings.index_status = ""
        settings.index_build_count = 0
        settings.index_material_count = 0
        settings.index_texture_count = 0
        settings.index_time = ""
        settings.material_stats.clear()
        settings.material_stats_index = 0
        settings.stats_total = 0
        settings.stats_existing = 0
        settings.stats_missing = 0
        settings.stats_scope = ""
        settings.stats_time = ""
        settings.pending_stats = False


class UMS_AddonPreferences(AddonPreferences):
    bl_idname = __package__

    scan_scope: EnumProperty(
        name="扫描范围",
        description="决定 Unity 工程中哪些目录参与 GUID 索引",
        items=(
            (
                SCAN_SCOPE_BRIDGE,
                "Assets + Shader 包（Bridge）",
                "材质、贴图只扫描 Assets；Shader 额外扫描 Packages 和 Library/PackageCache",
            ),
            (
                SCAN_SCOPE_ALL,
                "Assets + Packages 全部",
                "材质、贴图、Shader 都扫描 Assets 和 Packages",
            ),
        ),
        default=DEFAULT_SCAN_SCOPE,
        update=_scan_scope_changed,
    )

    def draw(self, context):
        layout = self.layout
        layout.prop(self, "scan_scope")
        box = layout.box()
        box.label(text="GUID 索引缓存", icon="FILE_FOLDER")
        box.label(text=cache_directory())
        box.label(
            text="默认只索引 Assets 的材质/贴图；Shader 额外查 Packages 和 Library/PackageCache。",
            icon="INFO",
        )
        layout.separator()
        layout.operator(
            documentation.WM_OT_open_unity_material_sync_docs.bl_idname,
            text="打开使用文档",
            icon="HELP",
        )
        layout.label(text="版本 1.0.6 · Blender 5.2+ · 不依赖 Flow")


def current_scan_scope(context) -> str:
    addon = context.preferences.addons.get(__package__)
    preferences = addon.preferences if addon else None
    return getattr(preferences, "scan_scope", DEFAULT_SCAN_SCOPE)


classes = (UMS_AddonPreferences,)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
