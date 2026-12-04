import bpy

from . import utils


class WITTY_HERON_ADDON_OT_material_statistics(bpy.types.Operator):
    bl_idname = "witty_heron_addon.material_statistics"
    bl_label = "Material_Statistics"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        return {"FINISHED"}


class WITTY_HERON_ADDON_OT_material_sync(bpy.types.Operator):
    bl_idname = "witty_heron_addon.material_sync"
    bl_label = "Material_Sync"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        return {"FINISHED"}


class WITTY_HERON_ADDON_OT_material_sync_all(bpy.types.Operator):
    bl_idname = "witty_heron_addon.material_sync_all"
    bl_label = "Material_Sync_All"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        return {"FINISHED"}


class WITTY_HERON_ADDON_OT_material(bpy.types.Operator):
    bl_idname = "witty_heron_addon.material"
    bl_label = "Material_"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        return {"FINISHED"}


def material_sync(*, layout):
    col = layout.column()
    col_2 = col.column()
    col_2.scale_y = 1.5
    col_2.operator(
        "witty_heron_addon.material_statistics", text="材质统计", icon="COLLAPSEMENU"
    )
    if True:
        box = layout.box()
        row = box.row()
        row.label(text="材质：5")
        row.operator(
            "witty_heron_addon.material_sync_all", text="全部同步", icon="FILE_REFRESH"
        )
        for item in ["44大大大大大", "梵蒂冈围观围观围观围观我", "dafafsafafafaf", "fafahfiahwfiuw"]:
            row_2 = box.row()
            row_2.operator("witty_heron_addon.material", text="", icon="NODE_MATERIAL")
            row_2.label(
                text=utils.as_text(
                    (item if isinstance(item, list) else [item])[0]
                    if len(item if isinstance(item, list) else [item]) > 0
                    else None
                )
            )
            row_3 = row_2.row()
            row_3.enabled = True
            row_3.operator_context = "EXEC_DEFAULT"
            row_3.operator(
                "witty_heron_addon.material_sync",
                text="",
                icon_value=utils.icon_id("NODE_SOCKET_SHADER")
                if True
                else utils.icon_id("NODE_SOCKET_CLOSURE"),
            )
