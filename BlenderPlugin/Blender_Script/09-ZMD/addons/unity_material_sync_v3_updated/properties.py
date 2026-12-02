"""Scene-level settings for the standalone Unity material sync add-on."""

import bpy
from bpy.props import BoolProperty, IntProperty, PointerProperty, StringProperty
from bpy.types import PropertyGroup


def _project_changed(self, context):
    self.index_status = ""
    self.index_scope = ""
    self.last_summary = ""
    self.last_success = 0
    self.last_failed = 0
    self.last_warnings = 0
    self.last_time = ""
    self.show_statistics = False
    self.stats_built_at = ""
    self.stats_asset_count = 0
    self.stats_material_count = 0
    self.stats_texture_count = 0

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
    last_summary: StringProperty(name="最近结果", default="")
    last_time: StringProperty(name="最近同步时间", default="")
    last_success: IntProperty(name="成功", default=0)
    last_failed: IntProperty(name="失败", default=0)
    last_warnings: IntProperty(name="警告", default=0)
    show_statistics: BoolProperty(name="显示材质统计", default=False)
    stats_built_at: StringProperty(name="统计时间", default="")
    stats_asset_count: IntProperty(name="资源数", default=0)
    stats_material_count: IntProperty(name="材质数", default=0)
    stats_texture_count: IntProperty(name="贴图数", default=0)


classes = (UMS_Settings,)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.Scene.ums_settings = PointerProperty(type=UMS_Settings)


def unregister():
    if hasattr(bpy.types.Scene, "ums_settings"):
        del bpy.types.Scene.ums_settings
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
