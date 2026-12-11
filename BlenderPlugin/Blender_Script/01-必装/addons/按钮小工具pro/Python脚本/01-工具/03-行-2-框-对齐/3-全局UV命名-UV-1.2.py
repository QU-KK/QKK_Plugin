import bpy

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
print("UV通道名称已重命名完成！")