# This program is free software; you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation; either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful, but
# WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTIBILITY or FITNESS FOR A PARTICULAR PURPOSE. See the GNU
# General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program. If not, see <http://www.gnu.org/licenses/>.

bl_info = {
    "name" : "Import_P4V_Art_FBX",
    "author" : "渠奎奎", 
    "description" : "导入美仓Fbx",
    "blender" : (5, 2, 0),
    "version" : (1, 0, 0),
    "location" : "",
    "warning" : "",
    "doc_url": "", 
    "tracker_url": "", 
    "category" : "3D View" 
}


import bpy
import bpy.utils.previews
import os


addon_keymaps = {}
_icons = None
class SNA_PT_FBX_0F476(bpy.types.Panel):
    bl_label = '导入美仓FBX'
    bl_idname = 'SNA_PT_FBX_0F476'
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_context = ''
    bl_category = 'Unity'
    bl_order = 0
    bl_ui_units_x=0

    @classmethod
    def poll(cls, context):
        return not (False)

    def draw_header(self, context):
        layout = self.layout

    def draw(self, context):
        layout = self.layout
        col_43699 = layout.column(heading='', align=False)
        col_43699.alert = False
        col_43699.enabled = True
        col_43699.active = True
        col_43699.use_property_split = False
        col_43699.use_property_decorate = False
        col_43699.scale_x = 1.0
        col_43699.scale_y = 1.0
        col_43699.alignment = 'Expand'.upper()
        col_43699.operator_context = "INVOKE_DEFAULT" if True else "EXEC_DEFAULT"
        col_43699.prop(bpy.context.scene, 'sna_p4v_settings', text='配置', icon_value=0, emboss=True)
        if bpy.context.scene.sna_p4v_settings:
            box_6B0D9 = col_43699.box()
            box_6B0D9.alert = False
            box_6B0D9.enabled = True
            box_6B0D9.active = True
            box_6B0D9.use_property_split = False
            box_6B0D9.use_property_decorate = False
            box_6B0D9.alignment = 'Expand'.upper()
            box_6B0D9.scale_x = 1.0
            box_6B0D9.scale_y = 1.0
            if not True: box_6B0D9.operator_context = "EXEC_DEFAULT"
            col_96859 = box_6B0D9.column(heading='', align=False)
            col_96859.alert = False
            col_96859.enabled = True
            col_96859.active = True
            col_96859.use_property_split = False
            col_96859.use_property_decorate = False
            col_96859.scale_x = 1.0
            col_96859.scale_y = 1.0
            col_96859.alignment = 'Expand'.upper()
            col_96859.operator_context = "INVOKE_DEFAULT" if True else "EXEC_DEFAULT"
            col_96859.prop(bpy.context.preferences.addons[__package__].preferences, 'sna_p4v_exe', text='P4V路径', icon_value=0, emboss=True)
            col_96859.prop(bpy.context.preferences.addons[__package__].preferences, 'sna_p4v_server', text='服务器', icon_value=0, emboss=True)
            col_96859.prop(bpy.context.preferences.addons[__package__].preferences, 'sna_p4v_name', text='用户名', icon_value=0, emboss=True)
            col_96859.prop(bpy.context.preferences.addons[__package__].preferences, 'sna_p4v_workspace', text='工作区', icon_value=0, emboss=True)
            col_96859.prop(bpy.context.preferences.addons[__package__].preferences, 'sna_p4v_depot_path', text='仓库', icon_value=0, emboss=True)
        layout.prop(bpy.context.preferences.addons[__package__].preferences, 'sna_obj_mod_name', text='', icon_value=0, emboss=True)
        col_A3BFF = layout.column(heading='', align=False)
        col_A3BFF.alert = False
        col_A3BFF.enabled = True
        col_A3BFF.active = True
        col_A3BFF.use_property_split = False
        col_A3BFF.use_property_decorate = False
        col_A3BFF.scale_x = 1.0
        col_A3BFF.scale_y = 1.5
        col_A3BFF.alignment = 'Expand'.upper()
        col_A3BFF.operator_context = "INVOKE_DEFAULT" if True else "EXEC_DEFAULT"
        op = col_A3BFF.operator('sna.import_art_fbx_d209f', text='导入美仓FBX', icon_value=0, emboss=True, depress=False)


class SNA_OT_Import_Art_Fbx_D209F(bpy.types.Operator):
    bl_idname = "sna.import_art_fbx_d209f"
    bl_label = "import_art_fbx"
    bl_description = ""
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        if bpy.app.version >= (3, 0, 0) and True:
            cls.poll_message_set('')
        return not False

    def execute(self, context):
        Mod_Name = bpy.context.preferences.addons[__package__].preferences.sna_obj_mod_name
        P4_EXE = bpy.context.preferences.addons[__package__].preferences.sna_p4v_exe
        P4PORT = bpy.context.preferences.addons[__package__].preferences.sna_p4v_server
        P4USER = bpy.context.preferences.addons[__package__].preferences.sna_p4v_name
        P4CLIENT = bpy.context.preferences.addons[__package__].preferences.sna_p4v_workspace
        P4V_Depot_Path = bpy.context.preferences.addons[__package__].preferences.sna_p4v_depot_path
        Ass_Name = None
        import subprocess
        # Mod名称
        #Mod_Name = 'S_prop_base02_signal+1_001_01'
        # 资产文件夹名称
        Folder_Name = Mod_Name.replace('S_', '').replace('P_', '').replace('_1_', '+1_').replace('_lod0', '').replace('_lod1', '').replace('_lod2', '').replace('_lod3', '').replace('_lod4', '')
        # 文件名
        Ass_Name = 'S_'+Folder_Name+'.fbx'
        Data = Folder_Name.split('_')
        # 文件夹名
        Folder_Name = Folder_Name[:-len(Data[4])][:-1].capitalize()
        # 场景名
        Scene_Name = Data[1].capitalize()
        # 资产类别
        Type_Name = Data[0].capitalize()
        # 变量配置
        # P4_EXE = r"C:\Program Files\Perforce\p4.exe"
        # P4PORT = "ssl:rm42-p4.int.hypergryph.com:1666"
        # P4USER = "qukuikui"
        # P4CLIENT = "qukuikui_DM42.Beyond_RM42.Beyond"
        # P4V_Depot_Path = "//RM42.Beyond"
        DEPOT_PATH = P4V_Depot_Path + "/Art/3D/Environment/" +  Scene_Name +'/'+ Type_Name +'/'+ Folder_Name +'/Models/'+ Ass_Name
        env = os.environ.copy()
        env.update({
            "P4PORT": P4PORT,
            "P4USER": P4USER,
            "P4CLIENT": P4CLIENT,
        })
        try:
            # 同步文件
            result = subprocess.run(
                [P4_EXE, "sync", DEPOT_PATH],
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            output = (result.stdout or "") + (result.stderr or "")
            lower_output = output.lower()
            connection_errors = (
                "connect to server failed",
                "connection refused",
                "tcp connect",
                "ssl connect",
                "no such host",
                "client unknown",
            )
            if result.returncode != 0:
                if any(error in lower_output for error in connection_errors):
                    print("P4V未连接")
                else:
                    print("更新失败")
                    print(output)
            else:
                updated = []
                for line in (result.stdout or "").splitlines():
                    line = line.strip()
                    lower_line = line.lower()
                    if any(word in lower_line for word in (
                        "updating",
                        "added",
                        "refreshing",
                        "refreshed",
                        "deleted",
                        "removed",
                        "replaced",
                    )):
                        updated.append(line)
                if updated:
                    print("更新了：")
                    for item in updated:
                        print(item)
                else:
                    print("已是最新")
                # 获取 Perforce 工作区中的本地文件路径
                where_result = subprocess.run(
                    [
                        P4_EXE,
                        "-ztag",
                        "-F",
                        "%path%",
                        "where",
                        DEPOT_PATH,
                    ],
                    env=env,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                filepath = (where_result.stdout or "").strip()
                if where_result.returncode != 0 or not filepath:
                    print("无法获取 FBX 本地路径")
                elif not os.path.isfile(filepath):
                    print(f"本地文件不存在：{filepath}")
                else:
                    # 导入 FBX
                    bpy.ops.wm.fbx_import(
                        filepath=filepath,
                        mtl_name_collision_mode="REFERENCE_EXISTING",
                        use_anim=False,
                    )
                    print(f"FBX导入成功：{filepath}")
        except Exception as error:
            print(f"P4V未连接或导入失败：{error}")
        self.report({'INFO'}, message='导入成功：' + Ass_Name)
        return {"FINISHED"}

    def invoke(self, context, event):
        return self.execute(context)


class SNA_AddonPreferences_026DE(bpy.types.AddonPreferences):
    bl_idname = __package__
    sna_obj_mod_name: bpy.props.StringProperty(name='Obj_Mod_Name', description='', options={'HIDDEN'}, default='', subtype='NONE', maxlen=0)
    sna_p4v_exe: bpy.props.StringProperty(name='P4V_exe', description='', options={'HIDDEN'}, default='C:\Program Files\Perforce\p4.exe', subtype='NONE', maxlen=0)
    sna_p4v_server: bpy.props.StringProperty(name='P4V_Server', description='', options={'HIDDEN'}, default='ssl:rm42-p4.int.hypergryph.com:1666', subtype='NONE', maxlen=0)
    sna_p4v_name: bpy.props.StringProperty(name='P4V_Name', description='', options={'HIDDEN'}, default='qukuikui', subtype='NONE', maxlen=0)
    sna_p4v_workspace: bpy.props.StringProperty(name='P4V_Workspace', description='', options={'HIDDEN'}, default='qukuikui_DM42.Beyond_RM42.Beyond', subtype='NONE', maxlen=0)
    sna_p4v_depot_path: bpy.props.StringProperty(name='P4V_Depot_Path', description='', options={'HIDDEN'}, default='//RM42.Beyond', subtype='NONE', maxlen=0)

    def draw(self, context):
        if not (False):
            layout = self.layout 


def register():
    global _icons
    _icons = bpy.utils.previews.new()
    bpy.types.Scene.sna_p4v_settings = bpy.props.BoolProperty(name='p4v_settings', description='', default=False)
    bpy.utils.register_class(SNA_PT_FBX_0F476)
    bpy.utils.register_class(SNA_AddonPreferences_026DE)
    bpy.utils.register_class(SNA_OT_Import_Art_Fbx_D209F)


def unregister():
    global _icons
    bpy.utils.previews.remove(_icons)
    wm = bpy.context.window_manager
    kc = wm.keyconfigs.addon
    for km, kmi in addon_keymaps.values():
        km.keymap_items.remove(kmi)
    addon_keymaps.clear()
    del bpy.types.Scene.sna_p4v_settings
    bpy.utils.unregister_class(SNA_PT_FBX_0F476)
    bpy.utils.unregister_class(SNA_AddonPreferences_026DE)
    bpy.utils.unregister_class(SNA_OT_Import_Art_Fbx_D209F)
