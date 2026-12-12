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
    "name" : "Unity_Mat_Sync",
    "author" : "渠奎奎", 
    "description" : "只同步材质",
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
from datetime import datetime
import re
import os
from bpy.app.handlers import persistent
import json


addon_keymaps = {}
_icons = None
ui = {'sna_mat_list': [], 'sna_json_statistics': [], }


def sna_update_sna_unity_project_path_8C9F0(self, context):
    sna_updated_prop = self.sna_unity_project_path
    bpy.ops.wm.save_userpref()


class SNA_PT_unity_mat_sync_89176(bpy.types.Panel):
    bl_label = '材质同步'
    bl_idname = 'SNA_PT_unity_mat_sync_89176'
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
        layout.prop(bpy.context.preferences.addons[__package__].preferences, 'sna_unity_project_path', text='', icon_value=0, emboss=True)
        box_322A5 = layout.box()
        box_322A5.alert = False
        box_322A5.enabled = True
        box_322A5.active = True
        box_322A5.use_property_split = False
        box_322A5.use_property_decorate = False
        box_322A5.alignment = 'Expand'.upper()
        box_322A5.scale_x = 1.0
        box_322A5.scale_y = 1.0
        if not True: box_322A5.operator_context = "EXEC_DEFAULT"
        row_9CBB6 = box_322A5.row(heading='', align=False)
        row_9CBB6.alert = False
        row_9CBB6.enabled = True
        row_9CBB6.active = True
        row_9CBB6.use_property_split = False
        row_9CBB6.use_property_decorate = False
        row_9CBB6.scale_x = 1.0
        row_9CBB6.scale_y = 1.0
        row_9CBB6.alignment = 'Expand'.upper()
        row_9CBB6.operator_context = "INVOKE_DEFAULT" if True else "EXEC_DEFAULT"
        op = row_9CBB6.operator('sna.my_generic_operator_ce102', text='', icon_value=683, emboss=True, depress=False)
        if (len(ui['sna_json_statistics']) > 0):
            row_1D809 = row_9CBB6.row(heading='', align=False)
            row_1D809.alert = False
            row_1D809.enabled = True
            row_1D809.active = True
            row_1D809.use_property_split = False
            row_1D809.use_property_decorate = False
            row_1D809.scale_x = 1.0
            row_1D809.scale_y = 1.0
            row_1D809.alignment = 'Left'.upper()
            row_1D809.operator_context = "INVOKE_DEFAULT" if True else "EXEC_DEFAULT"
            row_1D809.label(text=str(ui['sna_json_statistics'][0]), icon_value=0)
            row_1D809.label(text=str(ui['sna_json_statistics'][1]), icon_value=643)
            row_1D809.label(text=str(ui['sna_json_statistics'][2]), icon_value=738)
        row_3CA63 = layout.row(heading='', align=False)
        row_3CA63.alert = False
        row_3CA63.enabled = True
        row_3CA63.active = True
        row_3CA63.use_property_split = False
        row_3CA63.use_property_decorate = False
        row_3CA63.scale_x = 1.0
        row_3CA63.scale_y = 1.5
        row_3CA63.alignment = 'Expand'.upper()
        row_3CA63.operator_context = "INVOKE_DEFAULT" if True else "EXEC_DEFAULT"
        row_3CA63.prop(bpy.context.scene, 'sna_mode_switch', text=bpy.context.scene.sna_mode_switch, icon_value=0, emboss=True, expand=True)
        layout.separator(factor=1.0)
        if (bpy.context.scene.sna_mode_switch == 'Prefab'):
            layout_function = layout
            sna_prefab_94E56(layout_function, )
        else:
            layout_function = layout
            sna_func_64AD7(layout_function, )


class SNA_OT_My_Generic_Operator_Ce102(bpy.types.Operator):
    bl_idname = "sna.my_generic_operator_ce102"
    bl_label = "缓存"
    bl_description = "预计耗时40-60秒"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        if bpy.app.version >= (3, 0, 0) and True:
            cls.poll_message_set('')
        return not False

    def execute(self, context):
        unity_project_path = bpy.context.preferences.addons[__package__].preferences.sna_unity_project_path
        json_cache_path = bpy.path.abspath(os.path.join(os.path.dirname(__file__), 'assets', 'UnityAssetsCache.json'))
        import json
        from pathlib import Path
        print('----开始缓存----')
        ASSETS_DIR = Path(unity_project_path) #扫描路径
        OUTPUT_FILE = Path(json_cache_path)
        TEXTURE_EXTENSIONS = {".png",".tga"}

        def material_name(path: Path) -> str: 
            """Read Unity's serialized material name, falling back to the filename."""
            try:
                text = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                return path.stem
            match = re.search(r"^\s*m_Name:\s*(.*?)\s*$", text, flags=re.MULTILINE)
            if not match:
                return path.stem
            name = match.group(1).strip()
            if len(name) >= 2 and name[0] == name[-1] and name[0] in "\"'":
                name = name[1:-1]
            return name

        def texture_guid(path: Path):    
            """Read a texture's Unity GUID from its neighboring .meta file."""
            meta_path = Path(str(path) + ".meta")
            try:
                text = meta_path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                return None
            match = re.search(r"^guid:\s*([0-9a-fA-F]+)\s*$", text, flags=re.MULTILINE)
            return match.group(1) if match else None

        def main() -> None:
            if not ASSETS_DIR.is_dir():
                raise FileNotFoundError(f"Unity Assets directory not found: {ASSETS_DIR}")
            materials = []
            mat = 0
            for path in sorted(
                (p for p in ASSETS_DIR.rglob("*") if p.is_file() and p.suffix.lower() == ".mat"),
                key=lambda p: str(p).casefold(),
            ):
                mat += 1
                print('材质'+ str(mat))
                materials.append({
                    "name": material_name(path),
                    "localPath": str(path.resolve()),
                })
            textures = []
            tex = 0
            for path in sorted(
                (p for p in ASSETS_DIR.rglob("*") if p.is_file() and p.suffix.lower() in TEXTURE_EXTENSIONS),
                key=lambda p: str(p).casefold(),
            ):
                tex += 1
                print('贴图'+ str(tex))
                textures.append({
                    "name": path.stem,
                    "guid": texture_guid(path),
                    "localPath": str(path.resolve()),
                })
            cache = {
                "generatedAtLocal": datetime.now().astimezone().strftime("%Y.%m.%d   %H:%M"),
                "materials": materials,
                "textures": textures,
            }
            OUTPUT_FILE.write_text(
                json.dumps(cache, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            print(f"材质: {len(materials)}; 贴图: {len(textures)}")
        main()
        sna_json_statistics_execute_0A130()
        return {"FINISHED"}

    def invoke(self, context, event):
        return context.window_manager.invoke_confirm(self, event)


@persistent
def save_post_handler_C9A3C(dummy):
    sna_json_statistics_execute_0A130()


def sna_json_statistics_execute_0A130():
    json_cache_path = bpy.path.abspath(os.path.join(os.path.dirname(__file__), 'assets', 'UnityAssetsCache.json'))
    json_statistics = None
    from pathlib import Path
    CACHE_PATH = Path(json_cache_path)
    cache = json.loads(CACHE_PATH.read_text(encoding="utf-8-sig"))
    generatedAtLocal = cache.get("generatedAtLocal")
    mat_len = len(cache.get("materials"))
    tex_len = len(cache.get("textures"))
    json_statistics = [generatedAtLocal,mat_len,tex_len]
    ui['sna_json_statistics'] = json_statistics
    print(str(json_statistics))


@persistent
def depsgraph_update_post_handler_A2FBA(dummy):
    if (len(ui['sna_json_statistics']) == 0):
        sna_json_statistics_execute_0A130()


def sna_prefab_94E56(layout_function, ):
    row_2EB51 = layout_function.row(heading='', align=False)
    row_2EB51.alert = False
    row_2EB51.enabled = True
    row_2EB51.active = True
    row_2EB51.use_property_split = False
    row_2EB51.use_property_decorate = False
    row_2EB51.scale_x = 1.0
    row_2EB51.scale_y = 1.5
    row_2EB51.alignment = 'Expand'.upper()
    row_2EB51.operator_context = "INVOKE_DEFAULT" if True else "EXEC_DEFAULT"
    op = row_2EB51.operator('sn.dummy_button_operator', text='Prefab统计', icon_value=0, emboss=True, depress=False)
    row_56372 = layout_function.row(heading='', align=False)
    row_56372.alert = False
    row_56372.enabled = True
    row_56372.active = True
    row_56372.use_property_split = False
    row_56372.use_property_decorate = False
    row_56372.scale_x = 1.0
    row_56372.scale_y = 1.0
    row_56372.alignment = 'Expand'.upper()
    row_56372.operator_context = "INVOKE_DEFAULT" if True else "EXEC_DEFAULT"
    row_29504 = row_56372.row(heading='', align=False)
    row_29504.alert = False
    row_29504.enabled = True
    row_29504.active = True
    row_29504.use_property_split = False
    row_29504.use_property_decorate = False
    row_29504.scale_x = 1.0
    row_29504.scale_y = 1.0
    row_29504.alignment = 'Left'.upper()
    row_29504.operator_context = "INVOKE_DEFAULT" if True else "EXEC_DEFAULT"
    row_29504.label(text='Blender', icon_value=0)
    op = row_56372.operator('sn.dummy_button_operator', text='全部同步', icon_value=0, emboss=True, depress=False)
    row_1EA54 = row_56372.row(heading='', align=False)
    row_1EA54.alert = False
    row_1EA54.enabled = True
    row_1EA54.active = True
    row_1EA54.use_property_split = False
    row_1EA54.use_property_decorate = False
    row_1EA54.scale_x = 1.0
    row_1EA54.scale_y = 1.0
    row_1EA54.alignment = 'Right'.upper()
    row_1EA54.operator_context = "INVOKE_DEFAULT" if True else "EXEC_DEFAULT"
    row_1EA54.label(text='Unity', icon_value=0)
    for i_F7C96 in range(len(bpy.context.view_layer.objects.selected)):
        box_7395D = layout_function.box()
        box_7395D.alert = False
        box_7395D.enabled = True
        box_7395D.active = True
        box_7395D.use_property_split = False
        box_7395D.use_property_decorate = False
        box_7395D.alignment = 'Expand'.upper()
        box_7395D.scale_x = 1.0
        box_7395D.scale_y = 1.0
        if not True: box_7395D.operator_context = "EXEC_DEFAULT"
        col_1FE16 = box_7395D.column(heading='', align=False)
        col_1FE16.alert = False
        col_1FE16.enabled = True
        col_1FE16.active = True
        col_1FE16.use_property_split = False
        col_1FE16.use_property_decorate = False
        col_1FE16.scale_x = 1.0
        col_1FE16.scale_y = 1.0
        col_1FE16.alignment = 'Expand'.upper()
        col_1FE16.operator_context = "INVOKE_DEFAULT" if True else "EXEC_DEFAULT"
        col_1FE16.label(text=bpy.context.view_layer.objects.selected[i_F7C96].name, icon_value=294)
        split_525F5 = col_1FE16.split(factor=0.5, align=True)
        split_525F5.alert = False
        split_525F5.enabled = True
        split_525F5.active = True
        split_525F5.use_property_split = False
        split_525F5.use_property_decorate = False
        split_525F5.scale_x = 1.0
        split_525F5.scale_y = 1.0
        split_525F5.alignment = 'Expand'.upper()
        if not True: split_525F5.operator_context = "EXEC_DEFAULT"
        box_959A9 = split_525F5.box()
        box_959A9.alert = False
        box_959A9.enabled = True
        box_959A9.active = True
        box_959A9.use_property_split = False
        box_959A9.use_property_decorate = False
        box_959A9.alignment = 'Expand'.upper()
        box_959A9.scale_x = 1.0
        box_959A9.scale_y = 1.0
        if not True: box_959A9.operator_context = "EXEC_DEFAULT"
        col_36822 = box_959A9.column(heading='', align=True)
        col_36822.alert = False
        col_36822.enabled = True
        col_36822.active = True
        col_36822.use_property_split = False
        col_36822.use_property_decorate = False
        col_36822.scale_x = 1.0
        col_36822.scale_y = 1.0
        col_36822.alignment = 'Expand'.upper()
        col_36822.operator_context = "INVOKE_DEFAULT" if True else "EXEC_DEFAULT"
        for i_995B0 in range(len(bpy.context.view_layer.objects.selected[i_F7C96].material_slots)):
            col_36822.label(text=bpy.context.view_layer.objects.selected[i_F7C96].material_slots[i_995B0].name, icon_value=150)
        box_9D3A6 = split_525F5.box()
        box_9D3A6.alert = False
        box_9D3A6.enabled = True
        box_9D3A6.active = True
        box_9D3A6.use_property_split = False
        box_9D3A6.use_property_decorate = False
        box_9D3A6.alignment = 'Expand'.upper()
        box_9D3A6.scale_x = 1.0
        box_9D3A6.scale_y = 1.0
        if not True: box_9D3A6.operator_context = "EXEC_DEFAULT"
        col_6CC7B = box_9D3A6.column(heading='', align=True)
        col_6CC7B.alert = False
        col_6CC7B.enabled = True
        col_6CC7B.active = True
        col_6CC7B.use_property_split = False
        col_6CC7B.use_property_decorate = False
        col_6CC7B.scale_x = 1.0
        col_6CC7B.scale_y = 1.0
        col_6CC7B.alignment = 'Expand'.upper()
        col_6CC7B.operator_context = "INVOKE_DEFAULT" if True else "EXEC_DEFAULT"
        for i_E3118 in range(len([['0', '代皇帝啊u好的'], ['1', 'juykyukyuky'], ['2', '68383737']])):
            col_6CC7B.label(text=[['0', '代皇帝啊u好的'], ['1', 'juykyukyuky'], ['2', '68383737']][i_E3118][1], icon_value=150)


class SNA_OT_My_Generic_Operator_9C92A(bpy.types.Operator):
    bl_idname = "sna.my_generic_operator_9c92a"
    bl_label = "材质统计"
    bl_description = ""
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        if bpy.app.version >= (3, 0, 0) and True:
            cls.poll_message_set('')
        return not False

    def execute(self, context):
        json_cache_path = bpy.path.abspath(os.path.join(os.path.dirname(__file__), 'assets', 'UnityAssetsCache.json'))
        mat_list = None
        from pathlib import Path
        material_names = []
        for obj in bpy.context.selected_objects:
            if obj.type == 'MESH':
                for material_slot in obj.material_slots:
                    material = material_slot.material
                    if material and material.name not in material_names:
                        material_names.append(material.name)
        CACHE_PATH = Path(json_cache_path)
        cache = json.loads(CACHE_PATH.read_text(encoding="utf-8-sig"))
        materials = cache.get("materials", [])
        cached_names = {
            item.get("name")
            for item in materials
                if isinstance(item, dict) and isinstance(item.get("name"), str)
        }
        mat_list = []
        for name in material_names:
            result = True if name in cached_names else False
            mat_list.append([name,result])
        ui['sna_mat_list'] = mat_list
        return {"FINISHED"}

    def invoke(self, context, event):
        return self.execute(context)


class SNA_OT_My_Generic_Operator_1476F(bpy.types.Operator):
    bl_idname = "sna.my_generic_operator_1476f"
    bl_label = "更新材质"
    bl_description = "获取Unity数据，并同步到Blender"
    bl_options = {"REGISTER", "UNDO"}
    sna_mat_name: bpy.props.StringProperty(name='mat_name', description='', options={'HIDDEN'}, default='', subtype='NONE', maxlen=0)

    @classmethod
    def poll(cls, context):
        if bpy.app.version >= (3, 0, 0) and True:
            cls.poll_message_set('')
        return not False

    def execute(self, context):
        # 数据名称
        Shader_Name = 'ZMD_Lit_Two' # 变量
        Shader_Node_Name = 'Shader'
        Shader_Group_Name = Shader_Name + '_Group'
        Shader_Old_Name = Shader_Name + '_Old'
        # 清理同名数据
        node = bpy.data.node_groups.get(Shader_Group_Name)
        if node:
            bpy.data.node_groups.remove(node)
        # 加尾缀
        node = bpy.data.node_groups.get(Shader_Name)
        if node:
            node.name = Shader_Old_Name
        # 追加
        #Dir_path = os.path.dirname(os.path.abspath(__file__))
        Dir_path = 'D:\\QKK_Plugin\\BlenderPlugin\\Blender_Script\\'
        Blender_Path = Dir_path.split('Blender_Script')[0] + 'Blender_Shader\\' + Shader_Name + '.blend' + '\\NodeTree\\'
        bpy.ops.wm.append(directory=Blender_Path, filename=Shader_Group_Name, link=False)
        # 全局材质更新Shader
        shader_node = bpy.data.node_groups[Shader_Name]
        for mat in bpy.data.materials:
            # 把名字里带 Shader 的 GROUP 节点统一改名为 'Shader'
            for node in mat.node_tree.nodes:
                if node.type == 'GROUP' and Shader_Node_Name in node.name:
                    node.name = Shader_Node_Name
                    break
            # 获取名称Shader的节点应用Shader
            node_tree = mat.node_tree.nodes.get(Shader_Node_Name)
            if node_tree:
                node_tree.node_tree = shader_node
        mat_name = self.sna_mat_name
        # 材质
        #mat = bpy.context.object.active_material
        mat = bpy.data.materials[mat_name]
        # 数据名称
        Shader_Name = 'ZMD_Lit_Two' # 变量
        Shader_Group_Name = Shader_Name + '_Group'
        # 载体
        bpy.ops.mesh.primitive_uv_sphere_add()
        bpy.ops.object.material_slot_add()
        bpy.context.active_object.material_slots[0].material = mat
        bpy.context.active_object.name = 'Unity_材质同步缓存'
        # 激活的材质应用Shader
        mat.node_tree.nodes.clear()
        # 新建节点并指定节点组
        node = mat.node_tree.nodes.new('ShaderNodeGroup')
        node.node_tree = bpy.data.node_groups[Shader_Group_Name]
        # 节点组展开
        bpy.context.area.ui_type = 'ShaderNodeTree'
        mat.node_tree.nodes.active = node
        bpy.ops.node.group_ungroup()
        bpy.context.area.ui_type = 'VIEW_3D'
        json_cache_path = bpy.path.abspath(os.path.join(os.path.dirname(__file__), 'assets', 'UnityAssetsCache.json'))
        import json
        from pathlib import Path
        print('----开始----')
        # 材质
        mat = bpy.context.object.active_material
        mat_name = bpy.context.object.active_material.name
        json_path = Path(json_cache_path)
        text = json_path.read_text(encoding="utf-8")
        pairs = re.findall(
            r'"name"\s*:\s*"([^"]+)"\s*,\s*"localPath"\s*:\s*"((?:\\.|[^"\\])*)"',
            text,
        )
        path_map = {name: json.loads(f'"{path}"') for name, path in pairs}
        PATH = path_map.get(mat_name)
        DISP = [
            # Shader
            ("_BaseTextureMapCount", "Shader模式"),
            # 固有色
            ("_BaseColorMap", "Color"),
            ("_BaseColorMap.tiling", "Color_Tiling"),
            ("_BaseColorMap.offset", "Color_Offset"),
            ("_BaseColorMap.uvset", "Color_UV通道"),
            ("_BaseColor", "Color_底色"),
            ("_BaseColorTintCover", "Color_底色覆盖贴图颜色"),
            ("_BaseColorBrighterScale", "Color_固有色变亮"),
            # NRO
            ("_NormalMap", "NRO"),
            ("_NormalMap.tiling", "NRO_Tiling"),
            ("_NormalMap.offset", "NRO_Offset"),
            ("_NormalMap.uvset", "NRO_UV通道"),
            ("_NormalScale", "NRO_法线贴图强度"),
            # 本体法线
            ("_MacroNormalMap", "本体法线"),
            ("_UseMacroNormalMap", "本体法线_开/关"),
            ("_MacroNormalMapScale", "本体法线_贴图强度"),
            ("_MacroNormalMapAOStrength", "本体法线_AO强度"),
            # PBR 设置
            ("_Metallic", "PBR_金属度"),
            ("_Specular", "PBR_Specular(Default 0.5)"),
            ("_RoughnessMin", "PBR_最小粗糙度"),
            ("_RoughnessMax", "PBR_最大粗糙度"),
            ("_OcclusionStrength", "PBR_AO强度"),
            # 细节混合
            ("_EnableDetailMap", "细节混合_开/关"),# 是否启用
            ("_DetailMap", "细节贴图"),
            ("_DetailMode", "细节_混合模式"),
            ("_DetailMap.tiling", "细节_Tiling"),
            ("_DetailMap.offset", "细节_Offset"),
            ("_DetailMap.uvset", "细节_UV 通道"),
            ("_DetailMaskMode", "细节_蒙版通道"),
            ("_DetailNormalIntensity", "细节_法线强度"),
            ("_DetailPBRIntensity", "细节_PBR 属性覆盖程度"),
            # 三通道混合    
            ("_EnableTriChannelMask", "三通道混合_开/关"),# 是否启用
            ("_MaskMap", "三通道_MASK"),
            ("_SwitchTriChannelTexture", "混合_三通道Mask贴图 - 仅PC"),
            ("_MaskMap.tiling", "混合_Tiling"),
            ("_MaskMap.offset", "混合_Offset"),
            ("_MaskMap.uvset", "混合_UV通道"),
            ("_EnableTriChannelMask", "混合_R通道单独选UV和Tiling"),
            ("_MaskRTilingScale", "混合_Mask R Tiling Scale"),
            ("_MaskRUVSet", "混合_Mask R UV通道"),
            ("_MaskAlbedoR", "混合_Mask R Color"),
            ("_MaskAlbedoR[3]", "混合_Mask R 透明"),
            ("_MaskRScale", "混合_Mask R Scale"),
            ("_MaskROffset", "混合_Mask R Offset"),
            ("_MaskRoghnessR", "混合_Mask R Roughness"),
            ("_MaskMetallicR", "混合_Mask R Metallic"),
            ("_MaskAlbedoG", "混合_Mask G Color"),
            ("_MaskAlbedoG[3]", "混合_Mask G 透明"),
            ("_MaskGScale", "混合_Mask G Scale"),
            ("_MaskGOffset", "混合_Mask G Offset"),
            ("_MaskRoghnessG", "混合_Mask G Roughness"),
            ("_MaskMetallicG", "混合_Mask G Metallic"),
            ("_MaskAlbedoB", "混合_Mask B Color"),
            ("_MaskAlbedoB[3]", "混合_Mask B 透明"),
            ("_MaskBScale", "混合_Mask B Scale"),
            ("_MaskBOffset", "混合_Mask B Offset"),
            ("_MaskRoghnessB", "混合_Mask B Roughness"),
            ("_MaskMetallicB", "混合_Mask B Metallic"),
            # 自发光
            ("_EnableEmissiveMap", "自发光_开/关"),# 是否启用
            ("_EmissiveMap", "自发光"),
            ("_EmissiveMaskChannel", "自发光_通道"),
            ("_EmissiveMap.uvset", "自发光_UV"),
            ("_EmissiveType", "自发光_单/四通道"),
            ("_AlbedoAffectEmissive", "自发光_不受固有色影响"),
            ("_EmissiveColor", "自发光_颜色"),
            ("_EmissiveColor", "自发光_颜色(R通道)"),
            ("_EmissiveColorG", "自发光_颜色(G通道)"),
            ("_EmissiveColorB", "自发光_颜色(B通道)"),
            ("_EmissiveColorA", "自发光_颜色(A通道)"),
            # 透贴
            ("_EnableAlphaTest", "透贴_开/关"),# 是否启用
            ("_AlphaMaskChannel", "透贴_通道"),
            ("_AlphaClipThreshold", "透贴_Clip Threshold"),
        ]
        ENUMS = {
            "Shader模式": ["Two_有金属", "Two_有金属", "Two_无金属"],
            "细节混合_开/关": ["关闭", "开启"],
            "三通道混合_开/关": ["关闭", "开启"],
            "自发光_开/关": ["关闭", "开启"],
            "透贴_开/关": ["关闭", "开启"],
            "本体法线_开/关": ["关闭", "开启"],
            "细节_混合模式": ['',"Normal_Roughness_AO"],
            "细节_蒙版通道": ["AllPass", "DetaimMao A"],
            "混合_三通道Mask贴图 - 仅PC": ["Off"],
            "自发光_通道": ["Emissive Map", "Base Color A", "Normal Map B", "Normal Map A"],
            "自发光_单/四通道": ["Channel R", "Channel RGBA"],
            "透贴_通道": ["Base Color_A", "NRO_A"],
            "NRO_UV通道": ["UV0", "UV1"],
            "Color_UV通道": ["UV0", "UV1"],
            "细节_UV 通道": ["UV0", "UV1"],
            "混合_UV通道": ["UV0", "UV1"],
            "混合_Mask R UV通道": ["UV0", "UV1"],
            "自发光_UV": ["UV0", "UV1"],
        }
        _NUM = r"-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?"
        _GUID_RE = re.compile(r"\bguid:\s*([0-9a-fA-F]+)")

        def parse_number(s):
            try:
                val = float(s)
                if val.is_integer() and "." not in s and "e" not in s.lower():
                    return int(val)
                return val
            except (ValueError, TypeError):
                return s

        def xy(s):
            nums = re.findall(r"[xy]:\s*(%s)" % _NUM, s)
            if len(nums) == 2:
                return (float(nums[0]), float(nums[1]))
            return s

        def rgba(s):
            nums = re.findall(r"[rgba]:\s*(%s)" % _NUM, s)
            if len(nums) == 4:
                return (float(nums[0]), float(nums[1]), float(nums[2]), float(nums[3]))
            return s

        def extract_guid(ref):
            if not ref or "fileID: 0" in ref:
                return "(未赋值)"
            m = _GUID_RE.search(ref)
            return str(m.group(1)) if m else "(未赋值)"

        def resolve_enum(label, v):
            enum_list = ENUMS.get(label)
            if not enum_list:
                return v
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                idx = int(v)
                if 0 <= idx < len(enum_list):
                    return str(enum_list[idx])
            return v
        val, tex = {}, {}
        sec = cur = ""
        with open(PATH, encoding="utf-8-sig", errors="replace") as f:
            for line in f:
                s = line.strip()
                if s in ("m_Floats:", "m_Ints:", "m_Colors:", "m_TexEnvs:"):
                    sec, cur = s[:-1], ""
                    continue
                if sec == "m_TexEnvs":
                    if s.startswith("- "):
                        cur = s[2:].split(":", 1)[0].strip()
                        tex[cur] = ["", "", "", ""]
                    elif cur and s.startswith("m_Texture:"):
                        tex[cur][0] = s.split("m_Texture:", 1)[1].strip()
                    elif cur and s.startswith("m_Scale:"):
                        tex[cur][1] = s.split("m_Scale:", 1)[1].strip()
                    elif cur and s.startswith("m_Offset:"):
                        tex[cur][2] = s.split("m_Offset:", 1)[1].strip()
                    elif cur and s.startswith("m_UVSetIndex:"):
                        tex[cur][3] = s.split("m_UVSetIndex:", 1)[1].strip()
                elif sec in ("m_Floats", "m_Ints", "m_Colors") and s.startswith("- "):
                    k, _, v = s[2:].partition(":")
                    raw_v = v.strip()
                    if sec == "m_Colors":
                        val[k.strip()] = rgba(raw_v)
                    else:
                        val[k.strip()] = parse_number(raw_v)
        p = dict(val)
        tex_keys = set()
        for k, (ref, scale, offset, uv) in tex.items():
            p[k] = extract_guid(ref)
            p[k + ".tiling"] = xy(scale)
            p[k + ".offset"] = xy(offset)
            p[k + ".uvset"] = parse_number(uv) if uv != "" else ""
            tex_keys.add(k)
        for color_key, alpha_key in (
            ("_MaskAlbedoR", "_MaskAlbedoR[3]"),
            ("_MaskAlbedoG", "_MaskAlbedoG[3]"),
            ("_MaskAlbedoB", "_MaskAlbedoB[3]"),
        ):
            c = p.get(color_key)
            if isinstance(c, (tuple, list)) and len(c) == 4:
                p[alpha_key] = c[3]
            else:
                p[alpha_key] = None
        list_val = []
        list_guid = []
        for k, label in DISP:
            if k not in p:
                continue
            v = p[k]
            if k in tex_keys:
                entry = [str(label), str(v)]
                list_guid.append(entry)
            elif label in ENUMS:
                entry = [str(label), resolve_enum(label, v)]
                list_val.append(entry)
            else:
                entry = [str(label), v]
                list_val.append(entry)
        # 贴图导入
        pairs = re.findall(
            r'"guid"\s*:\s*"([^"]+)"\s*,\s*"localPath"\s*:\s*"((?:\\.|[^"\\])*)"',
            text,
        )
        guid_map = {guid: json.loads(f'"{path}"') for guid, path in pairs}
        for row in list_guid:
          if row[1] in guid_map:
            row[1] = guid_map[row[1]]
        texture_list = list_guid
        # 2. 直接遍历 list 中的每一项并同步 Blender 贴图
        for item in texture_list:
            target_path = str(item[1])
            tex_name = os.path.basename(target_path)
            # 统一目标路径格式（转绝对路径 + 大小写/分隔符规范化）
            abs_target_path = bpy.path.abspath(target_path)
            norm_target_path = os.path.normcase(os.path.normpath(abs_target_path))
            # 按名称查找 Blender 内是否已存在该贴图
            existing_img = bpy.data.images.get(tex_name)
            if existing_img is not None:
                # 贴图已存在：统一当前路径格式后与目标路径对比
                abs_current_path = bpy.path.abspath(existing_img.filepath)
                norm_current_path = os.path.normcase(os.path.normpath(abs_current_path))
                # 路径相同则跳过
                if norm_current_path == norm_target_path:
                    print('[跳过  ]' + tex_name + '  路径一致')
                    continue
                # 路径不同且贴图处于打包状态时，先移除包（解包）
                if existing_img.packed_file is not None:
                    try:
                        existing_img.unpack(method="REMOVE")
                    except Exception:
                        try:
                            existing_img.unpack(method="USE_LOCAL")
                        except Exception as e:
                            print('[警告  ]' +  tex_name + '  解包失败: {e}')
                # 更改路径为列表中的对应路径并重新加载
                existing_img.filepath = target_path
                try:
                    existing_img.reload()
                except Exception as e:
                    print('[提示  ]' + tex_name + '  更新路径后 reload 提示')
                print('[更新  ]' + tex_name + '  路径已更新为:' + target_path)
            else:
                # 磁盘存在则导入，否则跳过
                if not os.path.exists(target_path):
                    continue
                new_img = bpy.data.images.load(target_path, check_existing=False)
                new_img.name = tex_name
                print('[导入  ]'+ tex_name)
        mat = bpy.context.object.active_material
        for i in list_guid:
            node_name = i[0]
            img_name = os.path.basename(i[1])
            tex_node = mat.node_tree.nodes.get(node_name)
            if tex_node:
                tex_node.image = bpy.data.images.get(img_name)
        # 参数设置
        success_list = []
        not_found_list = []
        failed_list = []
        obj = bpy.context.object
        mat = obj.active_material if obj and obj.active_material else None
        node = mat.node_tree.nodes.get("Shader") if mat and mat.node_tree else None
        if node is None:
            print("未找到名为 'Shader' 的节点，以下参数均未写入：")
            for item in list_val:
                not_found_list.append(item[0])
        else:
            for item in list_val:
                inp_name, inp_val = item[0], item[1]
                if inp_name not in node.inputs:
                    not_found_list.append(inp_name)
                    continue

                def _srgb_to_linear(value: float) -> float:
                    value = max(0.0, min(1.0, float(value)))
                    if value <= 0.04045:
                        return value / 12.92
                    return ((value + 0.055) / 1.055) ** 2.4

                def _convert_color_tuple_to_linear(rgba_tuple: tuple, target_len: int) -> tuple:
                    # 颜色通道转换（RGB 转线性，Alpha 保持线性/不走伽马曲线）
                    rgb = [_srgb_to_linear(c) for c in rgba_tuple[:3]]
                    rest = [float(c) for c in rgba_tuple[3:]]
                    combined = rgb + rest
                    if len(combined) > target_len:
                        return tuple(combined[:target_len])
                    if len(combined) < target_len:
                        # 颜色 socket 若补齐第 4 位 Alpha，通常补 1.0 比 0.0 更安全（全透明会导致材质看不见）
                        fill = [1.0 if idx == 3 else 0.0 for idx in range(len(combined), target_len)]
                        return tuple(combined + fill)
                    return tuple(combined)
                sock = node.inputs[inp_name]
                if isinstance(inp_val, tuple) and hasattr(sock, "default_value") and hasattr(sock.default_value, "__len__"):
                    target_len = len(sock.default_value)
                    if getattr(sock, "type", None) == "RGBA" or getattr(sock, "bl_idname", "") == "NodeSocketColor":
                        inp_val = _convert_color_tuple_to_linear(inp_val, target_len)
                    else:
                        if len(inp_val) > target_len:
                            inp_val = inp_val[:target_len]
                        elif len(inp_val) < target_len:
                            inp_val = tuple(list(inp_val) + [0.0] * (target_len - len(inp_val)))
                try:
                    sock.default_value = inp_val
                    success_list.append((inp_name, inp_val))
                except Exception as e:
                    failed_list.append((inp_name, inp_val, str(e)))
        print(f"\n=== 赋值成功 ({len(success_list)}) ===")
        for name, val_set in success_list:
            print(f"  [成功] {name} = {val_set} ({type(val_set).__name__})")
        print(f"\n=== 未找到节点输入 ({len(not_found_list)}) ===")
        for name in not_found_list:
            print(f"  [未找到] {name}")
        if failed_list:
            print(f"\n=== 赋值异常 ({len(failed_list)}) ===")
            for name, val_set, err in failed_list:
                print(f"  [异常] {name} = {val_set} -> {err}")
        bpy.data.objects.remove(object=bpy.data.objects['Unity_材质同步缓存'])
        # 清理
        print('')
        bpy.ops.outliner.orphans_purge()
        del_list = []
        for ng in bpy.data.node_groups:
            if ng.name == "ZMD_Lit_Two_Group" or "ZMD_Lit_Two." in ng.name or "ZMD_Lit_Two_Old" in ng.name:
                del_list.append(ng)
        for ng in del_list:
            bpy.data.node_groups.remove(ng)
        # 设置模型UV
        for obj in bpy.context.blend_data.objects:
            if obj.type == 'MESH':
                # 设置默认激活UV
                if len(obj.data.uv_layers) > 0:
                    obj.data.uv_layers.active_index = 0
                    obj.data.uv_layers.active_render_index = 0
                # 设置UV名称
                for index, uv_layer in enumerate(obj.data.uv_layers):
                    new_name = f"{index + 1}U"
                    uv_layer.name = new_name        
        # 直接遍历 Blender 里的所有图像文件
        for img in bpy.data.images:
            # 统一将A通道设置为 “通道打包”
            img.alpha_mode = 'CHANNEL_PACKED'
            # 直接使用原始名称进行字符串包含判断
            if ("_N." in img.name) or ("_NRO." in img.name) or ("_M." in img.name):
                img.colorspace_settings.name = 'Non-Color'
                #print(f"贴图 [{img.name}] 已直接设置为: Non-Color")
            elif ("_D." in img.name) or ("_E." in img.name):
                img.colorspace_settings.name = 'sRGB'
                #print(f"贴图 [{img.name}] 已直接设置为: sRGB")
        print('--------完成--------')
        self.report({'INFO'}, message='更新完毕！' + self.sna_mat_name)
        print('更新完毕！' + self.sna_mat_name)
        return {"FINISHED"}

    def invoke(self, context, event):
        return self.execute(context)


def sna_func_64AD7(layout_function, ):
    col_1DDD6 = layout_function.column(heading='', align=False)
    col_1DDD6.alert = False
    col_1DDD6.enabled = True
    col_1DDD6.active = True
    col_1DDD6.use_property_split = False
    col_1DDD6.use_property_decorate = False
    col_1DDD6.scale_x = 1.0
    col_1DDD6.scale_y = 1.0
    col_1DDD6.alignment = 'Expand'.upper()
    col_1DDD6.operator_context = "INVOKE_DEFAULT" if True else "EXEC_DEFAULT"
    col_BAE07 = col_1DDD6.column(heading='', align=False)
    col_BAE07.alert = False
    col_BAE07.enabled = True
    col_BAE07.active = True
    col_BAE07.use_property_split = False
    col_BAE07.use_property_decorate = False
    col_BAE07.scale_x = 1.0
    col_BAE07.scale_y = 1.5
    col_BAE07.alignment = 'Expand'.upper()
    col_BAE07.operator_context = "INVOKE_DEFAULT" if True else "EXEC_DEFAULT"
    op = col_BAE07.operator('sna.my_generic_operator_9c92a', text='材质统计', icon_value=0, emboss=True, depress=False)
    if (len(ui['sna_mat_list']) > 0):
        box_6F844 = col_1DDD6.box()
        box_6F844.alert = False
        box_6F844.enabled = True
        box_6F844.active = True
        box_6F844.use_property_split = False
        box_6F844.use_property_decorate = False
        box_6F844.alignment = 'Expand'.upper()
        box_6F844.scale_x = 1.0
        box_6F844.scale_y = 1.0
        if not True: box_6F844.operator_context = "EXEC_DEFAULT"
        row_0DB10 = box_6F844.row(heading='', align=False)
        row_0DB10.alert = False
        row_0DB10.enabled = True
        row_0DB10.active = True
        row_0DB10.use_property_split = False
        row_0DB10.use_property_decorate = False
        row_0DB10.scale_x = 1.0
        row_0DB10.scale_y = 1.0
        row_0DB10.alignment = 'Right'.upper()
        row_0DB10.operator_context = "INVOKE_DEFAULT" if True else "EXEC_DEFAULT"
        row_0DB10.label(text='共计：' + str(len(ui['sna_mat_list'])), icon_value=0)
        op = row_0DB10.operator('sna.my_generic_operator_83c89', text='全部同步', icon_value=683, emboss=True, depress=False)
        for i_4D09F in range(len(ui['sna_mat_list'])-1,-1,-1):
            row_263BE = box_6F844.row(heading='', align=True)
            row_263BE.alert = False
            row_263BE.enabled = True
            row_263BE.active = True
            row_263BE.use_property_split = False
            row_263BE.use_property_decorate = False
            row_263BE.scale_x = 1.0
            row_263BE.scale_y = 1.0
            row_263BE.alignment = 'Expand'.upper()
            row_263BE.operator_context = "INVOKE_DEFAULT" if True else "EXEC_DEFAULT"
            row_18F3F = row_263BE.row(heading='', align=False)
            row_18F3F.alert = False
            row_18F3F.enabled = True
            row_18F3F.active = True
            row_18F3F.use_property_split = False
            row_18F3F.use_property_decorate = False
            row_18F3F.scale_x = 1.0
            row_18F3F.scale_y = 1.0
            row_18F3F.alignment = 'Expand'.upper()
            row_18F3F.operator_context = "INVOKE_DEFAULT" if True else "EXEC_DEFAULT"
            op = row_18F3F.operator('sn.dummy_button_operator', text='', icon_value=150, emboss=True, depress=False)
            row_18F3F.label(text=ui['sna_mat_list'][i_4D09F][0], icon_value=0)
            row_EDA4B = row_263BE.row(heading='', align=True)
            row_EDA4B.alert = False
            row_EDA4B.enabled = True
            row_EDA4B.active = True
            row_EDA4B.use_property_split = False
            row_EDA4B.use_property_decorate = False
            row_EDA4B.scale_x = 1.0
            row_EDA4B.scale_y = 1.0
            row_EDA4B.alignment = 'Right'.upper()
            row_EDA4B.operator_context = "INVOKE_DEFAULT" if True else "EXEC_DEFAULT"
            row_EDA4B.label(text=('复用' if ui['sna_mat_list'][i_4D09F][1] else '新增'), icon_value=(1013 if ui['sna_mat_list'][i_4D09F][1] else 1022))
            col_6A818 = row_EDA4B.column(heading='', align=True)
            col_6A818.alert = False
            col_6A818.enabled = ui['sna_mat_list'][i_4D09F][1]
            col_6A818.active = True
            col_6A818.use_property_split = False
            col_6A818.use_property_decorate = False
            col_6A818.scale_x = 1.0
            col_6A818.scale_y = 1.0
            col_6A818.alignment = 'Expand'.upper()
            col_6A818.operator_context = "INVOKE_DEFAULT" if True else "EXEC_DEFAULT"
            op = col_6A818.operator('sna.my_generic_operator_1476f', text='', icon_value=683, emboss=True, depress=False)
            op.sna_mat_name = ui['sna_mat_list'][i_4D09F][0]


class SNA_OT_My_Generic_Operator_83C89(bpy.types.Operator):
    bl_idname = "sna.my_generic_operator_83c89"
    bl_label = "批量同步"
    bl_description = ""
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        if bpy.app.version >= (3, 0, 0) and True:
            cls.poll_message_set('')
        return not False

    def execute(self, context):
        for i_8A478 in range(len(ui['sna_mat_list'])):
            if ui['sna_mat_list'][i_8A478][1]:
                bpy.ops.sna.my_generic_operator_1476f(sna_mat_name=ui['sna_mat_list'][i_8A478][0])
        return {"FINISHED"}

    def invoke(self, context, event):
        return self.execute(context)


class SNA_AddonPreferences_B7AAA(bpy.types.AddonPreferences):
    bl_idname = __package__
    sna_unity_project_path: bpy.props.StringProperty(name='unity_project_path', description='', options={'HIDDEN'}, default='Unity项目路径', subtype='DIR_PATH', maxlen=0, update=sna_update_sna_unity_project_path_8C9F0)

    def draw(self, context):
        if not (True):
            layout = self.layout 


def register():
    global _icons
    _icons = bpy.utils.previews.new()
    bpy.types.Scene.sna_mode_switch = bpy.props.EnumProperty(name='mode_switch', description='', items=[('Prefab', 'Prefab', '', 0, 0), ('材质', '材质', '', 0, 1)])
    bpy.utils.register_class(SNA_PT_unity_mat_sync_89176)
    bpy.utils.register_class(SNA_OT_My_Generic_Operator_Ce102)
    bpy.app.handlers.save_post.append(save_post_handler_C9A3C)
    bpy.app.handlers.depsgraph_update_post.append(depsgraph_update_post_handler_A2FBA)
    bpy.utils.register_class(SNA_AddonPreferences_B7AAA)
    bpy.utils.register_class(SNA_OT_My_Generic_Operator_9C92A)
    bpy.utils.register_class(SNA_OT_My_Generic_Operator_1476F)
    bpy.utils.register_class(SNA_OT_My_Generic_Operator_83C89)


def unregister():
    global _icons
    bpy.utils.previews.remove(_icons)
    wm = bpy.context.window_manager
    kc = wm.keyconfigs.addon
    for km, kmi in addon_keymaps.values():
        km.keymap_items.remove(kmi)
    addon_keymaps.clear()
    del bpy.types.Scene.sna_mode_switch
    bpy.utils.unregister_class(SNA_PT_unity_mat_sync_89176)
    bpy.utils.unregister_class(SNA_OT_My_Generic_Operator_Ce102)
    bpy.app.handlers.save_post.remove(save_post_handler_C9A3C)
    bpy.app.handlers.depsgraph_update_post.remove(depsgraph_update_post_handler_A2FBA)
    bpy.utils.unregister_class(SNA_AddonPreferences_B7AAA)
    bpy.utils.unregister_class(SNA_OT_My_Generic_Operator_9C92A)
    bpy.utils.unregister_class(SNA_OT_My_Generic_Operator_1476F)
    bpy.utils.unregister_class(SNA_OT_My_Generic_Operator_83C89)
