import bpy

from .material_sync import material_sync


class WITTY_HERON_ADDON_PT_panel(bpy.types.Panel):
    bl_label = "Panel"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Scripting Nodes"

    def draw(self, context):
        col = self.layout.column()
        col.prop(
            context.scene.witty_heron_addon,
            "unity_project_path",
            text="",
            placeholder="Unity项目路径",
        )
        row = self.layout.row()
        box = row.box()
        row_2 = box.row()
        row_2.operator(
            "witty_heron_addon.update_json_cache", text="", icon="FILE_REFRESH"
        )
        row_2.label(text="2026.12.4  22:44")
        row_2.label(text="654558", icon="NODE_MATERIAL")
        row_2.label(text="102321", icon="IMAGE_DATA")
        material_sync(layout=self.layout)


class WITTY_HERON_ADDON_OT_update_json_cache(bpy.types.Operator):
    bl_idname = "witty_heron_addon.update_json_cache"
    bl_label = "Update_Json_Cache"
    bl_options = {"REGISTER", "UNDO"}

    def invoke(self, context, event):
        return context.window_manager.invoke_confirm(self, event)

    def execute(self, context):
        return {"FINISHED"}


class WITTY_HERON_ADDON_AP_preferences(bpy.types.AddonPreferences):
    bl_idname = __package__
    unity_project_path: bpy.props.StringProperty(
        name="unity_project_path", subtype="DIR_PATH"
    )

    def draw(self, context):
        pass
