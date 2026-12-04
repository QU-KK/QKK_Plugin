import bpy


class WITTY_HERON_ADDON_PG_scene_properties(bpy.types.PropertyGroup):
    unity_project_path: bpy.props.StringProperty(
        name="unity_project_path", subtype="DIR_PATH"
    )


def register():
    bpy.types.Scene.witty_heron_addon = bpy.props.PointerProperty(
        type=WITTY_HERON_ADDON_PG_scene_properties
    )


def unregister():
    del bpy.types.Scene.witty_heron_addon
