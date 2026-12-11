import bpy
import os
print('————————开始————————')

# 1.加载
print('1.加载数据')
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
Dir_path = os.path.dirname(os.path.abspath(__file__))
Blender_Path = Dir_path.split('Blender_Script')[0] + 'Blender_Shader\\' + Shader_Name+ '.blend' + '\\NodeTree\\'
bpy.ops.wm.append(directory=Blender_Path, filename=Shader_Group_Name, link=False)

# 获取节点
shader_node = bpy.data.node_groups[Shader_Name]
shader_node_group = bpy.data.node_groups[Shader_Group_Name]


# 2.全局材质更新Shader
print('2.全局材质更新Shader')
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


# 4.清理未引用数据
print('4.数据清理')
bpy.ops.outliner.orphans_purge()
# 指定删除：追加用的 _Group、以及自动生成的 .001 副本、旧版本 _Old
del_list = []
for ng in bpy.data.node_groups:
    if ng.name == "ZMD_Lit_Two_Group" or "ZMD_Lit_Two." in ng.name or "ZMD_Lit_Two_Old" in ng.name:
        del_list.append(ng)
for ng in del_list:
    bpy.data.node_groups.remove(ng)



# 5.设置模型UV
print('5.UV处理')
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



print('————————全部完成————————')