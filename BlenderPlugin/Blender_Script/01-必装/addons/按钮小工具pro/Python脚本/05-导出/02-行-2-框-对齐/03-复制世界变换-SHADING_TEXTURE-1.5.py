import bpy

obj = bpy.context.active_object or bpy.context.selected_objects[0]
loc_b, _, _ = obj.matrix_world.decompose()

px = round(-loc_b.x, 4) + 0.0
py = round(loc_b.z, 4) + 0.0
pz = round(-loc_b.y, 4) + 0.0

clip_text = f"({px:.4f}, {py:.4f}, {pz:.4f}), (0.0000, 0.0000, 0.0000), (1.0000, 1.0000, 1.0000)"
bpy.context.window_manager.clipboard = clip_text
print(clip_text)