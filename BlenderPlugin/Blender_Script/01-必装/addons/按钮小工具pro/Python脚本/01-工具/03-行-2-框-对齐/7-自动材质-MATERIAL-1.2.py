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



# 3.激活的材质应用Shader
print('3.激活的材质应用Shader')
active_obj = None
active_mat = None
active_mat_node_tree = None
# 当前激活物体
active_obj = bpy.context.active_object
if active_obj:
    # 当前激活物体的激活材质
    active_mat = bpy.context.object.active_material   
    if active_mat:
        # 材质中是否已有 Shader 节点
        active_mat_node_tree = active_mat.node_tree.nodes.get(Shader_Node_Name)  

# 只有“有激活物体、有材质、且材质里还没有 Shader 节点”时才执行替换
if active_obj and active_mat and not (active_mat_node_tree):

    # 储存图像
    print('    储存贴图')
    tex_img_list = []
    for node in active_mat.node_tree.nodes:        
        if node.type == 'TEX_IMAGE':
            img = node.image
            if img:
                # 统一把 Alpha 通道设置为“通道打包”，避免 Alpha 被当作透明度处理
                img.alpha_mode = 'CHANNEL_PACKED'

                img_name = img.name
                # 根据贴图文件名后缀识别贴图类型，并设置正确的色彩空间
                if '_D.' in img_name:
                    tex_img_list.append(['Color', img])      # 基础颜色 / 漫反射贴图
                    img.colorspace_settings.name = 'sRGB'

                if '_NRO.' in img_name:
                    tex_img_list.append(['NRO', img])        # 法线 / 粗糙度 / AO 打包贴图
                    img.colorspace_settings.name = 'Non-Color'

                if '_E.' in img_name:
                    tex_img_list.append(['自发光', img])      # 自发光贴图
                    img.colorspace_settings.name = 'sRGB'

                if '_rgb_M.' in img_name:
                    tex_img_list.append(['三通道_MASK', img]) # 三通道遮罩贴图
                    img.colorspace_settings.name = 'Non-Color'

                if '_N.' in img_name:
                    tex_img_list.append(['本体法线', img])    # 本体法线贴图
                    img.colorspace_settings.name = 'Non-Color'
    

    # 设置 Shader
    print('    设置Shader')
    if active_mat:
        # 清空原材质节点，准备用新着色器重建
        active_mat.node_tree.nodes.clear()
        nodes = active_mat.node_tree.nodes

        # 新建一个组节点并指定为追加进来的节点组
        node = nodes.new('ShaderNodeGroup')
        node.node_tree = shader_node_group

        # 选中该节点，切换到着色器编辑器，把节点组“展开（Ungroup）”成普通节点
        nodes.active = node
        bpy.context.area.ui_type = 'ShaderNodeTree'
        bpy.ops.node.group_ungroup()
        bpy.context.area.ui_type = 'VIEW_3D'
        

    # 应用贴图
    print('    应用贴图')
    for data in tex_img_list:
        active_mat.node_tree.nodes[data[0]].image = data[1]
    # 清空列表，释放引用
    tex_img_list = []
    
else:
    print('    激活材质无需应用')   
    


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