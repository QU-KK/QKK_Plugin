bl_info = {
    "name": "Unity 材质同步（仅参数与贴图）0000",
    "author": "qkk666",
    "version": (1, 1, 0),
    "blender": (5, 2, 0),
    "location": "3D View > Sidebar > Unity 材质",
    "description": "按 Blender 材质名匹配 Unity .mat，只同步参数与贴图，不应用材质模板",
    "category": "Material",
}


def register():
    from . import documentation, operators, panel, preferences, properties

    documentation.register()
    preferences.register()
    properties.register()
    operators.register()
    panel.register()


def unregister():
    from . import documentation, operators, panel, preferences, properties

    panel.unregister()
    operators.unregister()
    properties.unregister()
    preferences.unregister()
    documentation.unregister()


if __name__ == "__main__":
    register()
