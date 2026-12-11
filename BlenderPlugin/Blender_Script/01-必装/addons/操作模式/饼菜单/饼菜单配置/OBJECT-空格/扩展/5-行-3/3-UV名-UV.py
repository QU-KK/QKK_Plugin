import bpy

# 获取当前所有选中的网格对象
selected_objects = [obj for obj in bpy.context.selected_objects if obj.type == 'MESH']

if not selected_objects:
    print("未选中任何网格对象(Mesh)！")
else:
    # 遍历每个选中的对象
    for obj in selected_objects:
        # 设置默认激活UV
        if len(obj.data.uv_layers) > 0:
            obj.data.uv_layers.active_index = 0
            obj.data.uv_layers.active_render_index = 0

        # 设置UV名称
        for index, uv_layer in enumerate(obj.data.uv_layers):
            new_name = f"{index + 1}U"
            uv_layer.name = new_name
            
    print("所有选中对象的 UV 通道名称已重命名完成！")