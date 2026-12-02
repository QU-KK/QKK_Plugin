"""Scene-level settings for the standalone Unity material sync add-on."""

import bpy
from bpy.props import (
    BoolProperty,
    CollectionProperty,
    IntProperty,
    PointerProperty,
    StringProperty,
)
from bpy.types import PropertyGroup


def _reset_index_stats(settings) -> None:
    settings.index_status = ""
    settings.index_scope = ""
    settings.index_build_count = 0
    settings.index_material_count = 0
    settings.index_texture_count = 0
    settings.index_time = ""


def _reset_material_stats(settings) -> None:
    settings.material_stats.clear()
    settings.material_stats_index = -1
    settings.stats_total = 0
    settings.stats_existing = 0
    settings.stats_missing = 0
    settings.stats_scope = ""
    settings.stats_time = ""


def _project_changed(self, context):
    _reset_index_stats(self)
    _reset_material_stats(self)
    self.pending_stats = False
    self.last_summary = ""
    self.last_success = 0
    self.last_failed = 0
    self.last_warnings = 0
    self.last_time = ""


class UMS_MaterialStat(PropertyGroup):
    """One Blender material and whether a matching Unity ``.mat`` exists."""

    material_name: StringProperty(name="材质", default="")
    lookup_name: StringProperty(name="匹配名", default="")
    exists: BoolProperty(name="引擎内存在", default=False)
    unity_path: StringProperty(name="Unity 材质", default="")
    duplicate_count: IntProperty(name="同名材质", default=0)


class UMS_Settings(PropertyGroup):
    project_root: StringProperty(
        name="Unity 工程",
        description="Unity 工程根目录（包含 Assets、ProjectSettings 的那一层）",
        subtype="DIR_PATH",
        update=_project_changed,
    )
    index_status: StringProperty(
        name="索引状态",
        default="",
    )
    index_scope: StringProperty(
        name="索引扫描范围",
        default="",
    )
    index_build_count: IntProperty(name="构建数量", default=0)
    index_material_count: IntProperty(name="材质数量", default=0)
    index_texture_count: IntProperty(name="贴图数量", default=0)
    index_time: StringProperty(name="构建时间", default="")

    material_stats: CollectionProperty(type=UMS_MaterialStat)
    material_stats_index: IntProperty(name="材质统计序号", default=0)
    stats_total: IntProperty(name="材质总数", default=0)
    stats_existing: IntProperty(name="引擎内存在", default=0)
    stats_missing: IntProperty(name="引擎内不存在", default=0)
    stats_scope: StringProperty(name="统计范围", default="")
    stats_time: StringProperty(name="统计时间", default="")

    pending_stats: BoolProperty(
        name="索引完成后统计材质",
        description="建立索引完成后自动执行一次材质统计",
        default=False,
        options={"HIDDEN"},
    )

    last_summary: StringProperty(name="最近结果", default="")
    last_time: StringProperty(name="最近同步时间", default="")
    last_success: IntProperty(name="成功", default=0)
    last_failed: IntProperty(name="失败", default=0)
    last_warnings: IntProperty(name="警告", default=0)


classes = (UMS_MaterialStat, UMS_Settings)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.Scene.ums_settings = PointerProperty(type=UMS_Settings)


def unregister():
    if hasattr(bpy.types.Scene, "ums_settings"):
        del bpy.types.Scene.ums_settings
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
