import bpy
import re

clip = bpy.context.window_manager.clipboard.strip()
nums = [float(x) for x in re.findall(r"[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?", clip)]
ux, uy, uz = nums[0], nums[1], nums[2]

bx = -ux
by = -uz
bz = uy

for obj in bpy.context.selected_objects:
    obj.matrix_world.translation = (bx, by, bz)
    print(f"{obj.name} -> Blender World Pos: ({bx:.4f}, {by:.4f}, {bz:.4f})")